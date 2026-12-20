"""Local diagnostic export and replay of recorded edit decisions."""

from __future__ import annotations

import argparse
from dataclasses import asdict
from importlib.metadata import PackageNotFoundError, version
import json
from pathlib import Path
import platform
import re
import subprocess
from tempfile import TemporaryDirectory
from zipfile import BadZipFile, ZIP_DEFLATED, ZipFile

from ..checkpoints import atomic_json, destination_lock
from ..media import run
from ..schema import ClipError
from .plan import Decision, Interval, Timeline, validate_decisions

RUN_ID = re.compile(r"[0-9a-f]{32}")
VERSION_ID = re.compile(r"v[0-9]{3,}")
TRANSCRIPTS = ("transcript.raw.json", "transcript.json", "enrichment.json")
ANALYSIS = ("asr_validation.json", "media.json", *TRANSCRIPTS)
IDENTITIES = {"id", "run_id", "request_id", "source_sha256", "commit", "source_edit_version", "version",
              "model_digest", "digest", "prompt_hash", "tree", "effective_model", "requested_model", "model"}
LABELS = {"state", "status", "action", "origin", "category", "categories", "profile", "codec_name", "codec_type",
          "mode", "role", "error_kind", "validation", "review_status", "processing_status", "evidence",
          "semantic_risk", "visual_risk", "encoder", "arch", "os", "python", "operation", "events", "stage",
          "source_edit_profile", "source_edit_validation", "source_edit", "whisper_backend", "execution", "endpoint", "kind"}
TEXT = {"capture", "prompt", "system", "response", "text", "texto", "warnings", "reason",
        "error", "context_before", "context_after"}
SECRET = re.compile(
    r"(?i)(?:https?://\S+|[\w.+-]+@[\w.-]+\.\w{2,}|\b(?:bearer\s+|sk[-_]|gh[pousr]_|AKIA)[\w.-]{8,}"
    r"|(?:token|cookie|password|contraseña|api[_ -]?key|authorization|secret)\s*[:=]\s*[^,;\s]+"
    r"|\b\d{1,2}(?:\.\d{3}){1,2}-[\dkK]\b|(?<!\w)\+?\d[\d ()-]{7,}\d(?!\w)"
    r"|(?<![\w])(?:/[\w.~@-]+){2,}(?:/[^\s,;]*)?|[A-Z]:\\[^\s]+)"
)


def _sanitize(value, level: str, field: str = ""):
    if isinstance(value, dict):
        return {key: _sanitize(item, level, key) for key, item in value.items()
                if key not in {"source_path", "acquisition_url", "path", "url", "credentials", "cookies"}
                and (level == "full" or key not in {"capture", "prompt", "system", "response"})
                and (level != "safe" or key not in TEXT)}
    if isinstance(value, (tuple, list)):
        return [_sanitize(item, level, field) for item in value]
    if not isinstance(value, str):
        return value
    if level != "safe":
        return SECRET.sub("[redacted]", value)
    if field in IDENTITIES and re.fullmatch(r"[a-zA-Z0-9_.:/-]{1,128}", value) and not value.startswith("/"):
        return SECRET.sub("[redacted]", value)
    if field in LABELS and re.fullmatch(r"[A-Za-z0-9_.:-]{1,80}", value):
        return SECRET.sub("[redacted]", value)
    if field in {"created_at", "started_at", "finished_at"} and re.fullmatch(r"[0-9T:.+Z-]{10,40}", value):
        return value
    if field in {"ffmpeg", "ffprobe", "ollama", "openai-whisper", "faster-whisper", "numpy",
                  "opencv-python-headless", "ai-local-clipping"}:
        match = re.search(r"\b\d+(?:\.\d+){1,3}", value)
        return match[0] if match else None
    return None


def environment() -> dict:
    def probe(*command):
        try:
            done = subprocess.run(command, cwd=Path(__file__).resolve().parents[2],
                                  capture_output=True, text=True, timeout=3)
            return done.stdout.strip()[:240] if done.returncode == 0 else None
        except (OSError, subprocess.TimeoutExpired):
            return None

    dependencies = {}
    for name in ("ai-local-clipping", "openai-whisper", "faster-whisper", "numpy", "opencv-python-headless"):
        try:
            dependencies[name] = version(name)
        except PackageNotFoundError:
            dependencies[name] = None
    status = probe("git", "status", "--porcelain", "--untracked-files=no")
    return {"commit": probe("git", "rev-parse", "HEAD"), "branch": probe("git", "branch", "--show-current"),
            "dirty": bool(status) if status is not None else None, "os": platform.system(), "arch": platform.machine(),
            "python": platform.python_version(), "cpu": platform.processor() or None,
            "gpu": probe("lspci", "-mm", "-d", "::0300"), "dependencies": dependencies,
            "ffmpeg": (probe("ffmpeg", "-version") or "").split("\n")[0],
            "ffprobe": (probe("ffprobe", "-version") or "").split("\n")[0], "ollama": probe("ollama", "--version")}


def begin_run(args, root: Path, run_id: str) -> None:
    args.diagnostic_root = root / "runs" / run_id
    config = {name: value for name, value in vars(args).items()
              if name.startswith(("source_edit_", "whisper_", "ollama_"))
              and name not in {"ollama_host", "whisper_prompt"}
              and type(value) in (int, float, bool, str)}
    atomic_json(args.diagnostic_root / "run.json", {"schema_version": 1, "status": "started", "run_id": run_id,
                                                   "environment": environment(), "effective_cli": config})


def finish_run(root: Path, report: dict, warnings: list[str], checkpoints: list) -> None:
    old = json.loads((root / "run.json").read_text(encoding="utf-8"))
    atomic_json(root / "run.json", {**old, **report, "warnings": warnings, "checkpoints": checkpoints})


def _select(root: Path, pattern: re.Pattern, requested: str | None) -> Path | None:
    if requested:
        if not pattern.fullmatch(requested) or not (root / requested).is_dir():
            raise ClipError("Versión o ejecución no disponible.")
        return root / requested
    if root.is_dir():
        return max((path for path in root.iterdir() if path.is_dir() and pattern.fullmatch(path.name)),
                   key=lambda path: path.stat().st_mtime_ns, default=None)
    return None


def _media(bundle, scratch: Path, original: Path, rows, frame_limit: int, fragment_limit: int) -> list[dict]:
    evidence = []
    for index, row in enumerate(rows[:max(frame_limit, fragment_limit)]):
        start, end = row["start"], row["end"]
        positions = (start, (start + end) / 2, max(start, end - .15))
        if index < frame_limit:
            for sample, at in enumerate(positions):
                local = scratch / f"{index:03d}-{sample}.jpg"
                run(["ffmpeg", "-v", "error", "-nostdin", "-ss", str(at), "-i", str(original),
                     "-vf", "scale=640:-2", "-frames:v", "1", "-threads", "1", str(local)],
                    capture=True, description="fotograma explícito de diagnóstico")
                name = f"media/{local.name}"
                bundle.write(local, name)
                evidence.append({"path": name, "candidate": row["id"], "time": at})
        if index < fragment_limit:
            at = max(start, positions[1]-1.5)
            local = scratch / f"{index:03d}.mp4"
            run(["ffmpeg", "-v", "error", "-nostdin", "-ss", str(at), "-i", str(original),
                 "-t", str(min(3, end-at)), "-vf", "scale=640:-2", "-map", "0:v:0", "-map", "0:a:0?",
                 "-c:v", "libx264", "-threads", "2", "-c:a", "aac", str(local)],
                capture=True, description="fragmento explícito de diagnóstico")
            name = f"media/{local.name}"
            bundle.write(local, name)
            evidence.append({"path": name, "candidate": row["id"], "time": at})
    return evidence


def export_bundle(root: Path, target: Path, *, level="safe", version_id=None, run_id=None, frames=0, fragments=0) -> dict:
    from .session import Session, read_json

    root, target = root.expanduser().resolve(), target.expanduser().resolve()
    if level not in {"safe", "standard", "full"} or not 0 <= frames <= 12 or not 0 <= fragments <= 4:
        raise ClipError("Configuración de exportación inválida.")
    if (frames or fragments) and level == "safe":
        raise ClipError("El modo audiovisual requiere nivel standard o full.")
    if not root.is_dir() or target.suffix != ".zip" or target.is_relative_to(root / "versions") or target.is_relative_to(root / "source"):
        raise ClipError("Indica una sesión existente y un ZIP fuera de las versiones y la fuente.")
    selected = _select(root / "versions", VERSION_ID, version_id) if not run_id or version_id else None
    manifest = read_json(selected / "manifest.json") if selected else {}
    scoped_run = run_id or manifest.get("run_id")
    journal = _select(root / "runs", RUN_ID, scoped_run) if scoped_run or selected is None else None
    if not version_id and not run_id:
        latest = _select(root / "runs", RUN_ID, None)
        if latest and (journal is None or latest.stat().st_mtime_ns > journal.stat().st_mtime_ns):
            data = read_json(latest / "run.json")
            if data.get("status") in {"started", "failed", "cancelled"}:
                journal, selected = latest, None
    if not selected and not journal:
        raise ClipError("La sesión carece de versiones y registros exportables.")
    sources = []
    if journal:
        sources.append(("run.json", journal / "run.json"))
        if level == "full":
            sources.append(("inference.private.json", journal / "inference.private.json"))
    if selected:
        sources.extend((name, selected / name) for name in
                       ("manifest.json", "edit_plan.json", "edit_report.json", "timeline_map.json", "validation.json"))
        if level != "safe":
            sources.append(("transcript.edited.json", selected / "edited_transcript.json"))
    elif journal and (journal / "edit_plan.json").is_file():
        sources.append(("edit_plan.json", journal / "edit_plan.json"))
    analysis = selected / "analysis" if selected else journal / "analysis"
    if not analysis.is_dir() and selected and journal:
        analysis = journal / "analysis"
    if selected and not analysis.is_dir() and not journal:
        analysis = root / "analysis"
    sources.extend((f"analysis/{name}", analysis / name)
                   for name in ANALYSIS if level != "safe" or name not in TRANSCRIPTS)
    files, missing = {}, []
    if (root / "session.json").is_file():
        session = read_json(root / "session.json")
        files["session.json"] = _sanitize({key: session.get(key) for key in
                                          ("session_id", "source_sha256", "schema_version")}, level)
    if journal:
        progress = journal / "structure.progress.jsonl"
        if progress.is_file():
            # A process killed mid-write can leave an incomplete last line.
            records = []
            with progress.open(encoding="utf-8") as stream:
                for line in stream:
                    try:
                        records.append(json.loads(line))
                    except ValueError:
                        continue
            files["structure.progress.json"] = _sanitize(records, level)
    rows = []
    for name, source in sources:
        if not source.is_file():
            missing.append(name)
            continue
        document = read_json(source)
        files[name] = _sanitize(document, level)
        if name == "edit_plan.json":
            rows = [{**item, "id": f"d{number}"} for number, item in enumerate(document["decisions"])]
            files[name]["decisions"] = [_sanitize(item, level) for item in rows]
            files[name]["validated_tokens"] = {
                normalized["id"]: document["validated_tokens"][raw["id"]]
                for normalized, raw in zip(rows, document["decisions"])
                if raw["id"] in document.get("validated_tokens", {})
            }
    review = Session.open(root).review_status(selected.name) if selected else None
    metadata = {"schema_version": 1, "level": level, "selected_version": selected.name if selected else None,
                "run_id": journal.name if journal else None, "missing": missing,
                "local_validation": "LOCAL_VALIDATION_PENDING",
                "human_review": {"APPROVED": "HUMAN_ACCEPTED", "REJECTED": "HUMAN_REJECTED"}.get(
                    review, "HUMAN_REVIEW_PENDING")}
    target.parent.mkdir(parents=True, exist_ok=True)
    with destination_lock(target.with_suffix(".zip.lock")), TemporaryDirectory(dir=target.parent) as temp:
        temp = Path(temp)
        temporary = temp / "bundle.zip"
        if target.exists():
            raise ClipError("El diagnóstico destino ya existe.")
        with ZipFile(temporary, "w", ZIP_DEFLATED) as bundle:
            for name, data in files.items():
                bundle.writestr(name, json.dumps(data, ensure_ascii=False, allow_nan=False))
            candidates = [row for row in rows if row.get("action") != "KEEP"]
            metadata["media"] = (_media(bundle, temp, Session.open(root).original(), candidates, frames, fragments)
                                 if frames or fragments else [])
            metadata["files"] = bundle.namelist()
            bundle.writestr("bundle.json", json.dumps(metadata, ensure_ascii=False))
        temporary.rename(target)
    return metadata


def replay_bundle(path: Path) -> dict:
    with ZipFile(path) as archive:
        if "edit_plan.json" not in archive.namelist() or archive.getinfo("edit_plan.json").file_size > 32*1024*1024:
            raise ClipError("El diagnóstico carece de una EDL utilizable.")
        plan = json.loads(archive.read("edit_plan.json"))
    if "speech_guards" not in plan:
        raise ClipError("Plan anterior a B10.2 sin guardas registradas.")
    candidates = [Decision(row["id"], row["start"], row["end"], row["category"], row["action"],
                           "diagnostic", "Replay") for row in plan["decisions"]]
    _, removed = validate_decisions(candidates, plan["duration"], [Interval(**item) for item in plan["speech_guards"]],
                                   {key: Interval(**item) for key, item in plan["validated_tokens"].items()})
    return {"matches_export": [asdict(item) for item in removed] == plan["removed"],
            "timeline_map": Timeline(plan["duration"], removed).to_dict(),
            "not_replayed": ["asr", "candidate_generation", "visual_analysis", "model_inference", "render"]}


def diagnostics_main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="clips diagnostics")
    actions = parser.add_subparsers(dest="action", required=True)
    export = actions.add_parser("export")
    export.add_argument("--session", type=Path, required=True)
    export.add_argument("--output", type=Path, required=True)
    export.add_argument("--version")
    export.add_argument("--run-id")
    export.add_argument("--level", default="safe", choices=("safe", "standard", "full"))
    export.add_argument("--frames", default=0, type=int)
    export.add_argument("--fragments", default=0, type=int)
    replay = actions.add_parser("replay")
    replay.add_argument("bundle", type=Path)
    args = parser.parse_args(argv)
    try:
        result = (replay_bundle(args.bundle) if args.action == "replay" else
                  export_bundle(args.session, args.output, level=args.level, version_id=args.version,
                                run_id=args.run_id, frames=args.frames, fragments=args.fragments))
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return int(result.get("matches_export") is False)
    except (ClipError, OSError, ValueError, KeyError, BadZipFile) as exc:
        parser.exit(1, f"Error: {exc}\n")
