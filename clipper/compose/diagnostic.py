"""Portable, media-free reproducer for deterministic assembly decisions."""

from __future__ import annotations

import io
import json
from pathlib import Path
import re
from zipfile import BadZipFile, ZIP_DEFLATED, ZipFile

from ..checkpoints import atomic_write
from ..schema import ClipError
from ..source_edit.diagnostics import _sanitize
from ..source_edit.session import read_json
from .project import validate_timeline
from .workflow import checked_version, compare, read_project


_IDENTITIES = {"id", "source_id", "sha256", "selected_sources", "selected", "project_id", "analysis_id", "base_plan_sha256"}
_HEX_ID = re.compile(r"(?:s\d+t\d+-)?[0-9a-f]{12,64}")


def safe_record(value, field=""):
    if isinstance(value, dict):
        return {key: safe_record(item, key) for key, item in value.items() if key not in {
            "path", "transcript", "context", "warnings", "error", "opening", "development", "conclusion", "topic",
            "excerpts", "capture", "reason", "title", "response", "command", "model", "requested_model", "effective_model",
        }}
    if isinstance(value, (list, tuple)):
        return [safe_record(item, field) for item in value]
    if isinstance(value, str) and field in _IDENTITIES and _HEX_ID.fullmatch(value):
        return value
    return _sanitize(value, "safe", field)


def export(root: Path, target: Path, version: str | None) -> dict:
    read_project(root)
    names = ("assembly", "effects", "direction", "takes", "timeline", "clip_opportunities", "validation",
             "source_analysis", "run")
    data = {}
    if version or (root / "versions").is_dir() and list((root / "versions").glob("v[0-9]*")):
        directory, info = checked_version(root, version, verify_media=False)
        data.update({name: safe_record(read_json(directory / f"{name}.json")) for name in names})
        data["comparison"] = safe_record(compare(root))
        data["version"] = safe_record(info)
    else:
        runs = list((root / "runs").glob("*/run.json"))
        if not runs:
            raise ClipError("No hay diagnósticos de ejecución disponibles.")
        data["run"] = safe_record(read_json(max(runs, key=lambda path: path.stat().st_mtime_ns)))
    if target.suffix.lower() != ".zip" or target.exists() or target.resolve().is_relative_to(root / "versions"):
        raise ClipError("El diagnóstico requiere un ZIP nuevo fuera de versiones inmutables.")
    manifest = {"schema_version": 1, "operation": "compose", "levels": ["safe"],
                "artifacts": [f"{name}.json" for name in data], "includes_media": False}
    with io.BytesIO() as buffer:
        with ZipFile(buffer, "w", compression=ZIP_DEFLATED) as archive:
            for name, value in {"manifest": manifest, **data}.items():
                archive.writestr(f"{name}.json", json.dumps(value, ensure_ascii=False, indent=2))
        atomic_write(target, buffer.getvalue())
    return manifest


def replay(path: Path) -> dict:
    try:
        with ZipFile(path) as archive:
            def read(name):
                info = archive.getinfo(f"{name}.json")
                if info.file_size > 25_000_000:
                    raise ClipError("Artefacto de diagnóstico demasiado grande.")
                return json.loads(archive.read(info))
            metadata = read("manifest")
            if metadata.get("operation") != "compose" or metadata.get("schema_version") != 1:
                raise ClipError("El ZIP no contiene un diagnóstico de composición compatible.")
            if "assembly.json" not in metadata["artifacts"]:
                return {"status": "MISSING_PLAN", "run": read("run").get("status")}
            plan, timeline = read("assembly"), read("timeline")
            source_rows = {source["id"]: source for source in plan["sources"]}
            durations = {sid: source_rows[sid]["duration"] for sid in plan["selected_sources"]}
            validate_timeline(plan["spans"], durations, plan["output"]["fps"])
            if timeline["spans"] != plan["spans"] or timeline["fps"] != plan["output"]["fps"] or any(
                row["source_sha256"] != source_rows[row["source_id"]]["sha256"] for row in plan["spans"]
            ):
                raise ClipError("El mapa temporal exportado no coincide con el plan.")
            return {"status": "VALIDATED", "spans": len(plan["spans"]), "duration": plan["spans"][-1]["master_end"],
                    "replayed": ["source_order", "source_identity", "timeline"],
                    "not_replayed": ["asr", "inference", "visual", "audio", "render"]}
    except (BadZipFile, OSError, KeyError, ValueError, TypeError) as exc:
        raise ClipError("No se pudo reproducir el diagnóstico del compositor.") from exc
