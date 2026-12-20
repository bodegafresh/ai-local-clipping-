"""Run B10 analysis and publish immutable multi-source production versions."""

from __future__ import annotations

from dataclasses import asdict, replace
from html import escape
import json
from math import isfinite
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from time import monotonic
from uuid import uuid4

from ..checkpoints import Checkpoints, atomic_json, atomic_write, destination_lock, file_hash, fingerprint, sync_directory
from ..media_checkpoints import binary_identity
from ..schema import ClipError, ClipSettings, Transcript, srt_from_transcript
from ..source_edit.diagnostics import environment
from ..source_edit.plan import Interval
from ..source_edit.session import now, read_json
from ..telemetry import RunTelemetry
from .direction import choose_takes, direct, opportunities
from .project import Source, assemble, candidates, inventory, master_transcript, output_spec, source_key
from .render import effects_for, render, validate_master

VERSION = re.compile(r"v\d{3,}")
FILES = ("assembly.json", "effects.json", "direction.json", "takes.json", "timeline.json", "transcript.json",
         "transcript_provenance.json", "subtitles.srt", "clip_opportunities.json", "validation.json", "review.html")


def _transcript(payload: dict, duration: float) -> Transcript:
    if not payload.get("segmentos", payload.get("segments")):
        return Transcript([], payload.get("idioma"), duration)
    return Transcript.from_dict(payload)


def read_project(root: Path) -> dict:
    data = read_json(root / "project.json")
    if not isinstance(data, dict) or data.get("schema_version") != 1 or not isinstance(data.get("id"), str):
        raise ClipError("Proyecto de composición inválido.")
    return data


def version_dirs(root: Path) -> list[Path]:
    return sorted((path for path in (root / "versions").iterdir() if path.is_dir() and VERSION.fullmatch(path.name)),
                  key=lambda path: int(path.name[1:])) if (root / "versions").is_dir() else []


def checked_version(root: Path, requested: str | None, *, require_master: bool = False,
                    verify_media: bool = True) -> tuple[Path, dict]:
    project = read_project(root)
    if requested and not VERSION.fullmatch(requested):
        raise ClipError("Identificador de versión inválido.")
    history = review_history(root)
    rejected = {row["version"] for row in history if row["status"] == "REJECTED" and
                review_status(root, row["version"], history) == "REJECTED"}
    directory = root / "versions" / requested if requested else next((path for path in reversed(version_dirs(root))
        if path.name not in rejected and (not require_master or (path / "master.mp4").is_file())), None)
    if not directory or not directory.is_dir():
        raise ClipError("No hay una versión compatible del proyecto.")
    record = read_json(directory / "version.json")
    if record.get("version") != directory.name or record.get("project_id") != project["id"]:
        raise ClipError("La versión pertenece a otro proyecto.")
    names = (*FILES, "run.json", "source_analysis.json")
    if record.get("master"):
        if not (directory / "master.mp4").is_file():
            raise ClipError("Falta el maestro de la versión.")
        if verify_media:
            names += ("master.mp4",)
    elif require_master:
        raise ClipError("La versión contiene solo un plan.")
    if any(not (directory / name).is_file() or file_hash(directory / name) != record["hashes"].get(name)
           for name in names):
        raise ClipError("Un artefacto de la versión cambió. Genera otra versión antes de usarlo.")
    return directory, record


def review_history(root: Path) -> list[dict]:
    journal = root / "review-history.json"
    return read_json(journal) if journal.is_file() else []


def review_status(root: Path, version: str, history: list[dict] | None = None) -> str:
    if history is None:
        history = review_history(root)
    return next((row["status"] for row in reversed(history) if row["version"] == version), "NOT_REVIEWED")


def compare(root: Path) -> list[dict]:
    read_project(root)
    history = review_history(root)
    result = []
    for path in version_dirs(root):
        directory, record = checked_version(root, path.name, verify_media=False)
        report = read_json(directory / "validation.json")
        header = read_json(directory / "assembly.json")
        direction = read_json(directory / "direction.json")
        result.append({"version": path.name, "master": record["master"], "duration": report["duration"],
                       "state": record["state"], "review": review_status(root, path.name, history),
                       "choices": header["choices"], "frames": report.get("frames"), "encoder": report.get("encoder"),
                       "opportunities": len(read_json(directory / "clip_opportunities.json")),
                       "essential_issues": sum(issue["essential"] for issue in direction["issues"])})
    return result


def analyze_source(source: Source, root: Path, options: dict, config: dict, seconds: float, resume: bool) -> dict:
    from ..cli import main

    source_id = source_key(source, {key: options[key] for key in ("whisper_model", "whisper_backend", "offline")}
                           | {"language": config.get("language", "es"), "audio_track": source.audio_track})
    session = root / "analysis" / source_id
    session.mkdir(parents=True, mode=0o700, exist_ok=True)
    plan_path = session / "compose-plan.json"
    argv = [source.path, "--source-edit", "plan", "--source-edit-session", str(session),
            "--source-edit-plan-out", str(plan_path), "-o", str(session / "source.json"),
            "--cache-dir", str(root / "cache" / "sources"), "--no-clean-audio",
            "--source-edit-profile", options["profile"], "--source-edit-silence-threshold", str(options["silence"]),
            "--source-edit-budget", str(seconds), "--whisper-model", options["whisper_model"],
            "--whisper-backend", options["whisper_backend"], "--whisper-language", config.get("language", "es")]
    models = config.get("models", {})
    if models.get("source_editor"):
        argv += ["--source-edit-model", models["source_editor"]]
    if models.get("visual_director"):
        argv += ["--source-edit-visual-model", models["visual_director"]]
    if config.get("edit_preferences"):
        preferences_path = session / "compose-preferences.json"
        atomic_json(preferences_path, config["edit_preferences"])
        argv += ["--source-edit-preferences", str(preferences_path)]
    if source.audio_track is not None:
        argv += ["--audio-track", str(source.audio_track)]
    if source.transcript:
        argv += ["--transcript", source.transcript]
    if options["offline"]:
        argv += ["--offline"]
    if resume:
        argv += ["--resume"]
    code = main(argv)
    if code == 130:
        raise KeyboardInterrupt
    if code:
        raise ClipError(f"Falló el análisis de {source.id}. Consulta su informe y reanuda la producción.")
    plan = read_json(plan_path)
    if plan.get("source_sha256") != source.sha256 or file_hash(Path(source.path)) != source.sha256:
        raise ClipError("El original cambió durante el análisis.")
    evidence = read_json(session / "analysis" / "asr_validation.json")
    track = evidence["selected_audio_track"]
    return {"plan": plan, "transcript": _transcript(read_json(session / "analysis" / "transcript.json"), source.duration),
            "audio_track": track, "silence": evidence["track_silences"][track] if track is not None else [],
            "asr_findings": evidence["findings"], "analysis_id": source_id}


def _validate_config(config: dict) -> None:
    for key in ("output", "effects_options", "models", "edit_preferences"):
        if key in config and not isinstance(config[key], dict):
            raise ClipError(f"{key} debe ser un objeto JSON.")
    if any(not isinstance(value, str) or not value.strip() for value in config.get("models", {}).values()):
        raise ClipError("El nombre de cada modelo debe ser texto.")
    if "expected_chapters" in config and not isinstance(config["expected_chapters"], list):
        raise ClipError("expected_chapters debe ser una lista.")
    for key in ("language", "title", "topic", "objective", "audience", "style"):
        if key in config and not isinstance(config[key], str):
            raise ClipError(f"{key} debe ser texto.")
    if config.get("style", "educar") not in {"auto", "educar", "vender", "humor", "debate", "noticias", "gaming"}:
        raise ClipError("Estilo editorial inválido.")
    ranges = config.get("clip_ranges", [[25, 55], [40, 70]])
    count = config.get("clip_count", 5)
    if type(count) is not int or not 1 <= count <= 100 or not isinstance(ranges, list) or not 1 <= len(ranges) <= 8:
        raise ClipError("Configura 1–100 clips y 1–8 rangos de duración.")
    for row in ranges:
        if not isinstance(row, list) or len(row) != 2 or any(type(n) not in (int, float) or not isfinite(n) for n in row):
            raise ClipError("clip_ranges debe contener pares [mínimo, máximo].")
        ClipSettings(count, *row).validate()


def _correct(root: Path, corrections: Path | None, sources: list[Source]) -> tuple[dict[int, int], set[str], dict]:
    if not corrections:
        return {}, set(), {}
    request = read_json(corrections)
    if not isinstance(request, dict) or not isinstance(request.get("base_version"), str):
        raise ClipError("La corrección debe referenciar una versión base.")
    directory, _ = checked_version(root, request["base_version"], verify_media=False)
    plan = read_json(directory / "assembly.json")
    if request.get("base_plan_sha256") != file_hash(directory / "assembly.json"):
        raise ClipError("La corrección no corresponde al plan base.")
    if [(row["id"], row["sha256"]) for row in plan["sources"]] != [(s.id, s.sha256) for s in sources]:
        raise ClipError("Las fuentes cambiaron desde la revisión.")
    try:
        picks = {int(key): value for key, value in request.get("takes", {}).items()}
        keep = set(request.get("keep_whole_sources", []))
        if (not all(type(value) is int and value >= 0 for value in picks.values())
                or not keep <= {source.id for source in sources}):
            raise ValueError
        saved = read_json(directory / "source_analysis.json")
        retained = dict(plan.get("retained_intervals", {}))
        for source_id, identifiers in request.get("keep_decisions", {}).items():
            decisions = {row["id"]: row for row in saved[source_id]["plan"]["decisions"]}
            if not isinstance(identifiers, list) or not all(isinstance(item, str) and item in decisions for item in identifiers):
                raise ValueError
            retained[source_id] = [*retained.get(source_id, []), *[{
                "start": decisions[item]["start"], "end": decisions[item]["end"],
            } for item in identifiers]]
    except (AttributeError, KeyError, ValueError, TypeError) as exc:
        raise ClipError("Selecciona tomas y conservaciones de la versión base.") from exc
    existing = plan["choices"]
    return ({**{int(group): take for group, take in existing.items()}, **picks},
            keep | set(plan.get("keep_whole_sources", [])), retained)


def build(root: Path, args) -> dict:
    with destination_lock(root / ".compose.lock"):
        project_path = root / "project.json"
        if project_path.exists():
            project = read_project(root)
        else:
            if any(path.name != ".compose.lock" for path in root.iterdir()):
                raise ClipError("El destino de producción debe ser un proyecto existente o una carpeta vacía.")
            project = {"schema_version": 1, "id": uuid4().hex, "created_at": now()}
            atomic_json(project_path, project)
        run_id = uuid4().hex
        journal = root / "runs" / run_id / "run.json"
        started = monotonic()
        run = {"run_id": run_id, "project_id": project["id"], "started_at": now(), "status": "RUNNING",
               "environment": environment(), "steps": []}
        atomic_json(journal, run)
        try:
            result = _build(root, project, args, run, journal)
        except (OSError, ClipError, ValueError, KeyboardInterrupt) as exc:
            run.update(status="CANCELLED" if isinstance(exc, KeyboardInterrupt) else "FAILED", error=str(exc))
            raise
        finally:
            run.update(seconds=monotonic()-started, finished_at=now())
            atomic_json(journal, run)
        return result


def _build(root: Path, project: dict, args, trace: dict, journal: Path) -> dict:
    request_path = root / "request.json"
    prior = read_json(request_path) if request_path.exists() else {}
    if args.sources or args.folder or args.manifest:
        acquisition = {"sources": [str(path.expanduser().resolve()) for path in args.sources],
                       "folder": str(args.folder.expanduser().resolve()) if args.folder else None,
                       "manifest": str(args.manifest.expanduser().resolve()) if args.manifest else None}
    else:
        acquisition = prior.get("acquisition", {})
    if not acquisition:
        raise ClipError("Faltan las fuentes de la producción.")
    manifest = Path(acquisition["manifest"]) if acquisition["manifest"] else None
    config = read_json(manifest) if manifest else {}
    if not isinstance(config, dict) or config.get("schema_version", 1) != 1:
        raise ClipError("Manifiesto de producción inválido.")
    _validate_config(config)
    rows = candidates([Path(item) for item in acquisition["sources"]],
                      Path(acquisition["folder"]) if acquisition["folder"] else None, manifest, config)
    sources = inventory(rows, root)
    audio_video = {source.id: source.sha256 for source in sources}
    trace["sources"] = audio_video
    trace["steps"].append({"stage": "inventory", "status": "COMPLETE", "count": len(sources)})
    new_input = bool(args.sources or args.folder or args.manifest)
    if args.corrections or new_input:
        picks, keep, retained = _correct(root, args.corrections, sources)
    else:
        picks = {int(key): value for key, value in prior.get("takes", {}).items()}
        keep = set(prior.get("keep_whole_sources", [])) & set(audio_video)
        retained = {key: value for key, value in prior.get("retained_intervals", {}).items() if key in audio_video}
    picks.update(dict(args.take))
    sources = [replace(source, protected=(*source.protected, *(Interval(**row) for row in retained.get(source.id, []))))
               for source in sources]
    defaults = {"profile": "conservative", "silence": 40, "effects": "off", "whisper_model": "medium",
                "whisper_backend": "auto", "budget": None, "acceleration": "cpu", "offline": False}
    options = {key: getattr(args, key) if getattr(args, key) is not None else config.get(
        key, prior.get("options", {}).get(key, value)) for key, value in defaults.items()}
    if options["profile"] not in {"conservative", "balanced", "aggressive"} or not isinstance(options["silence"], (int, float)) \
            or not .1 <= options["silence"] <= 86400:
        raise ClipError("Perfil o umbral de silencio inválido.")
    duration = sum(source.duration for source in sources)
    budget = options["budget"] if options["budget"] is not None else min(3600, max(90, duration*.3, len(sources)*25))
    if type(budget) not in (int, float) or not 0 <= budget < float("inf"):
        raise ClipError("El presupuesto debe ser finito y no negativo.")
    if options["acceleration"] not in {"auto", "cpu"} or type(options["offline"]) is not bool:
        raise ClipError("Aceleración u opción offline inválida.")
    if not isinstance(options["whisper_model"], str) or options["whisper_backend"] not in {"auto", "openai", "faster", "cli"}:
        raise ClipError("Configuración de Whisper inválida.")
    if Path(options["whisper_model"]).expanduser().exists():
        options["whisper_model"] = str(Path(options["whisper_model"]).expanduser().resolve())
    output_overrides = {**prior.get("output_overrides", {}), **{key: getattr(args, key) for key in
                        ("width", "height", "fps") if getattr(args, key) is not None}}
    atomic_json(request_path, {"acquisition": acquisition, "options": options, "output_overrides": output_overrides,
                               "takes": picks, "keep_whole_sources": sorted(keep), "retained_intervals": retained})
    trace.update(options=options, budget_seconds=budget)
    atomic_json(journal, trace)
    analyses = {}
    for source in sources:
        print(f"Analizando grupo {source.group}, toma {source.take}", flush=True)
        started = monotonic()
        share = .75 * budget * (.5 * source.duration / duration + .5 / len(sources))
        analyses[source.id] = analyze_source(source, root, options, config, share, args.resume)
        trace["steps"].append({"stage": "source_analysis", "source_id": source.id, "seconds": monotonic()-started,
                               "status": analyses[source.id]["plan"].get("structure", {}).get("state", "UNKNOWN")})
        atomic_json(journal, trace)
    selected, comparison = choose_takes(sources, analyses, picks)
    cache = Checkpoints(root / "cache" / "director", resume=args.resume)
    cache.telemetry = RunTelemetry(trace["run_id"])
    direction = direct(selected, analyses, config, .25 * budget, cache)
    trace["director_metrics"] = cache.telemetry.report("complete", exit_code=0, error_kind=None)
    technical = {source.id: {"analysis_id": detail["analysis_id"], "audio_track": detail["audio_track"],
                            "asr_findings": detail["asr_findings"], "plan": detail["plan"]}
                 for source in sources if (detail := analyses[source.id])}
    spec = output_spec(selected, {**config.get("output", {}), **output_overrides})
    spans = assemble(selected, analyses, spec, {row["group"]: row for row in direction["chapters"]}, keep)
    effects = effects_for(spans, options["effects"], config.get("effects_options", {}))
    language = config.get("language")
    if not language or language == "auto":
        language = next((analyses[source.id]["transcript"].language for source in selected
                         if analyses[source.id]["transcript"].language), None)
    transcript, provenance = master_transcript(spans, analyses, language)
    plan = {"schema_version": 1, "project_id": project["id"], "sources": [asdict(source) for source in sources],
            "choices": {str(source.group): source.take for source in selected}, "selected_sources": [s.id for s in selected],
            "keep_whole_sources": sorted(keep), "retained_intervals": retained, "output": spec, "spans": spans,
            "context": {key: config.get(key) for key in ("title", "topic", "objective", "audience", "language", "style",
                                                           "platforms", "expected_chapters")},
            "assumptions": [] if config.get("objective") else ["ordered_single_topic", "objective_not_declared"],
            "clip_settings": {"count": config.get("clip_count", 5), "ranges": config.get("clip_ranges", [[25, 55], [40, 70]])},
            "effects_profile": options["effects"], "edit_profile": options["profile"]}
    return _publish(root, args, plan, effects, direction, comparison, technical, transcript, provenance, config, trace)


def _publish(root, args, plan, effects, direction, comparison, technical, transcript, provenance, config, trace):
    directories = version_dirs(root)
    number = int(directories[-1].name[1:]) + 1 if directories else 1
    version = f"v{number:03d}"
    target = root / "versions" / version
    target.parent.mkdir(exist_ok=True)
    wants_master = not args.plan_only
    essential = any(issue["essential"] for issue in direction["issues"])
    ranges = config.get("clip_ranges", [[25, 55], [40, 70]])
    hints = opportunities(transcript, plan["spans"], version, config.get("clip_count", 5), ranges,
                          config.get("style", "educar"), config.get("topic"))
    # Editorial labels, clip preferences and review metadata do not change the encoded pixels or samples.
    excluded = {"chapter", "origin", "evidence", "protected_intervals", "validation"}
    key = fingerprint({"spec": plan["output"], "spans": [{k: v for k, v in row.items() if k not in excluded}
                      for row in plan["spans"]], "effects": [item["settings"] | {"span": item["span"]} for item in effects],
                      "acceleration": trace["options"]["acceleration"], "renderer": 3, "ffmpeg": binary_identity("ffmpeg")})
    with TemporaryDirectory(prefix=".staging-", dir=target.parent) as staging:
        stage = Path(staging)
        validation = {"status": "PLAN_VALIDATED", "duration": transcript.duration}
        if wants_master:
            encoder, warnings, reused, hits = None, [], None, 0
            if args.resume:
                for candidate in reversed(directories):
                    old = read_json(candidate / "version.json")
                    if old.get("render_key") == key and old.get("master"):
                        try:
                            checked_version(root, candidate.name, require_master=True)
                        except ClipError:
                            continue
                        # Link immutable media on the same filesystem to avoid an unnecessary copy.
                        (stage / "master.mp4").hardlink_to(candidate / "master.mp4")
                        validation = read_json(candidate / "validation.json")
                        encoder, warnings, reused = validation["encoder"], validation.get("warnings", []), candidate.name
                        break
            if not reused:
                acceleration = trace["options"]["acceleration"]
                encoder, warnings, hits = render(plan, effects, stage, acceleration=acceleration,
                                                 checkpoint=root / "cache" / "render" if args.resume else None)
                validation = validate_master(stage / "master.mp4", plan)
                warnings.extend(validation["warnings"])
            validation.update(encoder=encoder, warnings=warnings, reused_version=reused, reused_spans=hits)
        for source in plan["sources"]:
            if file_hash(Path(source["path"])) != source["sha256"]:
                raise ClipError("Una fuente cambió antes de publicar la versión.")
        state = "NEEDS_RECORDING" if essential else "PLANNED" if not wants_master else "COMPLETE"
        semantic_states = {entry["plan"].get("structure", {}).get("state") for entry in technical.values()}
        if state == "COMPLETE":
            if validation.get("warnings") or any(entry["plan"].get("warnings") for entry in technical.values()):
                state = "DEGRADED"
            elif trace["budget_seconds"] == 0:
                state = "DETERMINISTIC"
            elif direction["state"] != "COMPLETE" or semantic_states - {"COMPLETED", "SKIPPED"}:
                state = "PARTIAL"
        payloads = {"assembly": plan, "effects": effects, "direction": direction, "takes": comparison,
                    "timeline": {"schema_version": 1, "fps": plan["output"]["fps"], "spans": plan["spans"]},
                    "transcript": transcript.to_dict(), "transcript_provenance": provenance,
                    "clip_opportunities": hints, "validation": validation, "source_analysis": technical}
        trace.update(status=state, version=version, finished_at=now())
        payloads["run"] = trace
        for path, value in payloads.items():
            atomic_json(stage / f"{path}.json", value)
        atomic_write(stage / "subtitles.srt", srt_from_transcript(transcript, 0, transcript.duration).encode())
        record = {"schema_version": 1, "project_id": plan["project_id"], "version": version,
                  "master": wants_master, "state": state, "render_key": key, "run_id": trace["run_id"],
                  "auto_authorized": args.auto, "created_at": now()}
        review = report_html(record, plan, comparison, direction, effects, hints, technical,
                             file_hash(stage / "assembly.json"))
        atomic_write(stage / "review.html", review.encode())
        record["hashes"] = {path.name: file_hash(path) for path in stage.iterdir() if path.is_file()}
        atomic_json(stage / "version.json", record)
        sync_directory(stage)
        stage.rename(target)
        sync_directory(target.parent)
    return {**record, "directory": str(target), "duration": transcript.duration, "opportunities": len(hints)}


def report_html(record, plan, comparison, direction, effects, hints, technical, digest):
    esc = lambda value: escape(str(value), quote=True)
    videos = []
    for source in plan["sources"]:
        title = f"Grupo {source['group']} · Toma {source['take']}"
        rows = technical[source["id"]]["plan"]["decisions"]
        cuts = "".join(f"<li>{item['start']:.2f}–{item['end']:.2f} s · {esc(item['action'])} · "
                       f"{esc(item['category'])} · {esc(item['id'])}</li>"
                       for item in rows) or "<li>Sin decisiones de corte</li>"
        videos.append(f'<details><summary>{title}</summary><video controls preload="none" '
                      f'src="{esc(Path(source["path"]).as_uri())}"></video><p>ID {esc(source["id"])}</p><ul>{cuts}</ul></details>')
    correction = {"base_version": record["version"], "base_plan_sha256": digest, "takes": plan["choices"],
                  "keep_whole_sources": plan["keep_whole_sources"], "keep_decisions": {}}
    corrections = esc(json.dumps(correction, indent=2))
    blocks = (("Tomas y alternativas", comparison), ("Capítulos y alertas", direction), ("Efectos", effects),
              ("Oportunidades de clips", hints))
    details = "".join(f"<details><summary>{title}</summary><pre>{esc(json.dumps(value, ensure_ascii=False, indent=2))}"
                      "</pre></details>" for title, value in blocks)
    seams = "".join(f'<li><a href="master.mp4#t={row["master_start"]:.3f}">'
                    f'{row["master_start"]:.2f} s</a> · grupo {row["group"]} · toma {row["take"]}</li>'
                    for row in plan["spans"]) if record["master"] else ""
    master_video = '<video controls src="master.mp4" preload="metadata"></video>' if record["master"] else ""
    return f'''<!doctype html><html lang="es"><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>Revisión de producción</title><style>body{{font:1rem system-ui;max-width:70rem;margin:2rem auto;padding:0 1rem}}
video,textarea{{width:min(100%,55rem)}} details,li{{margin:1rem 0}} pre{{overflow:auto}} textarea{{min-height:10rem}}</style>
<h1>Revisión de producción {esc(record['version'])}</h1><p>{esc(record['state'])}</p>{master_video}<ul>{seams}</ul>
<h2>Grabaciones y cortes</h2>{''.join(videos)}{details}<h2>Correcciones</h2>
<label for="correction">Selecciona tomas o conserva fuentes completas</label><br><textarea id="correction">{corrections}</textarea>
<p><button id="save">Descargar correcciones JSON</button></p><script>
document.querySelector('#save').onclick=()=>{{const field=document.querySelector('#correction');
try{{JSON.parse(field.value);const a=document.createElement('a');const url=URL.createObjectURL(new Blob([field.value],{{type:'application/json'}}));
a.href=url;a.download='compose-review.json';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);}}
catch{{field.setCustomValidity('Revisa la sintaxis JSON');field.reportValidity();field.setCustomValidity('');}}}};
</script></html>'''
