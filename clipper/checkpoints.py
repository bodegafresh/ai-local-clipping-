from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
from threading import Lock
from typing import Any
from uuid import uuid4

from .schema import ClipError
from .telemetry import RunTelemetry

SCHEMA_VERSION = 1
DEPENDENCIES = {
    "acoustic_evidence": (),
    "transcript": ("acoustic_evidence",),
    "enrichment": ("transcript",),
    "source_edit_acoustic": (),
    "source_edit_visual": (),
    "source_edit_analysis": ("source_edit_acoustic", "source_edit_visual", "enrichment"),
    "source_edit_render": ("source_edit_analysis",),
    "source_edit_validation": ("source_edit_render",),
    "selection": ("enrichment",),
    "ranking": ("selection",),
    "vision": ("ranking",),
    "editorial": ("vision",),
    "subtitles": ("vision",),
    "render": ("subtitles",),
    "export": ("render", "editorial"),
}


def default_cache_dir() -> Path:
    configured = os.environ.get("XDG_CACHE_HOME")
    base = Path(configured).expanduser() if configured else Path.home() / ".cache"
    if not base.is_absolute():
        base = Path.home() / ".cache"
    return base / "ai-local-clipping"


def _json_bytes(value: Any) -> bytes:
    def canonical(item: Any) -> Any:
        if isinstance(item, dict):
            return {str(key): canonical(val) for key, val in item.items()}
        if isinstance(item, (list, tuple)):
            return [canonical(val) for val in item]
        return item

    return json.dumps(
        canonical(value), sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(",", ":")
    ).encode("utf-8")


def fingerprint(value: Any) -> str:
    return hashlib.sha256(_json_bytes(value)).hexdigest()


def file_hash(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def sync_directory(path: Path) -> None:
    if os.name != "nt":
        fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)


def atomic_write(path: Path, content: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    temp = Path(name)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp, path)
        sync_directory(path.parent)
    finally:
        temp.unlink(missing_ok=True)


def atomic_json(path: Path, value: Any) -> None:
    atomic_write(path, _json_bytes(value) + b"\n")


@contextmanager
def destination_lock(path: Path):
    """Hold an advisory lock on a stable inode across replacements."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a+b") as handle:
        if os.name == "nt":
            import msvcrt
            if handle.tell() == 0:
                handle.write(b"\0")
                handle.flush()
            handle.seek(0)
            try:
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            except OSError as exc:
                raise ClipError(f"Ya hay un proceso publicando en {path.parent}.") from exc
        else:
            import fcntl
            try:
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as exc:
                raise ClipError(f"Ya hay un proceso publicando en {path.parent}.") from exc
        # Closing the file releases the lock, including on SIGINT.
        yield


class Checkpoints:
    def __init__(self, root: Path | None, *, resume: bool = False, force: list[str] | None = None):
        self.root = root
        self.resume = resume
        self.forced = set(force or ())
        for stage, dependencies in DEPENDENCIES.items():
            if self.forced.intersection(dependencies):
                self.forced.add(stage)
        # Editorial affects the hook and title burned into the render. An explicit
        # editorial force lets the render validate the new inputs by hash.
        self.events: list[dict[str, str]] = []
        self.telemetry: RunTelemetry | None = None
        self.warnings: list[str] = []
        self.source: str | None = None
        self.video_sha: str | None = None
        self.run_id = uuid4().hex
        self.started = datetime.now(timezone.utc).isoformat()
        self._mutex = Lock()

    def enabled(self, stage: str) -> bool:
        return self.root is not None and (self.resume or stage in ("acoustic_evidence", "transcript", "enrichment"))

    def _path(self, stage: str, key: str) -> Path:
        assert self.root is not None
        return self.root / "checkpoints" / stage / key[:2] / f"{key}.json"

    def get(self, stage: str, inputs: Any) -> Any | None:
        if not self.enabled(stage) or stage in self.forced:
            if self.telemetry is not None:
                self.telemetry.event("cache", stage, reason="forced" if stage in self.forced else "bypassed")
            return None
        key = fingerprint(inputs)
        path = self._path(stage, key)
        try:
            entry = json.loads(path.read_bytes())
            if (
                not isinstance(entry, dict) or entry.get("schema_version") != SCHEMA_VERSION
                or entry.get("stage") != stage or entry.get("key") != key or entry.get("state") != "complete"
                or fingerprint(entry["payload"]) != entry["digest"]
            ):
                raise ValueError("checkpoint inválido")
        except FileNotFoundError:
            if self.telemetry is not None:
                self.telemetry.event("cache", stage, reason="miss")
            return None
        except (OSError, ValueError, KeyError, TypeError, RecursionError):
            with self._mutex:
                self.warnings.append(f"Se ignoró un checkpoint inválido de {stage} ({key[:8]}).")
            if self.telemetry is not None:
                self.telemetry.event("cache", stage, reason="corrupt")
            return None
        if self.telemetry is not None:
            self.telemetry.event("cache", stage, reason="hit")
        self._record(stage, key, "read")
        return entry["payload"]

    def put(self, stage: str, inputs: Any, value: Any) -> None:
        if self.root is None:
            return
        key = fingerprint(inputs)
        path = self._path(stage, key)
        try:
            self.root.mkdir(mode=0o700, parents=True, exist_ok=True)
            path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            atomic_json(path, {
                "schema_version": SCHEMA_VERSION, "stage": stage, "key": key, "state": "complete",
                "digest": fingerprint(value), "payload": value,
            })
        except (OSError, ValueError, TypeError) as exc:
            with self._mutex:
                self.warnings.append(f"No se pudo guardar el checkpoint de {stage}: {exc}")
            return
        if self.telemetry is not None:
            self.telemetry.event("cache", stage, reason="write")
        self._record(stage, key, "written")

    def _record(self, stage: str, key: str, operation: str) -> None:
        with self._mutex:
            self.events.append({"stage": stage, "key": key, "operation": operation})

    def finish(self, status: str, warnings: list[str]) -> None:
        if self.root is None or self.source is None:
            return
        runs = self.root / "runs"
        try:
            self.root.mkdir(mode=0o700, parents=True, exist_ok=True)
            runs.mkdir(mode=0o700, parents=True, exist_ok=True)
            atomic_json(runs / f"{self.run_id}.json", {
                "schema_version": SCHEMA_VERSION, "source": self.source, "video_sha256": self.video_sha,
                "state": status, "started_at": self.started, "finished_at": datetime.now(timezone.utc).isoformat(),
                "stages": self.events, "warnings": list(dict.fromkeys([*warnings, *self.warnings])),
            })
        except (OSError, ValueError) as exc:
            print(f"No se pudo guardar el manifiesto de ejecución: {exc}", file=sys.stderr)
