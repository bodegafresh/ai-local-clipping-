"""Persistent local source, analysis and immutable edited artifacts."""

from __future__ import annotations

from dataclasses import asdict, dataclass, replace
from datetime import datetime, timezone
from html import escape
import json
from contextlib import ExitStack
from pathlib import Path
import re
import shutil
import tempfile
from time import perf_counter
from typing import Any

from ..asr_validation import VALIDATION_VERSION
from ..audio_enrich import AudioEnrichment
from ..checkpoints import Checkpoints, atomic_json, atomic_write, destination_lock, file_hash, fingerprint, sync_directory
from ..media import download_video, is_url, write_srt
from ..media_checkpoints import binary_identity
from ..schema import ClipCandidate, ClipError, clip_metadata, clip_post_text, normalize_source_url
from .diagnostics import ANALYSIS, RUN_ID
from .review_form import review_controls, row_controls
from .analysis import PROMPT, analyze, cached_visual, probe_streams
from .plan import (SCHEMA_VERSION, Decision, Interval, Timeline, load_decisions, protected_speech,
                   remap_enrichment, validate_decisions)
from .render import render_edited, validate_render

VERSION = re.compile(r"v[0-9]{3,}")
ARTIFACTS = ("edited_transcript.json", "edit_plan.json",
             "timeline_map.json", "edit_report.json", "edit_report.html", "validation.json", "enrichment.json")


def read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ClipError(f"No se pudo recuperar el artefacto local {path.name}.") from exc


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass(frozen=True)
class EditedSource:
    video: Path
    version: str
    manifest: dict
    timeline: Timeline

    @property
    def enrichment_path(self) -> Path:
        return self.video.parent / "enrichment.json"


class Session:
    def __init__(self, root: Path, source: dict):
        self.root = root
        self.source = source

    @classmethod
    def open(cls, root: Path) -> Session:
        root = root.expanduser().resolve()
        payload = read_json(root / "session.json")
        if not isinstance(payload, dict) or payload.get("schema_version") != SCHEMA_VERSION or not all(
            isinstance(payload.get(key), str) for key in ("source_path", "source_sha256", "session_id")
        ):
            raise ClipError("Sesión inválida o de otra versión.")
        return cls(root, payload)

    @classmethod
    def acquire(cls, input_value: str, root: Path | None, base: Path, *, offline: bool) -> tuple[Session, Path]:
        remote = is_url(input_value)
        if remote:
            root = root or base / f"remote-{fingerprint(input_value)[:20]}"
            root.mkdir(mode=0o700, parents=True, exist_ok=True)
            with destination_lock(root / ".session.lock"):
                if (root / "session.json").is_file():
                    session = cls.open(root)
                    if session.source.get("acquisition_url") != input_value:
                        raise ClipError("La URL de adquisición pertenece a otra sesión.")
                    return session, session.original()
                if offline:
                    raise ClipError("Modo offline: la URL requiere una fuente local verificada.")
                source_dir = root / "source"
                source_dir.mkdir(exist_ok=True)
                with tempfile.TemporaryDirectory(prefix=".download-", dir=source_dir) as stage:
                    downloaded = download_video(input_value, Path(stage))
                    video = source_dir / downloaded.name
                    if video.exists():
                        raise ClipError("Ya existe una descarga sin vincular. Utilízala como archivo local.")
                    downloaded.rename(video)
                return cls.initialize(root, video, file_hash(video), input_value), video
        video = Path(input_value).expanduser().resolve()
        if not video.is_file():
            raise ClipError(f"No existe el archivo: {video}")
        digest = file_hash(video)
        root = root or base / f"session-{digest[:20]}"
        root.mkdir(mode=0o700, parents=True, exist_ok=True)
        with destination_lock(root / ".session.lock"):
            if not (root / "session.json").is_file():
                return cls.initialize(root, video, digest, None), video
            session = cls.open(root)
            if session.source["source_sha256"] != digest:
                raise ClipError("La grabación no coincide con la huella original de la sesión.")
            if Path(session.source["source_path"]) != video:
                session.source = {**session.source, "source_path": str(video)}
                atomic_json(root / "session.json", session.source)
            return session, video

    @classmethod
    def initialize(cls, root: Path, video: Path, digest: str, url: str | None) -> Session:
        source = {"schema_version": SCHEMA_VERSION, "session_id": root.name, "source_sha256": digest,
                  "source_path": str(video), "acquisition_url": url, "created_at": now()}
        atomic_json(root / "session.json", source)
        return cls(root, source)

    def original(self) -> Path:
        path = Path(self.source["source_path"])
        if not path.is_file() or file_hash(path) != self.source["source_sha256"]:
            raise ClipError("El original cambió o fue movido. Proporciona su nueva ruta con --source-edit-session.")
        return path

    def version_dirs(self) -> list[Path]:
        return sorted((path for path in (self.root / "versions").glob("v*")
                       if path.is_dir() and VERSION.fullmatch(path.name)), key=lambda path: int(path.name[1:]))

    def read_version(self, version: str, *, explicit: bool = False) -> EditedSource:
        if not VERSION.fullmatch(version):
            raise ClipError("Identificador de versión inválido.")
        directory = self.root / "versions" / version
        if not directory.is_dir():
            raise ClipError(f"No existe la versión {version}.")
        manifest = read_json(directory / "manifest.json")
        if (not isinstance(manifest, dict) or manifest.get("schema_version") != SCHEMA_VERSION or manifest.get("version") != version
                or manifest.get("source_sha256") != self.source["source_sha256"]):
            raise ClipError("Versión incompatible con la sesión.")
        media_name = _media_name(manifest)
        declared = manifest.get("hashes", {})
        artifacts = (*ARTIFACTS, media_name)
        artifacts += tuple(f"analysis/{name}" for name in ANALYSIS if f"analysis/{name}" in declared)
        if "review/transcript.srt" in declared:
            artifacts += ("review/transcript.srt",)
        elif "edited_transcript.srt" in declared:
            artifacts += ("edited_transcript.srt",)
        for name in artifacts:
            path = directory / name
            if not path.is_file() or file_hash(path) != manifest.get("hashes", {}).get(name):
                raise ClipError(f"Artefacto inválido en {version}: {name}.")
        if self.review_status(version) == "REJECTED" and not explicit:
            raise ClipError("Indica explícitamente --source-edit-version para usar una versión rechazada.")
        plan = read_json(directory / "edit_plan.json")
        try:
            timeline = Timeline(plan["duration"], [Interval(**item) for item in plan["removed"]])
        except (AttributeError, KeyError, TypeError, ValueError) as exc:
            raise ClipError("La línea temporal no se pudo recuperar.") from exc
        if timeline.to_dict() != read_json(directory / "timeline_map.json"):
            raise ClipError("El mapa temporal no coincide con el plan validado.")
        return EditedSource(directory / media_name, version, manifest, timeline)

    def review_status(self, version: str) -> str:
        path = self.root / "review_history.json"
        history = read_json(path) if path.exists() else []
        return next((item["status"] for item in reversed(history) if item["version"] == version), "NOT_REVIEWED")

    def select(self, version: str | None) -> EditedSource:
        if version:
            return self.read_version(version, explicit=True)
        for directory in reversed(self.version_dirs()):
            if self.review_status(directory.name) != "REJECTED":
                return self.read_version(directory.name)
        raise ClipError("No hay versiones depuradas disponibles. Ejecuta primero --source-edit only.")

    def update_review(self, version: str, action: str, evaluation_path: Path | None) -> None:
        self.read_version(version, explicit=True)
        evaluation = read_json(evaluation_path) if evaluation_path else None
        if evaluation is not None:
            if not isinstance(evaluation, dict) or any(
                name in evaluation and (type(evaluation[name]) is not int or not 1 <= evaluation[name] <= 5)
                for name in ("information", "narrative", "voice", "visual", "cuts", "pace",
                             "personality", "education", "overall")
            ):
                raise ClipError("La evaluación debe ser un objeto JSON con puntuaciones de 1 a 5.")
        path = self.root / "review_history.json"
        with destination_lock(self.root / ".session.lock"):
            history = read_json(path) if path.exists() else []
            atomic_json(path, [*history, {"version": version, "status": action, "evaluation": evaluation, "at": now()}])

    def restore_artifact(self, version: str, source: Path) -> None:
        if not VERSION.fullmatch(version):
            raise ClipError("Identificador de versión inválido.")
        directory = self.root / "versions" / version
        manifest = read_json(directory / "manifest.json")
        if manifest.get("source_sha256") != self.source["source_sha256"] or manifest.get("version") != version:
            raise ClipError("Versión incompatible con la sesión.")
        source = source.expanduser().resolve()
        media_name = _media_name(manifest)
        digest = manifest.get("hashes", {}).get(media_name)
        if not digest or not source.is_file() or file_hash(source) != digest:
            raise ClipError("El archivo recuperado no coincide con la huella del video depurado.")
        with destination_lock(self.root / ".session.lock"):
            target = directory / media_name
            if target.exists():
                raise ClipError("La ruta de la versión ya contiene un video. La recuperación exige un destino vacío.")
            with tempfile.TemporaryDirectory(prefix=".recover-", dir=directory) as stage:
                copy = Path(stage) / media_name
                shutil.copyfile(source, copy)
                if file_hash(copy) != digest:
                    raise ClipError("El archivo cambió durante la recuperación.")
                copy.rename(target)
                sync_directory(directory)
        self.read_version(version, explicit=True)

    def register_publication(self, version: str, url: str) -> None:
        if version != "original":
            self.read_version(version, explicit=True)
        normalized = normalize_source_url(url)
        if not normalized:
            raise ClipError("Indica una URL HTTP(S) válida.")
        path = self.root / "publications.json"
        with destination_lock(self.root / ".session.lock"):
            items = read_json(path) if path.exists() else []
            if not any(item["version"] == version and item["url"] == normalized for item in items):
                from urllib.parse import urlsplit

                items.append({"version": version, "url": normalized, "platform": urlsplit(normalized).hostname,
                              "timestamp_domain": version, "verification": "user_declared", "at": now()})
                atomic_json(path, items)

    def publication(self, version: str) -> str | None:
        path = self.root / "publications.json"
        items = read_json(path) if path.exists() else []
        return next((item["url"] for item in reversed(items) if item["version"] == version), None)

    def compare(self) -> list[dict]:
        media = self.root / "analysis" / "media.json"
        duration = read_json(media).get("duration") if media.is_file() else None
        rows = [{"version": "original", "review_status": None, "cuts": 0, "removed_seconds": 0.0,
                 "duration": duration}]
        last_cuts: set[tuple] = set()
        for directory in self.version_dirs():
            edited = self.read_version(directory.name, explicit=True)
            report = read_json(edited.video.with_name("edit_report.json"))
            validation = read_json(edited.video.with_name("validation.json"))
            plan = read_json(edited.video.with_name("edit_plan.json"))
            intervals = plan["removed"]
            run_id = edited.manifest.get("run_id")
            journal = self.root / "runs" / run_id / "run.json" if isinstance(run_id, str) and RUN_ID.fullmatch(run_id) else None
            run_data = read_json(journal) if journal and journal.is_file() else {}
            asr = directory / "analysis" / "asr_validation.json"
            cuts = {(item["start"], item["end"]) for item in intervals}
            report.update({"review_status": self.review_status(edited.version), "validation": validation,
                           "commit": run_data.get("environment", {}).get("commit"),
                           "inference": run_data.get("counters", {}), "stage_timings": run_data.get("stages", []),
                           "settings": plan.get("settings", {}),
                           "asr_findings": len(read_json(asr).get("findings", [])) if asr.is_file() else None,
                           "reduction_ratio": report["removed_seconds"] / report["original_duration"],
                           "common_cuts_previous": len(cuts & last_cuts), "different_cuts_previous": len(cuts ^ last_cuts)})
            rows[0]["duration"] = report["original_duration"]
            rows.append(report)
            last_cuts = cuts
        return rows

    def refresh_publication(self, path: Path, version: str, url: str) -> None:
        """Update publication metadata for an already produced manifest, without touching media."""
        path = path.expanduser().resolve()
        payload = read_json(path)
        updates = []
        try:
            source_info = payload["trazabilidad"]["source_edit"]
            rows = payload["clips"]
            if source_info["session_id"] != self.source["session_id"] or not rows:
                raise ValueError
            effective = source_info["effective_source"]
            if version not in (effective, "original"):
                raise ClipError("La publicación corresponde a otra versión que no comparte esta línea temporal.")
            for index, row in enumerate(rows, 1):
                provenance = row["trazabilidad"]
                if provenance["original_source_hash"] != self.source["source_sha256"]:
                    raise ValueError
                start = provenance["original_intervals"][0]["start"] if version == "original" else row["inicio"]
                clip = ClipCandidate(
                    start=start, end=start + row["duracion_segundos"], title=row["titulo"],
                    description=row["descripcion"], tags=row["tags"], reason=row["razon"], score=row["score"],
                    rank=row["rank"], titulo_corto=row["titulo_corto"], descripcion_redes=row["descripcion_redes"],
                    hashtags=re.findall(r"#(\w+)", row["hashtags"]),
                )
                fields = clip_metadata(clip, index, url)
                row.update({key: fields[key] for key in ("source_url", "source_url_timestamp", "source_timestamp",
                                                        "texto_publicacion", "primer_comentario_fijado", "publicacion")})
                for field, suffix, body in (("metadatos", "json", None),
                                            ("texto", "txt", clip_post_text(clip, url))):
                    if not row.get(field):
                        continue
                    target = Path(row[field]).resolve()
                    if (target.name != f"clip_{index:02d}.{suffix}" or target == path
                            or target.is_relative_to(self.root / "versions")
                            or target.is_relative_to(self.root / "source") or not target.is_file()):
                        raise ValueError
                    if target.suffix == ".json":
                        body = read_json(target)
                        body.update({key: row[key] for key in ("source_url", "source_url_timestamp", "source_timestamp",
                                                               "texto_publicacion", "primer_comentario_fijado", "publicacion")})
                    updates.append((target, body))
            payload["fuente"].update({"url": url, "dominio_publicacion": version})
        except (ValueError, TypeError, KeyError, IndexError) as exc:
            raise ClipError("El manifiesto de clips no pertenece a esta sesión o está incompleto.") from exc
        with ExitStack() as locks:
            for lock in sorted({target.parent / ".ai-local-clipping.lock" for target, _ in updates}):
                locks.enter_context(destination_lock(lock))
            for target, body in updates:
                if isinstance(body, str):
                    atomic_write(target, body.encode("utf-8"))
                else:
                    atomic_json(target, body)
            atomic_json(path, payload)

    def snapshot_analysis(self, run_id: str) -> None:
        destination = self.root / "runs" / run_id / "analysis"
        destination.mkdir(parents=True, exist_ok=True)
        for name in ANALYSIS:
            source = self.root / "analysis" / name
            if source.is_file():
                shutil.copyfile(source, destination / name)

    def analyze_and_render(
        self, *, video: Path, duration: float, enrichment: AudioEnrichment, settings: dict, client: Any,
        cache: Checkpoints, warnings: list[str], plan_in: Path | None, plan_out: Path | None, render: bool,
        encoder: str, device: Path | None, streams: list[dict],
    ) -> EditedSource | None:
        start = perf_counter()
        digest = self.source["source_sha256"]
        imported = read_json(plan_in) if plan_in else None
        replacements = load_decisions(imported, digest, duration) if plan_in else []
        manual_ids = {item.id for item in replacements if item.action in {"REMOVE", "SHORTEN"}} if plan_in else None
        review_version = imported.get("review_base_version") if imported else None
        if review_version is not None:
            if not isinstance(review_version, str):
                raise ClipError("Identificador de versión inválido.")
            base = self.read_version(review_version, explicit=True)
            original_plan = read_json(base.video.with_name("edit_plan.json"))
            if imported.get("review_plan_sha256") != fingerprint(original_plan):
                raise ClipError("La revisión no corresponde al plan verificado.")
            decisions = [Decision(**item) for item in original_plan["decisions"]]
            tokens = {key: Interval(**item) for key, item in original_plan.get("validated_tokens", {}).items()}
            if cache.telemetry:
                cache.telemetry.resources["source_structure"] = {
                    **original_plan.get("structure", {}), "execution": "REUSED_FOR_HUMAN_REVIEW",
                }
        else:
            decisions, tokens = analyze(video, duration, enrichment.transcript, streams, settings, client, cache,
                                        digest, warnings, manual_ids=manual_ids)
        if plan_in:
            revised = {item.id for item in replacements}
            if len(revised) != len(replacements):
                raise ClipError("La revisión contiene identificadores duplicados.")
            defaults = {item.id: item for item in decisions}
            if review_version and not revised <= defaults.keys():
                raise ClipError("La revisión contiene identificadores ajenos a esa versión.")
            decisions = [item for item in decisions if item.id not in revised and
                         (review_version or item.action in {"KEEP", "REVIEW"})]
            for item in replacements:
                previous = defaults.get(item.id)
                if review_version and previous.action == "KEEP" and (
                    item.action != "KEEP" or item.interval != previous.interval
                ):
                    raise ClipError("La revisión modifica intervalos previamente protegidos.")
                if item.action in {"REMOVE", "SHORTEN"}:
                    within = previous and previous.start <= item.start < item.end <= previous.end
                    human = review_version and imported.get("confirm_visual_review") is True and within and any(
                        lo <= item.start + .001 and hi >= item.end - .001
                        for lo, hi in (settings.get("verified_silences") or [])
                    )
                    unchanged = previous and previous.interval == item.interval and previous.action in {"REMOVE", "SHORTEN"}
                    if human:
                        item = replace(item, evidence=("human_review", "confirmed_quiet"),
                                       reason="El usuario verificó la imagen del intervalo silencioso.")
                    elif not unchanged:
                        checked = (not review_version and settings["visual"] != "off" and
                                   0 <= item.start < item.end <= duration and cached_visual(video, item.interval, cache, digest))
                        if not checked:
                            item = replace(item, action="REVIEW",
                                           reason="Límites, silencio o confirmación visual insuficientes.")
                decisions.append(item)
        decisions, removed = validate_decisions(decisions, duration, protected_speech(enrichment.transcript), tokens)
        timeline = Timeline(duration, removed)
        if cache.telemetry:
            cache.telemetry.stage("source_edit_analysis", perf_counter() - start)
        model = client.text_models["source_editor"]
        journal = self.root / "runs" / cache.run_id
        structure = cache.telemetry.resources.get("source_structure", {}) if cache.telemetry else {}
        capture = [{"block": row["id"], **row["capture"]} for row in structure.get("blocks", []) if "capture" in row]
        structure = {**structure, "blocks": [{key: value for key, value in row.items() if key != "capture"}
                                           for row in structure.get("blocks", [])]}
        if cache.telemetry:
            cache.telemetry.resources["source_structure"] = structure
        if capture:
            atomic_json(journal / "inference.private.json", capture)
        plan = {"schema_version": SCHEMA_VERSION, "source_sha256": digest, "duration": duration, "settings": settings,
                "model": model, "model_digest": client.known_model_digest(model), "prompt_hash": fingerprint(PROMPT),
                "decisions": [asdict(item) for item in decisions], "structure": structure, "run_id": cache.run_id,
                "visual_inference": cache.telemetry.resources.get("source_visual_inference") if cache.telemetry else None,
                "review_base_version": review_version,
                "validated_tokens": {key: asdict(item) for key, item in tokens.items()},
                "speech_guards": [asdict(item) for item in protected_speech(enrichment.transcript)], "removed": [asdict(item) for item in removed],
                "kept": [asdict(span) for span in timeline.spans],
                "estimated_duration": timeline.edited_duration, "warnings": list(warnings)}
        plan_hash = fingerprint(plan)
        atomic_json(journal / "edit_plan.json", plan)
        analysis = journal / "analysis"
        if not analysis.is_dir():
            self.snapshot_analysis(cache.run_id)
        if plan_out:
            target = plan_out.expanduser().resolve()
            if target.suffix.lower() != ".json" or target == video.resolve():
                raise ClipError("--source-edit-plan-out debe ser un JSON distinto del original.")
            if target.is_relative_to(self.root / "versions"):
                raise ClipError("Exporta las correcciones fuera de las versiones inmutables.")
            atomic_json(target, plan)
        if not render:
            path = self.root / "plans" / f"{plan_hash}.json"
            atomic_json(path, plan)
            print(f"Plan de edición: {path}")
            return None

        decision_contract = {field: value for field, value in plan.items() if field not in {"warnings", "structure", "run_id"}}
        decision_contract["coverage"] = [structure.get("state"), structure.get("coverage")]
        key = fingerprint({"plan": decision_contract, "enrichment": asdict(enrichment), "encoder": encoder,
                           "renderer": 2, "device": str(device), "ffmpeg": binary_identity("ffmpeg"),
                           "ffprobe": binary_identity("ffprobe")})
        with destination_lock(self.root / ".session.lock"):
            directories = self.version_dirs()
            if not ({"source_edit_render", "source_edit_validation"} & cache.forced):
                for directory in reversed(directories):
                    try:
                        manifest = read_json(directory / "manifest.json")
                        if manifest.get("key") == key and self.review_status(directory.name) != "REJECTED":
                            version = self.read_version(directory.name)
                            if cache.telemetry:
                                cache.telemetry.event("cache", "source_edit_render", reason="hit")
                            print(f"Versión reutilizada: {directory.name}")
                            return version
                    except (ClipError, AttributeError):
                        warnings.append(f"{directory.name} tiene artefactos incompatibles. Se creará otra versión.")
            version = f"v{(int(directories[-1].name[1:]) + 1 if directories else 1):03d}"
            versions = self.root / "versions"
            versions.mkdir(exist_ok=True)
            with tempfile.TemporaryDirectory(prefix=".render-", dir=versions) as temporary:
                stage = Path(temporary) / version
                stage.mkdir()
                suffix = video.suffix.lower()
                if not removed and not re.fullmatch(r"\.[a-z0-9]{1,12}", suffix):
                    suffix = ".media"
                target = stage / ("edited" + (suffix if not removed else ".mp4"))
                rendering = perf_counter()
                effective_encoder, fallback = render_edited(video, target, timeline, encoder, device)
                if cache.telemetry:
                    cache.telemetry.stage("source_edit_render", perf_counter() - rendering)
                    if fallback:
                        cache.telemetry.event("fallback", "source_edit_render", reason="encoder")
                verifying = perf_counter()
                validation = validate_render(target, streams, timeline, original=video, original_sha256=digest,
                                             level=settings.get("validation", "quick"))
                if cache.telemetry:
                    cache.telemetry.stage("source_edit_validation", perf_counter() - verifying)
                mapped = remap_enrichment(enrichment, timeline)
                atomic_json(stage / "edit_plan.json", plan)
                atomic_json(stage / "timeline_map.json", timeline.to_dict())
                atomic_json(stage / "edited_transcript.json", mapped.transcript.to_dict())
                atomic_json(stage / "enrichment.json", asdict(mapped))
                (stage / "review").mkdir()
                write_srt(mapped.transcript, 0, timeline.edited_duration, stage / "review" / "transcript.srt")
                unresolved = any(item.action == "REVIEW" for item in decisions)
                processing = "DEGRADED" if fallback or (not removed and unresolved) else (
                    "VALIDATED" if removed else "NO_CHANGES"
                )
                report = {"version": version, "processing_status": processing, "media": target.name,
                          "run_id": cache.run_id, "structure": structure,
                          "reduction_ratio": (duration - timeline.edited_duration) / duration,
                          "cuts_per_minute": len(removed) * 60 / duration,
                          "no_changes_reason": ("review_pending" if unresolved else "no_safe_candidates") if not removed else None,
                          "source_editor": cache.telemetry.resources.get("source_editor_evidence") if cache.telemetry else None, "profile": settings["profile"], "model": model, "original_duration": duration,
                          "edited_duration": timeline.edited_duration, "removed_seconds": duration - timeline.edited_duration,
                          "cuts": len(removed), "encoder": effective_encoder, "seconds": perf_counter() - start,
                          "review_decisions": sum(item.action == "REVIEW" for item in decisions),
                          "protected_speech_intervals": len(protected_speech(enrichment.transcript)),
                          "warnings": [*warnings, *([fallback] if fallback else [])],
                          "decisions_by_category": {category: sum(item.category == category for item in decisions)
                                                    for category in sorted({item.category for item in decisions})}}
                atomic_json(stage / "validation.json", validation)
                atomic_json(stage / "edit_report.json", report)
                report_html(stage / "edit_report.html", video, decisions, timeline, report,
                            enrichment, mapped, plan)
                shutil.copytree(analysis, stage / "analysis")
                hashes = {name: file_hash(stage / name)
                          for name in (*ARTIFACTS, target.name, "review/transcript.srt",
                                       *(f"analysis/{name}" for name in ANALYSIS
                                         if (stage / "analysis" / name).is_file()))}
                atomic_json(stage / "manifest.json", {"schema_version": SCHEMA_VERSION, "version": version,
                            "key": key, "created_at": now(), "source_sha256": digest, "edit_plan_sha256": plan_hash,
                            "run_id": cache.run_id,
                            "profile": settings["profile"], "model": model, "media": target.name,
                            "asr_version": VALIDATION_VERSION, "processing_status": processing,
                            "hashes": hashes})
                stage.rename(versions / version)
                sync_directory(versions)
        return self.read_version(version)


def _media_name(manifest: dict) -> str:
    name = manifest.get("media", "edited.mp4")
    if not isinstance(name, str) or not re.fullmatch(r"edited\.[a-z0-9]{1,12}", name):
        raise ClipError("Nombre del artefacto audiovisual inválido.")
    return name


def report_html(
    path: Path, video: Path, decisions: list[Decision], timeline: Timeline, report: dict,
    original: AudioEnrichment, edited: AudioEnrichment, plan: dict,
) -> None:
    rows = []
    css, controls, script = review_controls(plan, report["version"])
    media = escape(report["media"], quote=True)
    for decision in decisions:
        at = max(0, decision.start - 1)
        mapped = timeline.original_to_edited(decision.start)
        if mapped is None:
            mapped = next((span.edited_start for span in timeline.spans if span.original_start >= decision.end),
                          timeline.edited_duration)
        before = original.transcript.text_for_range(at, min(timeline.original_duration, decision.end + 1))[:300]
        after = edited.transcript.text_for_range(max(0, mapped - 1), min(timeline.edited_duration, mapped + 1))[:300]
        evidence = escape(", ".join(decision.evidence))
        confidence = f"{decision.confidence:.2f}" if decision.confidence is not None else "—"
        rows.append(f"<tr data-decision><td>{escape(decision.category)}</td><td>{escape(decision.action)}</td>"
                    f"<td>{decision.start:.2f}–{decision.end:.2f}</td><td>{escape(decision.reason)}</td>"
                    f"<td>{confidence}<br>{evidence}</td>"
                    f"<td><details><summary>Comparar texto</summary><p>Original · {escape(before)}</p>"
                    f"<p>Depurado · {escape(after)}</p></details>"
                    f"<a href='{escape(video.as_uri(), quote=True)}#t={at:.3f}'>Original</a> "
                    f"<a href='{media}#t={max(0, mapped-1):.3f}'>Unión</a></td><td>{row_controls(decision)}</td></tr>")
    notice = "".join(f"<li>{escape(item)}</li>" for item in report["warnings"])
    html = (
        "<!doctype html><html lang='es'><meta charset='utf-8'><meta name='viewport' content='width=device-width'>"
        "<title>Revisión de edición</title><style>body{font:1rem system-ui;margin:2rem auto;padding:0 1rem;"
        "max-width:72rem;color-scheme:light dark}video{width:min(46%,32rem);vertical-align:top}td,th{padding:.5rem;"
        f"text-align:left}}table{{width:100%}}{css}</style><h1>Revisión de edición</h1>"
        f"<p>{escape(report['version'])} · {report['original_duration']:.2f} s → {report['edited_duration']:.2f} s · "
        f"{report['cuts']} cortes · cobertura semántica {report['structure'].get('coverage', 0):.0%}</p><ul>{notice}</ul>"
        f"{controls}"
        f"<h2>Original y depurado</h2><video controls preload='metadata' src='{escape(video.as_uri(), quote=True)}' "
        f"aria-label='Original'></video> <video controls preload='metadata' src='{media}' aria-label='Depurado'></video>"
        "<h2>Decisiones</h2><table><thead><tr><th>Categoría</th><th>Acción</th><th>Tiempo original (s)</th>"
        "<th>Justificación</th><th>Confianza y evidencia</th><th>Contexto</th><th>Revisión</th></tr></thead><tbody>" + "".join(rows) + "</tbody></table>"
        "<p><a href='review/transcript.srt'>Subtítulos</a> · <a href='edit_plan.json'>Plan</a></p>" + script + "</html>"
    )
    atomic_write(path, html.encode("utf-8"))
