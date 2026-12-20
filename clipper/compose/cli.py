"""Independent entry points for planning, rendering, review, and downstream clips."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from ..checkpoints import atomic_json, destination_lock
from ..schema import ClipError
from ..source_edit.session import now, read_json
from . import diagnostic
from .project import master_to_sources
from .render import EFFECT_PROFILES
from .workflow import build, checked_version, compare, read_project, review_history, review_status


def _pick(raw: str) -> tuple[int, int]:
    try:
        group, take = map(int, raw.split(":"))
        if group > 0 and take >= 0:
            return group, take
    except ValueError:
        pass
    raise argparse.ArgumentTypeError("Usa GRUPO:TOMA, por ejemplo 2:1.")


def parser() -> argparse.ArgumentParser:
    cli = argparse.ArgumentParser(prog="clips compose", description="Producción local a partir de varias grabaciones")
    sub = cli.add_subparsers(dest="command", required=True)
    render = sub.add_parser("build", help="Construye un plan o un maestro")
    render.add_argument("--project", type=Path, required=True)
    render.add_argument("sources", type=Path, nargs="*", help="Fuentes raw_N con orden numérico")
    render.add_argument("--folder", type=Path)
    render.add_argument("--manifest", type=Path)
    render.add_argument("--profile", choices=("conservative", "balanced", "aggressive"))
    render.add_argument("--silence", type=float, help="Umbral de silencio largo, 40 s por defecto")
    render.add_argument("--effects", choices=EFFECT_PROFILES)
    render.add_argument("--whisper-model")
    render.add_argument("--whisper-backend", choices=("auto", "openai", "faster", "cli"))
    render.add_argument("--budget", type=float, help="Segundos de inferencia en Ollama. 0 usa reglas locales")
    render.add_argument("--acceleration", choices=("cpu", "auto"))
    for key in ("width", "height", "fps"):
        render.add_argument(f"--{key}", type=int)
    render.add_argument("--take", action="append", type=_pick, default=[])
    render.add_argument("--corrections", type=Path)
    render.add_argument("--plan-only", action="store_true")
    render.add_argument("--auto", action="store_true", help="Autoriza clips sin aprobación humana del maestro")
    render.add_argument("--offline", action="store_true", default=None)
    render.add_argument("--resume", action="store_true")
    for name, help_text in (("review", "Abre, aprueba o rechaza una versión"), ("compare", "Compara versiones"),
                            ("diagnostics", "Exporta un ZIP portable"), ("clips", "Genera clips desde el maestro"),
                            ("feedback", "Resume evaluaciones editoriales registradas"),
                            ("recheck", "Retranscribe una unión con un modelo Whisper local"),
                            ("map", "Recupera los intervalos originales de un intervalo maestro")):
        target = sub.add_parser(name, help=help_text)
        target.add_argument("--project", type=Path, required=True)
        if name not in {"compare", "feedback"}:
            target.add_argument("--version")
        if name == "review":
            target.add_argument("--action", choices=("show", "approve", "reject"), default="show")
            target.add_argument("--evaluation", type=Path, help="Puntuaciones editoriales JSON de 1 a 5")
        elif name == "diagnostics":
            target.add_argument("--output", required=True, type=Path)
        elif name == "map":
            target.add_argument("start", type=float)
            target.add_argument("end", type=float)
        elif name == "clips":
            target.add_argument("clip_args", nargs=argparse.REMAINDER, help="Flags del clipping después de --")
        elif name == "feedback":
            target.add_argument("--draft", type=Path, help="Exporta preferencias sugeridas para aprobación humana")
        elif name == "recheck":
            target.add_argument("--at", type=float, required=True, help="Tiempo maestro de la unión")
            target.add_argument("--radius", type=float, default=3.0)
            target.add_argument("--whisper-model", type=Path, required=True)
            target.add_argument("--language", default="es")
            target.add_argument("--output", type=Path, required=True)
    replay = sub.add_parser("replay", help="Valida un ZIP exportado, sin los originales")
    replay.add_argument("bundle", type=Path)
    prepare = sub.add_parser("prepare", help="Crea una guía de grabación antes de producir")
    for field in ("topic", "objective", "audience"):
        prepare.add_argument(f"--{field}", required=True)
    prepare.add_argument("--duration", type=int, default=720, help="Duración objetivo en segundos")
    prepare.add_argument("--clips", type=int, default=5)
    prepare.add_argument("--clip-range", type=float, nargs=2, action="append")
    prepare.add_argument("--demo", action="append", default=[])
    prepare.add_argument("--style", default="educar")
    prepare.add_argument("--language", default="es")
    prepare.add_argument("--output", type=Path, required=True)
    return cli


def _output(value):
    print(json.dumps(value, ensure_ascii=False, indent=2))


def _prepare(args):
    if args.duration < 60 or args.output.exists():
        raise ClipError("Usa al menos 60 segundos y un JSON de destino nuevo.")
    blocks = [("introduction", "Plantea el problema con un ejemplo concreto."),
              ("explanation", "Define los conceptos y explica el enfoque en orden."),
              ("demonstration", "Graba la ejecución y la evidencia de cada paso."),
              ("result", "Muestra el antes y después junto con la evidencia disponible."),
              ("conclusion", "Resume lo aprendido y enuncia el siguiente paso.")]
    weights = [.12, .22, .38, .17, .11]
    chapters = [{"group": index, "role": role, "guidance": guidance,
                 "target_seconds": round(weight * args.duration), "alternative": f"raw_{index:03d}_take_01.mkv"}
                for index, ((role, guidance), weight) in enumerate(zip(blocks, weights), 1)]
    payload = {"schema_version": 1, "topic": args.topic, "objective": args.objective, "audience": args.audience,
               "language": args.language, "style": args.style, "duration_target_seconds": args.duration,
               "clip_count": args.clips, "clip_ranges": args.clip_range or [[25, 55], [40, 70]], "demos": args.demo,
               "expected_chapters": chapters, "sources": [{"path": f"raw_{i:03d}.mkv", "group": i}
                                                           for i in range(1, len(chapters)+1)],
               "checklist": ["Graba una idea por toma y nómbrala en orden.", "Comprueba voz y legibilidad.",
                             "Usa datos ficticios y verifica en cámara el resultado antes de cerrar."],
               "clip_guidance": "Deja una apertura, una prueba visible y un cierre comprensible en cada demostración."}
    from .workflow import _validate_config
    _validate_config(payload)
    atomic_json(args.output, payload)
    return {"manifest": str(args.output), "expected_takes": len(chapters)}


def _review(root, directory, info, args):
    if args.action != "show":
        if args.action == "approve" and (not info["master"] or info["state"] == "NEEDS_RECORDING"):
            raise ClipError("La aprobación requiere un maestro técnicamente válido sin grabaciones esenciales pendientes.")
        evaluation = read_json(args.evaluation) if args.evaluation else {}
        allowed = {"information", "narrative", "voice", "visual", "cuts", "pace", "education", "overall"}
        if not isinstance(evaluation, dict) or any(key not in allowed or type(value) is not int or not 1 <= value <= 5
                                                  for key, value in evaluation.items()):
            raise ClipError("La evaluación solo acepta criterios editoriales con puntuaciones de 1 a 5.")
        with destination_lock(root / ".compose.lock"):
            rows = review_history(root)
            rows.append({"version": directory.name, "status": "APPROVED" if args.action == "approve" else "REJECTED", "evaluation": evaluation,
                         "reviewed_at": now()})
            atomic_json(root / "review-history.json", rows)
    return {"version": directory.name, "review": review_status(root, directory.name),
            "report": str(directory / "review.html"), "master": info["master"], "state": info["state"]}


def _feedback(root, draft):
    read_project(root)
    rows = review_history(root)
    latest = {item["version"]: item for item in rows}
    counts, profiles = {}, {}
    for item in latest.values():
        for key, value in item["evaluation"].items():
            counts.setdefault(key, []).append(value)
        if item["status"] == "APPROVED" and "overall" in item["evaluation"]:
            directory, _ = checked_version(root, item["version"], verify_media=False)
            plan = read_json(directory / "assembly.json")
            profiles.setdefault((plan["edit_profile"], plan["effects_profile"]), []).append(item["evaluation"]["overall"])
    comparisons = [{"profile": profile, "effects": effects, "n": len(scores), "mean": sum(scores)/len(scores)}
                   for (profile, effects), scores in profiles.items()]
    supported = sorted((item for item in comparisons if item["n"] >= 3 and item["mean"] >= 4),
                       key=lambda item: (item["mean"], item["n"]), reverse=True)
    suggestion = ({key: supported[0][key] for key in ("profile", "effects")} if supported else None)
    result = {"reviews": list(latest.values()), "indicators": {key: {"n": len(values), "mean": sum(values)/len(values)}
              for key, values in counts.items()}, "comparisons": comparisons, "suggested_settings": suggestion,
              "state": "DRAFT", "automatic_changes": False}
    if draft:
        if draft.exists() or draft.expanduser().resolve().is_relative_to(root / "versions"):
            raise ClipError("El borrador requiere una ruta nueva fuera de versiones inmutables.")
        atomic_json(draft.expanduser(), result)
    return result


def _clips(root, directory, info, argv):
    from ..cli import build_parser, main

    status = review_status(root, directory.name)
    if info["state"] == "NEEDS_RECORDING" or status == "REJECTED" or (status != "APPROVED" and not info["auto_authorized"]):
        raise ClipError("Aprueba el maestro para generar clips o vuelve a producirlo con autorización --auto.")
    argv = argv[1:] if argv[:1] == ["--"] else argv
    rendering = root / "clips" / directory.name
    plan = read_json(directory / "assembly.json")
    settings = plan.get("clip_settings", {"count": 5, "ranges": [[25, 55]]})
    minimum, maximum = settings["ranges"][0]
    options = [str(directory / "master.mp4"), "-o", str(rendering / "clips.json"), "--render-dir", str(rendering / "media"),
               "--clips", str(settings["count"]), "--min-duration", str(minimum), "--max-duration", str(maximum),
               "--style", plan["context"].get("style") or "educar", *argv]
    requested = build_parser().parse_args(options)
    if (requested.source_edit != "off" or requested.clip_source or requested.source_edit_session or
            requested.source_edit_version or requested.transcript):
        raise ClipError("El clipping del compositor usa la transcripción y la línea temporal del maestro seleccionado.")
    render_dir = Path(requested.render_dir).expanduser().resolve()
    outputs = [requested.output, Path(requested.output).with_suffix(".run.json"), render_dir, requested.transcript_out]
    originals = {Path(row["path"]).resolve() for row in plan["sources"]}
    outputs = [Path(path).expanduser().resolve() for path in outputs if path]
    if (any(original.is_relative_to(render_dir) for original in originals) or
            any(path in originals or path.is_relative_to(root / "versions") or path == root or
                (path.is_relative_to(root) and not path.is_relative_to(root / "clips")) for path in outputs)):
        raise ClipError("Las salidas de clips deben estar fuera de los originales y artefactos internos.")
    metadata = {"project_id": info["project_id"], "version": directory.name, "timeline": plan["spans"],
                "hints": read_json(directory / "clip_opportunities.json"), "master_sha256": info["hashes"]["master.mp4"]}
    return main([*options, "--transcript", str(directory / "transcript.json"), "--offline"], composition=metadata)


def _recheck(root, directory, args):
    from ..asr_validation import scan_silence, validate_asr
    from ..media import run
    from ..transcribe import NoSpeechError, transcribe_audio

    plan = read_json(directory / "assembly.json")
    duration = plan["spans"][-1]["master_end"]
    if not 0 < args.at < duration or not .5 <= args.radius <= 15:
        raise ClipError("Indica una unión del maestro y un radio entre 0,5 y 15 segundos.")
    target = args.output.expanduser().resolve()
    model = args.whisper_model.expanduser().resolve()
    faster = model.is_dir()
    if not model.is_file() and not (faster and (model / "tokenizer.json").is_file()):
        raise ClipError("Indica un modelo Whisper descargado y, para faster-whisper, su tokenizer local.")
    if target.exists() or target.is_relative_to(root / "versions") or target.suffix != ".json":
        raise ClipError("Usa un destino JSON nuevo y fuera de las versiones.")
    start, end = max(0, args.at - args.radius), min(duration, args.at + args.radius)
    with TemporaryDirectory(prefix="compose-recheck-") as temporary:
        scratch = Path(temporary)
        audio = scratch / "window.wav"
        run(["ffmpeg", "-nostdin", "-v", "error", "-ss", str(start), "-i", str(directory / "master.mp4"),
             "-t", str(end-start), "-vn", "-ar", "16000", "-ac", "1", str(audio)], capture=True,
            description="audio de la unión")
        try:
            result = transcribe_audio(audio, scratch, model_name=str(model), language=args.language, device=None,
                                      backend="faster" if faster else "openai")
            checked, findings = validate_asr(result, scan_silence(audio, 0, end-start, floor=-55, minimum=.35))
            transcript = checked.to_dict()
        except NoSpeechError:
            transcript, findings = None, []
    payload = {"version": directory.name, "anchor_master_seconds": start, "window_seconds": end-start,
               "transcript_relative_to_window": transcript, "asr_findings": findings,
               "sources": master_to_sources(plan["spans"], start, end)}
    atomic_json(target, payload)
    return {"output": str(target), "version": directory.name, "master_start": start, "master_end": end}


def compose_main(argv: list[str]) -> int:
    commands = {"build", "review", "compare", "diagnostics", "replay", "clips", "prepare", "feedback", "map", "recheck"}
    if argv and argv[0] not in commands | {"--help", "-h"}:
        argv = ["build", *argv]
    args = parser().parse_args(argv)
    try:
        if args.command == "prepare":
            result = _prepare(args)
        elif args.command == "replay":
            result = diagnostic.replay(args.bundle)
        else:
            root = args.project.expanduser().resolve()
            if args.command == "build":
                if len(dict(args.take)) != len(args.take):
                    raise ClipError("Hay más de una selección para el mismo grupo.")
                result = build(root, args)
            elif args.command == "compare":
                result = compare(root)
            elif args.command == "feedback":
                result = _feedback(root, args.draft)
            elif args.command == "diagnostics":
                result = diagnostic.export(root, args.output, args.version)
            else:
                directory, info = checked_version(root, args.version, require_master=args.command in {"clips", "recheck"})
                if args.command == "clips":
                    return _clips(root, directory, info, args.clip_args)
                if args.command == "recheck":
                    result = _recheck(root, directory, args)
                elif args.command == "map":
                    plan = read_json(directory / "assembly.json")
                    if not 0 <= args.start < args.end <= plan["spans"][-1]["master_end"]:
                        raise ClipError("Intervalo maestro fuera de límites.")
                    result = master_to_sources(plan["spans"], args.start, args.end)
                else:
                    result = _review(root, directory, info, args)
        _output(result)
        return 0
    except KeyboardInterrupt:
        print("Producción cancelada. Puedes reanudar el análisis con --resume.", file=sys.stderr)
        return 130
    except (OSError, ClipError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
