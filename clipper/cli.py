from __future__ import annotations

import argparse
from importlib.metadata import PackageNotFoundError, version
from hashlib import sha256
import json
import math
import shutil
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from dataclasses import asdict, replace
import sys
import tempfile
from pathlib import Path
from time import monotonic, perf_counter
from typing import Any
from urllib.parse import urlsplit

from .asr_validation import VALIDATION_VERSION, intersect_silences, track_evidence, validate_asr
from .audio_enrich import AudioEnrichment, enrich_transcript_with_audio
from .checkpoints import (
    DEPENDENCIES, Checkpoints, atomic_json, atomic_write, default_cache_dir, destination_lock, file_hash, fingerprint,
)
from . import growth
from .editorial import EDITORIAL_SYSTEM, apply_editorial
from .framing import find_speaker_crop
from .inference import PROFILE_FIELDS, InferenceError, InferenceMetrics, RequestBudget
from .media import (
    detect_noise_floor,
    download_video,
    extract_audio,
    is_url,
    preparar_audio_limpio,
    probe_duration,
    probe_video_dimensions,
    probe_video_fps,
    render_clip,
    export_cover,
    resolve_audio_mode,
    resolve_encoder,
    resolve_enhance_mode,
    safe_stem,
    write_ass,
    write_srt,
    used_software_fallback,
)
from .media_checkpoints import (
    EXPORT_EXTENSIONS, MEDIA_EXTENSIONS, binary_identity, publish_clip, render_manifest, restore_enrichment,
    sfx_identity, valid_files, validated_transcript,
)
from .ollama import OllamaClient, polish_clip_subtitles
from .resources import snapshot_resources
from .selection import SELECTOR_SYSTEM, RecoveryPolicy, reconcile_visual, select_clips, validate_overlap, validate_seconds
from .social.feedback import load_active
from .social.models import SocialError
from .schema import (
    ClipError,
    ClipSettings,
    Transcript,
    build_output,
    clip_metadata,
    detect_gaming_style,
    normalize_source_url,
    snap_clip_to_sentence_boundaries,
    viral_highlight_times,
    write_clip_text,
    clip_post_text,
    write_json,
)
from .source_edit.analysis import probe_streams
from .source_edit.commands import (
    add_source_edit_options, check_source_edit_destinations, clip_provenance, review_source_edit,
    validate_source_edit_options,
)
from .source_edit.diagnostics import begin_run, diagnostics_main, finish_run
from .source_edit.editorial import preferences
from .source_edit.plan import Interval
from .source_edit.session import Session, read_json
from .telemetry import RunTelemetry, inference_scope
from .transcribe import DEFAULT_WHISPER_PROMPT, NoSpeechError, transcribe_audio
from .vision import detect_layout_cv, find_vision_model, refine_candidates


class StageTimer:
    def __init__(self, telemetry: RunTelemetry | None = None) -> None:
        self.times: dict[str, float] = {}
        self.telemetry = telemetry
        self.active: dict[str, float] = {}

    def start(self, label: str | None = None) -> float:
        started = perf_counter()
        if label is not None:
            self.active[label] = started
        return started

    def finish_pending(self, status: str) -> None:
        if self.telemetry is not None:
            for label, started in self.active.items():
                self.telemetry.stage(label, perf_counter() - started, status)
        self.active.clear()

    def mark(self, label: str, started: float) -> float:
        return self.record(label, perf_counter() - started)

    def record(self, label: str, elapsed: float) -> float:
        self.active.pop(label, None)
        if self.telemetry is not None:
            self.telemetry.stage(label, elapsed)
        elapsed = round(elapsed, 3)
        self.times[label] = elapsed
        print(f"Tiempo {label}: {elapsed:.2f}s")
        return elapsed


def resolve_duration_bounds(min_duration: float | None, max_duration: float | None, style: str) -> tuple[float, float]:
    default_min, default_max = (20.0, 42.0) if style == "gaming" else (15.0, 60.0)
    return (
        default_min if min_duration is None else min_duration,
        default_max if max_duration is None else max_duration,
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="clips",
        description="Genera clips listos para redes sociales usando Whisper + Ollama.",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    parser.add_argument("input", help="Archivo de video/audio local o URL compatible con yt-dlp")
    parser.add_argument(
        "--source-url",
        default=None,
        help="URL original del video para enlazar cada clip con minuto exacto (YouTube/Youtu.be)",
    )
    add_source_edit_options(parser)
    social = parser.add_argument_group("Edición para TikTok")
    social.add_argument("--tiktok", action="store_true", help="Prioriza aperturas y cierres, exporta sugerencias")
    social.add_argument("--code-layout", action="store_true",
                        help="Perfil para código sin microzoom ni sonidos, con encuadre fit por defecto")
    social.add_argument("--series", help="Nombre de serie para el texto de publicación. Activa --tiktok")
    social.add_argument("--episode", type=int, default=1, help="Número del primer episodio")
    social.add_argument("--hook-variant", choices=("original", "pregunta", "extracto"), default="original",
                        help="Apertura visual. Una variante alternativa activa --tiktok")
    social.add_argument("--no-hook", action="store_true", help="Oculta el título en los subtítulos ASS")
    social.add_argument("--no-microzoom", action="store_true", help="Desactiva el microzoom de énfasis")
    social.add_argument("--no-sfx", action="store_true", help="Desactiva los efectos de sonido")
    social.add_argument("--cover", action="store_true", help="Extrae una portada JPG del primer segundo")
    social.add_argument("--accent", help="Color de énfasis hexadecimal RGB, por ejemplo 50C8FF")
    parser.add_argument("-o", "--output", default="clips.json", help="Archivo JSON de salida")
    parser.add_argument("--clips", type=int, default=5, help="Número máximo de clips")
    parser.add_argument("--feedback-profile", type=Path, help="Perfil editorial activo aprobado en clips-social")
    parser.add_argument("--min-duration", type=float, default=None, help="Duración mínima de cada clip en segundos (gaming: 20)")
    parser.add_argument("--max-duration", type=float, default=None, help="Duración máxima de cada clip en segundos (gaming: 42)")
    parser.add_argument("--whisper-model", default="medium", help="Modelo de Whisper (tiny, base, small, medium, large-v3)")
    parser.add_argument("--audio-track", type=int, help="Índice de pista de voz, empezando en 0")
    parser.add_argument("--whisper-language", default="es", help="Idioma para Whisper o 'auto' para detección automática")
    parser.add_argument(
        "--whisper-prompt",
        default=DEFAULT_WHISPER_PROMPT,
        help="Contexto inicial de Whisper para términos técnicos y español de Chile",
    )
    parser.add_argument("--whisper-device", default=None, help="Dispositivo de Whisper: cpu, cuda, mps")
    parser.add_argument(
        "--whisper-backend",
        choices=("auto", "openai", "faster", "cli"),
        default="auto",
        help="Implementación de Whisper a utilizar",
    )
    parser.add_argument("--ollama-model", default=None, help="Modelo de Ollama (por defecto OLLAMA_MODEL o qwen2.5:7b)")
    parser.add_argument("--ollama-host", default=None, help="URL de Ollama (por defecto OLLAMA_HOST)")
    inference = parser.add_argument_group("Presupuesto de Ollama")
    inference.add_argument("--ollama-keep-alive", help="Retención por petición Ollama (ej. 0, 30s, 5m)")
    parser.add_argument("--resource-report", action="store_true", help="Muestrea RAM, GPU local y modelos en cada transición")
    inference.add_argument("--ollama-timeout", type=float, help="Límite total en segundos por petición Ollama")
    inference.add_argument("--ollama-num-ctx", type=int, help="Ventana de contexto en tokens")
    inference.add_argument("--ollama-num-predict", type=int, help="Límite de generación en tokens (1–4096)")
    inference.add_argument("--ollama-temperature", type=float, help="Temperatura de generación")
    inference.add_argument("--ollama-repeat-penalty", type=float, help="Penalización por repetición")
    inference.add_argument(
        "--ollama-thinking", choices=("auto", "require-off", "model-default"),
        help="Desactivar thinking cuando se admite, exigirlo desactivado o conservar el default del modelo",
    )
    recovery = parser.add_argument_group("Presupuestos acumulados por etapa")
    recovery.add_argument("--selection-budget", type=float, default=360, help="Segundos para selección y ranking")
    recovery.add_argument("--selection-requests-per-block", type=int, default=3, help="Cupo HTTP por bloque y sus hijos")
    recovery.add_argument("--vision-budget", type=float, default=120, help="Segundos para verificación visual")
    recovery.add_argument("--subtitles-budget", type=float, default=90, help="Segundos para corrección de subtítulos")
    recovery.add_argument("--editorial-budget", type=float, default=75, help="Segundos para redactar el copy")
    parser.add_argument("--editorial-model", help="Modelo Ollama para redactar el copy")
    parser.add_argument("--no-editorial", action="store_true", help="Usa copy determinista local")
    parser.add_argument("--ollama-seed", type=int, help="Semilla de muestreo para Ollama")
    cache = parser.add_argument_group("Checkpoints locales")
    cache_mode = cache.add_mutually_exclusive_group()
    cache_mode.add_argument("--resume", action="store_true", help="Retoma etapas y clips compatibles")
    cache_mode.add_argument("--no-cache", action="store_true", help="Desactiva la caché local")
    cache.add_argument("--cache-dir", type=Path, help="Directorio privado de checkpoints")
    cache.add_argument("--force-stage", choices=tuple(DEPENDENCIES), action="append", default=[],
                       help="Recalcula una etapa y sus dependientes")
    parser.add_argument("--chunk-overlap-seconds", type=float, help="Solapamiento entre bloques (0–30 s)")
    parser.add_argument("--chunk-chars", type=int, default=12000, help="Tamaño de cada bloque para transcripciones largas")
    parser.add_argument(
        "--style",
        choices=("auto", "humor", "noticias", "vender", "educar", "debate", "gaming"),
        default="auto",
        help="Perfil editorial usado para seleccionar y redactar los clips",
    )
    parser.add_argument("--min-clip-words", type=int, default=None, help="Mínimo de palabras útiles (22; gaming con pico: 8)")
    vision_group = parser.add_mutually_exclusive_group()
    vision_group.add_argument("--vision", action="store_true", help="Forzar verificación visual con Ollama multimodal")
    vision_group.add_argument("--no-vision", action="store_true", help="Desactivar verificación visual")
    parser.add_argument(
        "--vision-model",
        default=None,
        help="Modelo multimodal de Ollama (por defecto detecta qwen3-vl u otro modelo visión)",
    )
    parser.add_argument("--transcript", default=None, help="Reutilizar transcripción JSON en vez de transcribir")
    parser.add_argument("--transcript-out", default=None, help="Guardar la transcripción en este archivo JSON")
    parser.add_argument("--render-workers", type=int, choices=(1, 2), default=2,
                        help="Renders simultáneos. Real-ESRGAN usa un solo worker")
    parser.add_argument("--render-dir", default=None, help="Carpeta donde renderizar los clips en MP4 + SRT + TXT + JSON")
    parser.add_argument(
        "--framing",
        choices=("auto", "face", "fit", "fill", "center"),
        default="auto",
        help="Encuadre vertical: face=foco en el rostro, fit=cuadro completo, fill=llenar con recorte, center=recorte central",
    )
    parser.add_argument("--no-subtitles", action="store_true", help="No quemar los subtítulos en el video")
    parser.add_argument(
        "--no-polish-subtitles",
        action="store_true",
        help="No corregir los subtítulos de cada clip con Ollama antes de renderizar",
    )
    parser.add_argument(
        "--no-clean-audio",
        action="store_true",
        help="No limpiar/normalizar el audio antes de transcribir (la limpieza está activa por defecto)",
    )
    parser.add_argument(
        "--clean-render-audio",
        action="store_true",
        help=argparse.SUPPRESS,
    )
    parser.add_argument(
        "--no-vocal-boost",
        action="store_true",
        help="No aplicar la cadena de alto impacto vocal al exportar los clips",
    )
    parser.add_argument(
        "--isolate-vocals",
        action="store_true",
        help="Forzar aislamiento vocal con demucs durante la preparación del audio",
    )
    parser.add_argument(
        "--no-isolate-vocals",
        action="store_true",
        help="No aislar la voz con demucs aunque esté disponible",
    )
    parser.add_argument(
        "--audio-mode",
        choices=("auto", "studio", "noisy"),
        default="auto",
        help="Perfil de audio: auto mide el piso de ruido, studio conserva naturalidad, noisy realza voz",
    )
    parser.add_argument(
        "--enhance-video",
        choices=("auto", "off", "fast", "ai"),
        default="auto",
        help="Restauración visual: auto activa fast si la fuente mide menos de 720p",
    )
    parser.add_argument("--no-vertical", action="store_true", help="No recortar los clips a formato vertical 9:16")
    parser.add_argument(
        "--viral-fx",
        choices=("on", "off"),
        default="on",
        help="Activar/desactivar hook, subtítulos dinámicos, micro-zoom, barra y SFX",
    )
    parser.add_argument(
        "--diagram-zoom",
        choices=("auto", "on", "off"),
        default="auto",
        help="Pan & Scan guiado sobre diagramas o diapositivas",
    )
    parser.add_argument(
        "--split-webcam",
        choices=("auto", "on", "off"),
        default="auto",
        help="Split-screen con la webcam del presentador en la esquina",
    )
    parser.add_argument("--verbose", action="store_true", help="Imprimir el comando FFmpeg de cada clip")
    parser.add_argument("--name", default=None, help="Nombre base para los archivos renderizados")
    parser.add_argument("--keep-workdir", action="store_true", help="Conservar el audio temporal para depuración")
    return parser


def _render_one_clip(
    args: argparse.Namespace,
    index: int,
    clip: Any,
    video: Path,
    transcript: Transcript,
    render_dir: Path,
    workdir: Path,
    enhance_mode: str,
    audio_mode: str,
    encoder: str,
    audio_source: Path | None,
    audio_seek: float | None,
    source_fps: float | None,
    source_url: str | None,
    style: str,
    native_vertical: bool,
) -> tuple[tuple[int, int, int, int] | None, str, list[str], dict[str, float]]:
    local_warnings: list[str] = []
    timings: dict[str, float] = {}
    vertical = not args.no_vertical
    presentation_allowed = vertical and not native_vertical
    auto_layout = args.framing not in {"fill", "face"}
    diagram_enabled = presentation_allowed and (
        args.diagram_zoom == "on" or (args.diagram_zoom == "auto" and auto_layout)
    )
    webcam_enabled = presentation_allowed and (
        args.split_webcam == "on" or (args.split_webcam == "auto" and auto_layout)
    )
    srt_path = render_dir / f"clip_{index:02d}.srt"
    ass_path = render_dir / f"clip_{index:02d}.ass"
    viral_fx = args.viral_fx == "on"
    diagram_roi = clip.diagram_roi if diagram_enabled else None
    webcam_corner = "none"
    is_full_camera = False
    started = perf_counter()
    if diagram_enabled or webcam_enabled:
        layout = detect_layout_cv(video, clip.start, clip.end, workdir / "diagramas", index)
        is_full_camera = layout.is_full_camera
        if is_full_camera:
            diagram_roi = None
        else:
            if diagram_enabled and diagram_roi is None:
                diagram_roi = layout.roi
            if webcam_enabled:
                webcam_corner = layout.webcam_corner
    timings["layout_cv"] = round(perf_counter() - started, 3)
    if diagram_enabled and args.diagram_zoom == "on" and diagram_roi is None and not is_full_camera:
        diagram_roi = (0.04, 0.14, 0.92, 0.68)
    if diagram_roi and args.diagram_zoom == "auto":
        local_warnings.append(f"Diagrama detectado en clip_{index:02d}; se aplicó Pan & Scan.")
    split_webcam = webcam_corner != "none"
    presentation_layout = bool(diagram_roi or split_webcam)

    crop = None
    framing_mode = args.framing
    started = perf_counter()
    if native_vertical and not args.no_vertical:
        crop = None
        framing_mode = "center"
    elif presentation_layout:
        framing_mode = "fit"
    elif vertical and (args.framing in {"auto", "face"} or (is_full_camera and args.framing == "fit")):
        detection = find_speaker_crop(video, clip.start, clip.end)
        if detection and (args.framing == "face" or detection[1] >= 0.25):
            crop = detection[0]
            if is_full_camera:
                framing_mode = "face"
        else:
            framing_mode = "center" if is_full_camera else "fit"
            if detection is None:
                local_warnings.append(f"No se pudo encuadrar el rostro en clip_{index:02d}; se usó {framing_mode}.")
    timings["face"] = round(perf_counter() - started, 3)

    emphasis, pauses = viral_highlight_times(transcript, clip.start, clip.end)
    started = perf_counter()
    write_srt(transcript, clip.start, clip.end, srt_path)
    write_ass(
        transcript,
        clip.start,
        clip.end,
        ass_path,
        hook=None if args.no_hook else clip.hook_visual_pantalla,
        title="" if args.no_hook else clip.titulo_corto or clip.title,
        accent=args.accent,
        viral_fx=viral_fx,
        presentation_layout=presentation_layout,
    )
    timings["subtitulos"] = round(perf_counter() - started, 3)
    started = perf_counter()
    render_clip(
        video,
        clip.start,
        clip.end,
        render_dir / f"clip_{index:02d}.mp4",
        vertical=not args.no_vertical,
        crop=crop,
        subtitles=ass_path,
        burn_subtitles=not args.no_subtitles,
        framing=framing_mode,
        vocal_boost=not args.no_vocal_boost,
        audio_source=audio_source,
        audio_seek=audio_seek if audio_source is not None else None,
        isolate_vocals=None if args.no_isolate_vocals else (args.isolate_vocals or None),
        enhance=enhance_mode,
        viral_fx=viral_fx, microzoom=not args.no_microzoom, sounds=not args.no_sfx,
        emphasis=emphasis,
        pauses=pauses,
        style=style,
        verbose=args.verbose,
        fps=source_fps,
        diagram_roi=diagram_roi,
        split_webcam=split_webcam,
        webcam_corner=webcam_corner,
        audio_mode=audio_mode,
        encoder=encoder,
        native_vertical=native_vertical and not args.no_vertical,
        workdir=workdir,
        warnings=local_warnings,
    )
    timings["ffmpeg_render"] = round(perf_counter() - started, 3)
    started = perf_counter()
    write_clip_text(render_dir / f"clip_{index:02d}.txt", clip, source_url)
    write_json(render_dir / f"clip_{index:02d}.json", clip_metadata(clip, index, source_url))
    timings["metadata"] = round(perf_counter() - started, 3)
    return crop, framing_mode, local_warnings, timings


def main(argv: list[str] | None = None, *, composition: dict | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv[:1] == ["compose"]:
        from .compose.cli import compose_main

        return compose_main(argv[1:])
    if argv[:1] == ["diagnostics"]:
        return diagnostics_main(argv[1:])
    parser = build_parser()
    args = parser.parse_args(argv)
    args.composition = composition
    if args.code_layout:
        args.no_microzoom = args.no_sfx = True
        args.accent = args.accent or "50C8FF"
        if args.framing == "auto":
            args.framing = "fit"
        if args.diagram_zoom == "auto":
            args.diagram_zoom = "off"
    if args.series is not None:
        args.series = " ".join(args.series.split())
        if not args.series:
            parser.error("--series requiere un nombre")
    if args.episode < 1 or (args.episode != 1 and not args.series):
        parser.error("--episode debe ser positivo y requiere --series")
    args.tiktok = args.tiktok or bool(args.series) or args.hook_variant != "original"
    if args.accent is not None:
        import re
        if not re.fullmatch("[a-fA-F0-9]{6}", args.accent):
            parser.error("--accent requiere seis dígitos hexadecimales RGB")
    if args.min_clip_words is not None and args.min_clip_words < 1:
        parser.error("--min-clip-words debe ser positivo")
    validate_source_edit_options(parser, args)
    if args.source_edit == "on" and not args.render_dir:
        destination = Path(args.output).expanduser().resolve()
        args.render_dir = str(destination.with_name(f"{destination.stem}.media"))
    if args.cover and not args.render_dir:
        parser.error("--cover requiere --render-dir")
    if args.no_cache and (args.force_stage or args.cache_dir):
        parser.error("--no-cache es incompatible con --force-stage y --cache-dir")
    workdir = Path(tempfile.mkdtemp(prefix="ai-local-clipping-"))
    cache = Checkpoints(
        None if args.no_cache else (args.cache_dir or default_cache_dir()).expanduser().resolve(),
        resume=args.resume, force=args.force_stage,
    )
    telemetry = RunTelemetry(cache.run_id)
    cache.telemetry = telemetry
    timer = StageTimer(telemetry)
    started = timer.start()
    warnings: list[str] = []
    status, exit_code, error_kind = "failed", 1, None
    report_path: Path | None = None
    with ExitStack() as locks_held:
        try:
            output = Path(args.output).expanduser().resolve()
            report = output.with_suffix(".source-edit.run.json" if args.source_edit in {"plan", "only", "review"}
                                        else ".run.json")
            original = None if is_url(args.input) else Path(args.input).expanduser().resolve()
            readonly = {Path(item).expanduser().resolve() for item in (args.transcript, original) if item}
            if output in readonly or (args.transcript_out and args.transcript_out.expanduser().resolve() == original):
                raise ClipError("Una salida apunta a un archivo de entrada.")
            protected = [args.transcript, args.transcript_out, original]
            if any(item and Path(item).expanduser().resolve() == report for item in protected):
                raise ClipError("El informe de ejecución se superpone con otro archivo de entrada o salida.")
            locks = {path.with_name(f".{path.name}.lock") for path in (output, report)}
            if args.transcript_out:
                target = Path(args.transcript_out).expanduser().resolve()
                if target == output:
                    raise ClipError("--transcript-out debe tener una ruta distinta de --output")
                locks.add(target.with_name(f".{target.name}.lock"))
            if args.source_edit_plan_out:
                plan_out = args.source_edit_plan_out.expanduser().resolve()
                if plan_out in {output, report} or plan_out in readonly:
                    raise ClipError("El plan requiere una ruta distinta de las entradas y otras salidas.")
                locks.add(plan_out.with_name(f".{plan_out.name}.lock"))
            if args.source_edit_refresh:
                manifest = args.source_edit_refresh.expanduser().resolve()
                locks.add(manifest.with_name(f".{manifest.name}.lock"))
            if args.render_dir and args.source_edit != "review":
                locks.add(Path(args.render_dir).expanduser().resolve() / ".ai-local-clipping.lock")
            for lock in sorted(locks):
                locks_held.enter_context(destination_lock(lock))
            report_path = report
            exit_code = _run(args, workdir, timer, cache, warnings)
            status = "degraded" if any(
                "RESULTADO_DEGRADADO" in warning or "FALLBACK_CALIDAD" in warning for warning in warnings
            ) else "complete"
            return exit_code
        except (ClipError, OSError) as exc:
            error_kind = exc.kind.value if isinstance(exc, InferenceError) else "unexpected"
            warnings.append(str(exc))
            print(f"Error: {exc}", file=sys.stderr)
            return exit_code
        except KeyboardInterrupt:
            status, exit_code = "cancelled", 130
            print("Cancelado.", file=sys.stderr)
            return exit_code
        except Exception:
            error_kind = "unexpected"
            raise
        finally:
            timer.finish_pending(status)
            cache.finish(status, warnings)
            if args.keep_workdir:
                print(f"Directorio temporal: {workdir}")
            else:
                shutil.rmtree(workdir, ignore_errors=True)
            timer.mark("total", started)
            if report_path is not None:
                try:
                    atomic_json(report_path, telemetry.report(status, exit_code=exit_code, error_kind=error_kind))
                    print(f"Informe de ejecución guardado ({status}).",
                          file=sys.stderr if status != "complete" else sys.stdout)
                except OSError:
                    print("No se pudo guardar el informe de ejecución.", file=sys.stderr)
            if getattr(args, "diagnostic_root", None):
                try:
                    finish_run(args.diagnostic_root, telemetry.report(status, exit_code=exit_code, error_kind=error_kind),
                               warnings, cache.events)
                except (OSError, ValueError) as exc:
                    print(f"No se pudo finalizar el diagnóstico local: {exc}", file=sys.stderr)


def _print_inference_metrics(metrics: InferenceMetrics) -> None:
    def value(data: float | int | None, spec: str = "", unit: str = "") -> str:
        return f"{format(data, spec)}{unit}" if data is not None else "n/d"

    print(
        f"Ollama {metrics.role} [{metrics.model}] {metrics.status} en {metrics.elapsed_seconds:.2f}s "
        f"(carga={value(metrics.load_seconds, '.2f', 's')}, "
        f"entrada={value(metrics.prompt_tokens)} tokens/{value(metrics.prompt_seconds, '.2f', 's')}, "
        f"salida={value(metrics.output_tokens)} tokens/{value(metrics.generation_seconds, '.2f', 's')}, "
        f"{value(metrics.tokens_per_second, '.1f')} tokens/s, "
        f"límite={metrics.profile.num_predict}, contexto={metrics.profile.num_ctx}, "
        f"fin={metrics.done_reason or 'n/d'})",
        file=sys.stdout if metrics.status == "ok" else sys.stderr,
    )


def _package_versions(*names: str) -> dict[str, str | None]:
    versions = {}
    for name in names:
        try:
            versions[name] = version(name)
        except PackageNotFoundError:
            versions[name] = None
    return versions


def _run(
    args: argparse.Namespace, workdir: Path, timer: StageTimer, cache: Checkpoints, warnings: list[str],
) -> int:
    if args.chunk_chars < 1000:
        raise ClipError("--chunk-chars debe ser al menos 1000")
    if args.isolate_vocals and args.no_isolate_vocals:
        raise ClipError("--isolate-vocals y --no-isolate-vocals son incompatibles")

    try:
        policy = RecoveryPolicy(args.selection_budget, args.selection_requests_per_block)
        validate_seconds(args.vision_budget)
        validate_seconds(args.subtitles_budget)
        validate_seconds(args.editorial_budget)
        if args.chunk_overlap_seconds is not None:
            validate_overlap(args.chunk_overlap_seconds)
    except ValueError as exc:
        raise ClipError(str(exc)) from exc

    if args.source_edit == "review":
        return review_source_edit(args)

    editing = args.source_edit in {"plan", "only", "on"}
    session_required = editing or args.source_edit_session is not None or args.clip_source == "edited"
    session = None
    edited = None
    original_intervals: list[list[Interval]] = []
    publication_starts: list[float] | None = None

    feedback = None
    if args.feedback_profile:
        try:
            feedback = load_active(json.loads(args.feedback_profile.expanduser().read_text(encoding="utf-8")))
        except SocialError as exc:
            raise ClipError(str(exc)) from exc
        except (OSError, ValueError, KeyError, TypeError) as exc:
            raise ClipError("No se pudo leer el perfil de feedback") from exc
        timer.telemetry.resources["feedback_profile"] = feedback[1]

    client = OllamaClient(
        args.ollama_host, args.ollama_model,
        overrides={field: getattr(args, f"ollama_{field}") for field in PROFILE_FIELDS},
        on_metrics=_print_inference_metrics,
        telemetry=timer.telemetry, extra_roles=("source_editor",) if editing else (),
    )
    if (args.offline or editing) and urlsplit(client.host).hostname not in {"127.0.0.1", "::1", "localhost"}:
        raise ClipError("La edición y el modo offline requieren un servidor Ollama en loopback.")
    if args.source_edit_model and editing:
        client.text_models["source_editor"] = args.source_edit_model
    if args.editorial_model:
        client.text_models["editorial"] = args.editorial_model
    resource_config = timer.telemetry.resources
    resource_config["inference_scheduling"] = "serial"
    resource_config["keep_alive"] = {role: profile.keep_alive for role, profile in client.profiles.items()}
    resource_config["render_workers_requested"] = args.render_workers
    resource_config["snapshots"] = []

    def sample(phase: str) -> None:
        if args.resource_report:
            resource_config["snapshots"].append(snapshot_resources(client, phase))
    url: str | None = None
    if session_required:
        root = args.source_edit_session.expanduser().resolve() if args.source_edit_session else None
        if editing and root:
            begin_run(args, root, cache.run_id)
        started = timer.start("source_edit_source")
        if (
            root and root == Path(args.input).expanduser().resolve()
            and (root / "session.json").is_file() and args.source_edit == "off"
        ):
            session = Session.open(root)
            video = session.original() if args.clip_source != "edited" else Path(session.source["source_path"])
        else:
            session, video = Session.acquire(args.input, root, args.source_edit_dir.expanduser().resolve(),
                                             offline=args.offline)
        if args.source_edit == "off" and args.clip_source == "edited":
            edited = session.select(args.source_edit_version)
            video = edited.video
            if session.review_status(edited.version) == "REJECTED":
                warning = f"Se seleccionó explícitamente la versión rechazada {edited.version}."
                warnings.append(warning)
                print(warning, file=sys.stderr)
        if editing and not getattr(args, "diagnostic_root", None):
            begin_run(args, session.root, cache.run_id)
        if editing:
            cache.diagnostic_root = args.diagnostic_root
        source = str(video)
        url = session.source.get("acquisition_url")
        print(f"Sesión: {session.root}")
        timer.mark("source_edit_source", started)
    elif is_url(args.input):
        if args.offline:
            raise ClipError("Modo offline: usa un archivo local o una sesión con fuente adquirida.")
        url = args.input
        print(f"Descargando video: {url}")
        started = timer.start("descarga")
        video = download_video(url, workdir)
        timer.mark("descarga", started)
        source = url
    else:
        video = Path(args.input).expanduser().resolve()
        if not video.is_file():
            raise ClipError(f"No existe el archivo: {video}")
        source = str(video)
    cache.video_sha = (
        edited.manifest["hashes"][edited.video.name] if edited else session.source["source_sha256"] if session
        else file_hash(video) if cache.root is not None else None
    )
    cache.source = f"url:{video.stem}" if url else "local"
    source_url = normalize_source_url(args.source_url or (url if session is None else None))
    if args.source_url and not normalize_source_url(args.source_url):
        raise ClipError("--source-url debe ser una URL HTTP(S) válida.")
    publication_domain = args.source_url_domain if args.source_url else None
    if session and args.source_url is None:
        source_url = session.publication(edited.version if edited else "original") if not editing else None
    if edited and publication_domain is None:
        publication_domain = "edited"
    if not edited and not editing and publication_domain == "edited":
        raise ClipError("La URL de una versión depurada requiere una fuente efectiva depurada.")

    if source_url:
        print(f"Video original: {source_url}")

    started = timer.start("duracion")
    duration = probe_duration(video)
    if not math.isfinite(duration) or duration <= 0:
        raise ClipError("La fuente tiene una duración inválida.")
    streams = probe_streams(video)
    if editing and not any(item["codec_type"] == "video" for item in streams):
        raise ClipError("La edición de fuente requiere una pista de video.")
    audio_tracks = sum(item["codec_type"] == "audio" for item in streams)
    source_has_audio = bool(audio_tracks)
    evidence_started = timer.start("acoustic_evidence")
    audio_track, track_silences = track_evidence(video, audio_tracks, duration, cache)
    if args.audio_track is not None:
        if not 0 <= args.audio_track < audio_tracks:
            raise ClipError("La pista indicada en --audio-track no existe.")
        audio_track = args.audio_track
    timer.mark("acoustic_evidence", evidence_started)
    silence_evidence = track_silences[audio_track] if track_silences else []
    findings = []
    resource_config.update({"audio_track": audio_track if audio_tracks else None,
                            "audio_tracks": audio_tracks, "asr_validation": VALIDATION_VERSION})
    timer.mark("duracion", started)
    print(f"Video: {video.name} ({duration:.1f} s)")

    try:
        source_width, source_height = probe_video_dimensions(video)
    except ClipError:
        source_width, source_height = 0, 0
    native_vertical = source_height >= source_width > 0

    started = timer.start("perfil")
    enhance_mode = resolve_enhance_mode(args.enhance_video, video, height=source_height or None)
    noise_floor = detect_noise_floor(video) if source_has_audio else -60.0
    audio_mode = resolve_audio_mode(args.audio_mode, noise_floor)
    if native_vertical:
        audio_mode = "studio"
    encoder, encoder_device = resolve_encoder()
    try:
        source_fps = probe_video_fps(video)
    except ClipError:
        source_fps = None
    timer.mark("perfil", started)
    print(
        f"Perfil: audio={audio_mode} (piso {noise_floor:.1f} dB), "
        f"encoder={encoder}, enhance_video={enhance_mode}, vertical_native={native_vertical}"
    )
    if (args.audio_mode == "studio" or native_vertical) and args.isolate_vocals:
        warnings.append("Modo studio ignoró --isolate-vocals para evitar artefactos.")
    resource_config["render_encoder_selected"] = encoder
    resource_config["whisper_backend_requested"] = args.whisper_backend
    resource_config["whisper_device_requested"] = (
        args.whisper_device if args.whisper_device in ("cpu", "cuda", "mps") else None
    )
    worker_limit = 1 if enhance_mode == "ai" else args.render_workers
    resource_config["render_workers_limit"] = worker_limit
    if encoder_device is not None:
        print(f"VA-API: {encoder_device}")

    audio: Path | None = None
    skip_cleaning = args.no_clean_audio or args.offline or audio_track != 0
    audio_inputs = {
        "video": cache.video_sha, "mode": audio_mode, "clean": not skip_cleaning,
        "isolate": args.isolate_vocals, "duration": duration, "algorithm": 1, "track": audio_track,
        "ffmpeg": binary_identity("ffmpeg") if cache.root is not None else None,
        "cleaners": [binary_identity(name) for name in ("deepFilter", "deep-filter", "demucs")]
        if cache.root is not None and audio_mode != "studio" and not skip_cleaning else None,
        "packages": _package_versions("demucs", "deepfilternet")
        if cache.root is not None and audio_mode != "studio" and not skip_cleaning else None,
    }

    def prepared_audio() -> Path:
        nonlocal audio
        if audio is None:
            started = timer.start("audio_prep")
            audio = extract_audio(video, workdir, audio_track=audio_track) if skip_cleaning else preparar_audio_limpio(
                video, workdir / "audio_limpio.wav", isolate_vocals=args.isolate_vocals, audio_mode=audio_mode,
                workdir=workdir, warnings=warnings, duration=duration,
            )
            timer.mark("audio_prep", started)
        return audio

    if session:
        check_source_edit_destinations(args, session, video)
    session_analysis = session.root / "analysis" / "enrichment.json" if session else None
    previous_analysis = None
    previous_raw = None
    if not edited and session_analysis and session_analysis.is_file() and "enrichment" not in cache.forced:
        try:
            payload = read_json(session_analysis)
            if (isinstance(payload, dict) and isinstance(payload.get("payload"), dict)
                    and payload.get("digest") == fingerprint(payload["payload"])):
                previous_raw = payload
                if payload.get("asr_version") == VALIDATION_VERSION:
                    previous_analysis = payload
            else:
                warnings.append("Se ignoró un análisis local incompatible.")
        except ClipError:
            warnings.append("Se ignoró un análisis local que no pudo leerse.")
    session_analysis_inputs = None
    session_whisper_identity = fingerprint({
        "audio": audio_inputs, "model": args.whisper_model, "backend": args.whisper_backend,
        "language": args.whisper_language, "device": args.whisper_device, "prompt": args.whisper_prompt,
    })
    raw_transcript = None
    if edited:
        enrichment = _source_enrichment(read_json(edited.enrichment_path), duration)
        if edited.manifest.get("asr_version") != VALIDATION_VERSION:
            checked, findings = validate_asr(enrichment.transcript, silence_evidence)
            if findings:
                enrichment = enrich_transcript_with_audio(checked, prepared_audio())
        print("Enriquecimiento y transcripción depurada reutilizados.")
    elif not source_has_audio:
        if not editing:
            raise ClipError("El archivo no contiene una pista de audio para transcribir.")
        enrichment = AudioEnrichment(Transcript([], duration=duration), {}, {})
    elif previous_analysis and args.source_edit == "off" and not args.transcript:
        enrichment = _source_enrichment(previous_analysis["payload"], duration)
        print("Enriquecimiento y transcripción originales reutilizados.")
    else:
        if args.transcript:
            transcript_path = Path(args.transcript).expanduser().resolve()
            if not transcript_path.is_file():
                raise ClipError(f"No existe la transcripción: {transcript_path}")
            data = transcript_path.read_bytes()
            raw_inputs = {"video": cache.video_sha, "imported_transcript": sha256(data).hexdigest()}
            print(f"Reutilizando transcripción: {transcript_path}")
        else:
            raw_inputs = {
                "audio": audio_inputs, "backend": args.whisper_backend, "model": args.whisper_model,
                "language": args.whisper_language, "device": args.whisper_device, "prompt": args.whisper_prompt,
                "decoder_policy": 2,
                "implementation": _package_versions("openai-whisper", "faster-whisper", "ctranslate2", "torch")
                if cache.root is not None else None,
            }
        session_analysis_inputs = fingerprint({"raw": raw_inputs, "audio": audio_inputs})
        matching_analysis = previous_analysis and (
            previous_analysis["inputs"] == session_analysis_inputs
            or (not args.transcript and previous_analysis.get("whisper") == session_whisper_identity)
        )
        raw = cache.get("transcript", raw_inputs)
        if previous_raw and "transcript" not in cache.forced and (
            previous_raw.get("inputs") == session_analysis_inputs
            or not args.transcript and previous_raw.get("whisper") == session_whisper_identity
        ):
            analysis_transcript = session.root / "analysis" / "transcript.raw.json"
            if analysis_transcript.is_file():
                raw = read_json(analysis_transcript)
        transcript = None
        if raw is not None:
            try:
                transcript = Transcript([], raw.get("language"), duration) if editing and raw.get("segments") == [] else (
                    validated_transcript(raw, duration)
                )
                print("Checkpoint de transcripción reutilizado")
            except ClipError:
                warnings.append("Se ignoró una transcripción incompatible de la caché.")
        if transcript is None:
            if args.transcript:
                try:
                    imported = json.loads(data)
                except (UnicodeError, ValueError) as exc:
                    raise ClipError(f"JSON de transcripción inválido en {transcript_path}: {exc}") from exc
                transcript = validated_transcript(imported, duration, legacy_import=True)
            else:
                wav = prepared_audio()
                print("Transcribiendo con Whisper...")
                started = timer.start("whisper")
                language = None if args.whisper_language.lower() == "auto" else args.whisper_language
                local_model = Path(args.whisper_model).expanduser()
                backend = args.whisper_backend
                if args.offline and backend == "auto":
                    backend = "faster" if local_model.is_dir() else "openai"
                if args.offline and backend == "faster" and not (local_model / "tokenizer.json").is_file():
                    raise ClipError("El modelo faster-whisper local debe incluir tokenizer.json.")
                if args.offline and not local_model.exists():
                    raise ClipError("Para transcribir offline indica un modelo Whisper local mediante --whisper-model, "
                                    "o reutiliza una transcripción.")
                try:
                    transcript = transcribe_audio(
                        wav, workdir, model_name=str(local_model.resolve()) if args.offline else args.whisper_model,
                        language=language, device=args.whisper_device,
                        backend=backend, whisper_prompt=args.whisper_prompt,
                    )
                except NoSpeechError:
                    if not editing:
                        raise
                    transcript = Transcript([], language, duration)
                timer.mark("whisper", started)
                transcript.duration = duration
                if transcript.segments:
                    transcript = validated_transcript(asdict(transcript), duration)
            cache.put("transcript", raw_inputs, asdict(transcript))

        raw_transcript = transcript
        transcript, findings = validate_asr(transcript, silence_evidence)
        enrich_inputs = {"audio": audio_inputs, "transcript": asdict(transcript), "algorithm": VALIDATION_VERSION}
        saved = (previous_analysis["payload"] if matching_analysis else cache.get("enrichment", enrich_inputs))
        enrichment = None
        if saved is not None:
            try:
                enrichment = _source_enrichment(saved, duration) if editing else restore_enrichment(saved, duration)
                print("Checkpoint de enriquecimiento acústico reutilizado")
            except (ClipError, ValueError, KeyError, TypeError, AttributeError):
                warnings.append("Se ignoró un checkpoint de enriquecimiento incompleto.")
        if enrichment is None:
            wav = prepared_audio()
            started = timer.start("audio_enrich")
            enrichment = enrich_transcript_with_audio(transcript, wav)
            enrichment.transcript.duration = duration
            cache.put("enrichment", enrich_inputs, asdict(enrichment))
            timer.mark("audio_enrich", started)
            print("Enriquecimiento acústico aplicado")
    if findings:
        rejected = sum(item["action"] == "discard" for item in findings)
        warning = f"Validación ASR: {rejected} segmentos descartados y {len(findings)-rejected} ajustados por evidencia original."
        warnings.append(warning)
        print(warning, file=sys.stderr)
    timer.telemetry.resources["asr_evidence"] = {
        "silence_intervals": len(silence_evidence), "affected_segments": len(findings),
        "discarded_segments": sum(item["action"] == "discard" for item in findings),
    }
    if editing:
        assert session is not None and session_analysis is not None
        with destination_lock(session.root / ".session.lock"):
            payload = asdict(enrichment)
            atomic_json(session.root / "analysis" / "transcript.raw.json", asdict(raw_transcript or enrichment.transcript))
            atomic_json(session.root / "analysis" / "transcript.json", enrichment.transcript.to_dict())
            atomic_json(session.root / "analysis" / "asr_validation.json", {
                "schema_version": VALIDATION_VERSION, "selected_audio_track": audio_track if audio_tracks else None,
                "silence_floor_dbfs": -55, "track_silences": track_silences, "findings": findings,
            })
            atomic_json(session.root / "analysis" / "media.json", {
                "duration": duration, "source_sha256": session.source["source_sha256"],
                "streams": [{key: item[key] for key in ("codec_type", "codec_name", "width", "height",
                                                        "sample_rate", "channels", "avg_frame_rate",
                                                        "time_base", "index", "start_time") if key in item}
                            for item in streams],
            })
            atomic_json(session_analysis, {"inputs": session_analysis_inputs, "payload": payload,
                                           "whisper": session_whisper_identity, "asr_version": VALIDATION_VERSION,
                                           "digest": fingerprint(payload)})
            session.snapshot_analysis(cache.run_id)
        settings = {
            "profile": args.source_edit_profile, "budget": args.source_edit_budget,
            "structural": True, "budget_explicit": args.source_edit_budget_explicit,
            "visual_model": args.source_edit_visual_model,
            "capture_inference": args.source_edit_capture_inference,
            "preferences": preferences(read_json(args.source_edit_preferences.expanduser()), args.source_edit_profile)
            if args.source_edit_preferences else {},
            "silence_threshold": args.source_edit_silence_threshold, "silence_retain": args.source_edit_silence_retain,
            "trim_silent_intro": args.source_edit_trim_silent_intro,
            "fillers": args.source_edit_fillers == "on", "repetitions": args.source_edit_repetitions == "on",
            "visual": args.source_edit_visual, "validation": args.source_edit_validation,
            "verified_silences": intersect_silences(track_silences) if audio_tracks else None,
        }
        sample("before_source_edit")
        started = timer.start("source_edit")
        try:
            edited = session.analyze_and_render(
                video=video, duration=duration, enrichment=enrichment, settings=settings, client=client,
                cache=cache, warnings=warnings, plan_in=args.source_edit_plan_in, plan_out=args.source_edit_plan_out,
                render=args.source_edit != "plan", encoder=encoder, device=encoder_device, streams=streams,
            )
        except (ClipError, OSError) as exc:
            if args.source_edit != "on" or args.source_edit_fallback != "original":
                raise
            warning = "RESULTADO_DEGRADADO: la edición falló. Se continúa con la fuente original autorizada."
            warnings.append(warning)
            print(f"{warning} Motivo: {exc}", file=sys.stderr)
            timer.telemetry.event("fallback", "source_edit", reason="original")
        timer.mark("source_edit", started)
        sample("after_source_edit")
        if edited:
            processing = edited.manifest.get("processing_status", "VALIDATED")
            if processing == "DEGRADED":
                warnings.append("RESULTADO_DEGRADADO: la edición conservó intervalos ambiguos o requirió un fallback.")
            print(f"Video depurado: {edited.video} ({processing})")
            print(f"Revisión: {edited.video.with_name('edit_report.html')}")
        if args.source_edit in {"plan", "only"}:
            timer.telemetry.resources["source_edit"] = {
                "mode": args.source_edit, "version": edited.version if edited else None,
                "validation": "validated" if edited else None,
            }
            return 0
        if edited and args.clip_source != "original":
            video = edited.video
            source = str(video)
            duration = probe_duration(video)
            enrichment = _source_enrichment(read_json(edited.enrichment_path), duration)
            cache.video_sha = edited.manifest["hashes"][edited.video.name]
            audio_inputs = {**audio_inputs, "video": cache.video_sha, "duration": duration}
            audio = None
            publication_domain = publication_domain or "edited"
        else:
            edited = None
            if publication_domain == "edited":
                source_url = None
        if not args.source_url:
            source_url = session.publication(edited.version if edited else "original")

    transcript = enrichment.transcript
    if args.transcript_out:
        transcript_out = Path(args.transcript_out).expanduser().resolve()
        atomic_json(transcript_out, transcript.to_dict())
        print(f"Transcripción guardada: {transcript_out}")

    if not transcript.segments:
        raise ClipError("La fuente efectiva no contiene voz transcrita para seleccionar clips.")
    if session:
        check_source_edit_destinations(args, session, video)
        timer.telemetry.resources["source_edit"] = {
            "session_id": session.source["session_id"], "effective_source": edited.version if edited else "original",
            "edit_plan": edited.manifest["edit_plan_sha256"] if edited else None,
        }
    effective_style = args.style
    if args.style == "auto" and detect_gaming_style(transcript, native_vertical):
        effective_style = "gaming"
        print("Estilo detectado automáticamente: gaming")
    min_duration, max_duration = resolve_duration_bounds(args.min_duration, args.max_duration, effective_style)
    settings = ClipSettings(args.clips, min_duration, max_duration)
    settings.validate()

    sample("before_selector")
    print(f"Analizando con Ollama ({client.model}), presupuesto de selección: {policy.seconds:g}s")
    started = timer.start("ollama_texto")
    pool_settings = replace(settings, clip_count=settings.clip_count * 2) if args.tiktok else settings
    selection = select_clips(
        client, transcript, pool_settings, chunk_chars=args.chunk_chars,
        overlap_seconds=args.chunk_overlap_seconds, style=effective_style,
        min_words=args.min_clip_words, policy=policy, cache=cache, feedback=feedback,
        opportunities=args.composition["hints"] if args.composition else (),
    )
    timer.record("ollama_model_check", selection.model_check_seconds)
    timer.mark("ollama_texto", started + selection.model_check_seconds)
    sample("after_selector")
    warnings.extend(selection.warnings)
    selection_warnings_end = len(warnings)
    for warning in selection.warnings:
        print(warning, file=sys.stderr)
    summary, candidates = selection.summary, selection.candidates
    if not candidates:
        raise ClipError("No se pudieron generar clips con la transcripción disponible")

    vision_model: str | None = None
    vision_budget = RequestBudget(monotonic() + args.vision_budget)
    if selection.model_ready and not args.no_vision:
        started = timer.start("vision_model_check")
        try:
            vision_model = find_vision_model(client, args.vision_model, budget=vision_budget)
        except ClipError as exc:
            warnings.append(f"No se pudo detectar modelo multimodal: {exc}")
        if vision_model:
            print(f"Verificación visual: {vision_model}")
        elif args.vision:
            warnings.append("Se pidió --vision pero no se encontró un modelo multimodal compatible en Ollama.")
        timer.mark("vision_model_check", started)

    started = timer.start("vision_llm")
    candidates = refine_candidates(
        client,
        vision_model,
        video,
        candidates,
        transcript,
        effective_style,
        pool_settings,
        workdir / "vision",
        peaks=enrichment.peaks,
        warnings=warnings,
        budget=vision_budget,
        cache=cache,
    )
    aligned = []
    for clip in candidates:
        start, end = snap_clip_to_sentence_boundaries(
            clip.start, clip.end, transcript, min_duration=settings.min_duration,
            max_duration=settings.max_duration, video_duration=duration,
        )
        if end > start:
            aligned.append(replace(clip, start=start, end=end))
    candidates = aligned
    timer.mark("vision_llm", started)
    if vision_model:
        sample("after_vision")

    editorial_style = summary.get("estilo_aplicado", effective_style) if effective_style == "auto" else effective_style
    candidates = reconcile_visual(
        candidates, selection, transcript, pool_settings, style=editorial_style, min_words=args.min_clip_words,
        telemetry=timer.telemetry,
    )
    if args.tiktok:
        candidates = growth.prioritize(candidates, transcript, settings.clip_count)
    started = timer.start("editorial")
    candidates = apply_editorial(
        client, candidates, transcript, editorial_style, cache=cache,
        budget=RequestBudget(monotonic() + args.editorial_budget), enabled=not args.no_editorial, warnings=warnings,
        feedback=feedback,
    )
    if args.tiktok:
        candidates, notes = growth.prepare(candidates, transcript, args.series, args.episode, args.hook_variant)
    timer.mark("editorial", started)
    for warning in warnings[selection_warnings_end:]:
        if "RESULTADO_DEGRADADO" in warning:
            print(warning, file=sys.stderr)
    if not candidates:
        raise ClipError("Ningún clip superó la validación final.")
    if len(candidates) < settings.clip_count:
        warning = f"RESULTADO_DEGRADADO: {len(candidates)} de {settings.clip_count} clips superaron los filtros."
        warnings.append(warning)
        print(warning, file=sys.stderr)
    for rank, clip in enumerate(candidates, 1):
        clip.rank = rank
    if session:
        effective_intervals = [Interval(clip.start, clip.end) for clip in candidates]
        original_intervals = [
            edited.timeline.map_interval(interval, to_original=True) if edited else [interval]
            for interval in effective_intervals
        ]
        if source_url and publication_domain == "original":
            publication_starts = [intervals[0].start if intervals else clip.start
                                  for intervals, clip in zip(original_intervals, candidates)]


    render_dir = Path(args.render_dir).expanduser().resolve() if args.render_dir else None
    render_transcripts = [transcript for _ in candidates]
    if render_dir and not args.no_polish_subtitles and not selection.model_ready:
        warnings.append("RESULTADO_DEGRADADO: se conservaron los subtítulos originales sin Ollama.")
        timer.telemetry.event("fallback", "subtitles", reason="not_applicable", count=len(candidates))
    if render_dir and not args.no_polish_subtitles and selection.model_ready:
        print("Corrigiendo subtítulos por clip con Ollama...")
        started = timer.start("subtitle_polish")
        budget = RequestBudget(monotonic() + args.subtitles_budget)
        identity = client.cache_identity("subtitles") if cache.root is not None else None
        transcript_key = fingerprint(asdict(transcript)) if identity is not None else None
        for index, clip in enumerate(candidates):
            key = {"version": 2, "model": identity, "transcript": transcript_key, "start": clip.start, "end": clip.end}
            cached = cache.get("subtitles", key) if identity is not None else None
            if cached is not None:
                try:
                    render_transcripts[index] = validated_transcript(cached, duration)
                    print(f"Checkpoint de subtítulos reutilizado para clip_{index + 1:02d}")
                    continue
                except ClipError:
                    warnings.append("Se ignoró un checkpoint de subtítulos inválido.")
            if not budget.available():
                warnings.append("RESULTADO_DEGRADADO: presupuesto de subtítulos agotado. Se conservó el texto original.")
                timer.telemetry.event("fallback", "subtitles", reason="bounded_time", count=len(candidates) - index)
                break
            polished = polish_clip_subtitles(client, transcript, clip.start, clip.end, warnings=warnings, budget=budget)
            render_transcripts[index] = polished
            if identity is not None and polished is not transcript:
                cache.put("subtitles", key, asdict(polished))
        timer.mark("subtitle_polish", started)

    crops: list[tuple[int, int, int, int] | None] = []
    framing_modes: list[str] = []
    render_details: list[dict[str, float]] = []
    sample("after_text_specialists")
    if render_dir:
        inputs = {video.resolve()}
        if session:
            inputs.add(Path(session.source["source_path"]).resolve())
        for index in range(1, len(candidates) + 1):
            for extension in (*MEDIA_EXTENSIONS, *EXPORT_EXTENSIONS):
                if (render_dir / f"clip_{index:02d}.{extension}").resolve() in inputs:
                    raise ClipError("El destino de render coincide con una fuente audiovisual.")
        render_dir.mkdir(parents=True, exist_ok=True)
        started = timer.start("render_total")
        shared = {
            "version": 5, "video": cache.video_sha, "audio": audio_inputs, "fps": source_fps,
            "encoder": encoder, "encoder_device": str(encoder_device), "native_vertical": native_vertical,
            "opencv": _package_versions("opencv-python", "opencv-python-headless", "opencv-contrib-python",
                                        "opencv-contrib-python-headless")
            if cache.root is not None else None,
            "enhance": enhance_mode, "style": effective_style,
            "sfx": sfx_identity() if cache.root is not None and args.viral_fx == "on" else {},
            "flags": {name: getattr(args, name) for name in (
                "accent", "no_hook", "no_microzoom", "no_sfx", "framing", "viral_fx",
                "diagram_zoom", "split_webcam", "no_vertical",
                "no_subtitles", "no_vocal_boost", "isolate_vocals", "no_isolate_vocals",
            )},
        }
        jobs = []
        results = {}
        for index, (clip, clip_transcript) in enumerate(zip(candidates, render_transcripts), 1):
            key = {
                **shared, "destination": str(render_dir), "index": index, "start": clip.start, "end": clip.end,
                "hook": clip.hook_visual_pantalla, "title": clip.titulo_corto or clip.title,
                "diagram_roi": clip.diagram_roi, "webcam_corner": clip.webcam_corner,
                "subtitles": fingerprint(asdict(clip_transcript)) if cache.root is not None else None,
            }
            saved = cache.get("render", key)
            reusable = (isinstance(saved, dict) and isinstance(saved.get("result"), list)
                        and len(saved["result"]) == 4
                        and valid_files(render_dir, index, saved.get("files", {}), MEDIA_EXTENSIONS))
            if reusable:
                print(f"Checkpoint de render reutilizado para clip_{index:02d}")
                results[index] = saved["result"]
                effective_encoder = "libx264" if used_software_fallback(saved["result"][2]) else encoder
                timer.telemetry.clip(index, "reused", saved["result"][3], encoder=effective_encoder)
            else:
                jobs.append((index, clip, clip_transcript, key))
        if jobs:
            workers = min(worker_limit, len(jobs))
            resource_config["render_workers_used"] = workers
            print(f"Renderizando {len(jobs)} clips en {render_dir} ({workers} en paralelo)")
            wav = prepared_audio()

            def render_job(index, clip, clip_transcript, key):
                print(f"Render de clip {index}/{len(candidates)}")
                try:
                    return publish_render(index, clip, clip_transcript, key)
                except BaseException as exc:
                    timer.telemetry.clip(index, "cancelled" if isinstance(exc, KeyboardInterrupt) else "failed")
                    raise

            def publish_render(index, clip, clip_transcript, key):
                with tempfile.TemporaryDirectory(prefix=f".clip_{index:02d}.", dir=render_dir) as staging_dir:
                    staging = Path(staging_dir)
                    result = _render_one_clip(
                        args, index, clip, video, clip_transcript, staging, workdir, enhance_mode,
                        audio_mode, encoder, wav, clip.start, source_fps, source_url, effective_style, native_vertical,
                    )
                    hashes = render_manifest(staging, index, clip.end - clip.start)
                    publish_clip(staging, render_dir, index)
                    cache.put("render", key, {"files": hashes, "result": result})
                    effective_encoder = "libx264" if used_software_fallback(result[2]) else encoder
                    if encoder != effective_encoder:
                        timer.telemetry.event("fallback", "render", reason="encoder", unit=("clip", str(index)))
                    timer.telemetry.clip(index, "complete", result[3], encoder=effective_encoder)
                    return result

            if workers == 1:
                for job in jobs:
                    results[job[0]] = render_job(*job)
            else:
                with ThreadPoolExecutor(max_workers=workers) as executor:
                    futures = [(job[0], executor.submit(render_job, *job)) for job in jobs]
                    try:
                        for index, future in futures:
                            results[index] = future.result()
                    except BaseException:
                        for index, future in futures:
                            if future.cancel():
                                timer.telemetry.clip(index, "cancelled")
                        raise
        rendered_now = {job[0] for job in jobs}
        for index, clip in enumerate(candidates, 1):
            publication_clip = replace(clip, start=publication_starts[index - 1]) if publication_starts else clip
            provenance = (clip_provenance(session, edited, clip, original_intervals[index - 1]) if session else
                          _compose_provenance(args.composition, clip))
            export_key = {"version": 2, "destination": str(render_dir), "index": index,
                          "clip": asdict(publication_clip), "source_url": source_url, "provenance": provenance}
            if args.tiktok:
                export_key["growth"] = notes[index - 1]
            if args.cover:
                export_cover(render_dir / f"clip_{index:02d}.mp4", workdir)
            saved = cache.get("export", export_key) if index not in rendered_now else None
            if index in rendered_now or saved is None or not valid_files(render_dir, index, saved, EXPORT_EXTENSIONS):
                txt, meta = (render_dir / f"clip_{index:02d}.{ext}" for ext in EXPORT_EXTENSIONS)
                atomic_write(txt, clip_post_text(publication_clip, source_url).encode("utf-8"))
                info = clip_metadata(publication_clip, index, source_url)
                if args.tiktok:
                    info["crecimiento"] = notes[index - 1]
                if provenance:
                    info.update({"inicio": clip.start, "fin": clip.end, "trazabilidad": provenance})
                atomic_json(meta, info)
                if cache.root is not None:
                    cache.put("export", export_key, {"txt": file_hash(txt), "json": file_hash(meta)})
                timer.telemetry.event("export", "export", unit=("clip", str(index)))
            crop, framing_mode, clip_warnings, clip_timings = results[index]
            crops.append(crop)
            framing_modes.append(framing_mode)
            warnings.extend(clip_warnings)
            render_details.append(clip_timings)
        timer.mark("render_total", started)
        sample("after_render")

    warnings.extend(cache.warnings)
    warnings.extend(client.warnings)
    output = build_output(
        source=source,
        source_path=video if session or not url else None,
        url=None if session else url,
        duration=duration,
        transcript=transcript,
        summary=summary,
        clips=candidates,
        whisper_model=args.whisper_model,
        ollama_model=client.model,
        render_dir=render_dir,
        video_name=args.name or safe_stem(video.name),
        warnings=warnings,
        crops=crops,
        subtitles_burned=bool(render_dir) and not args.no_subtitles,
        framing_modes=framing_modes,
        style=effective_style,
        source_url=source_url,
        publication_starts=publication_starts,
        timings=timer.times,
        render_details=render_details,
    )
    try:
        package_version = version("ai-local-clipping")
    except PackageNotFoundError:
        package_version = None
    from . import editorial as editorial_module, selection as selection_module, vision as vision_module
    build_files = [Path(__file__), Path(growth.__file__), Path(selection_module.__file__), Path(editorial_module.__file__),
                   Path(vision_module.__file__), Path(__file__).with_name("media.py"), Path(__file__).with_name("schema.py")]
    pipeline_digest = fingerprint([file_hash(path) for path in build_files])
    editorial_model = client.text_models["editorial"] if not args.no_editorial else None
    prompt_hash = fingerprint({"selector": SELECTOR_SYSTEM, "editorial": EDITORIAL_SYSTEM,
                               "pipeline": pipeline_digest, "feedback": feedback[1] if feedback else None})
    output["trazabilidad"] = {
        "run_id": timer.telemetry.run_id,
        "source_hash": cache.video_sha or file_hash(video),
        "pipeline_version": f"{package_version or 'local'}+{pipeline_digest[:12]}",
        "editorial_model": editorial_model,
        "configuration": {
            "style": effective_style, "min_duration": min_duration, "max_duration": max_duration,
            "framing": args.framing, "diagram_zoom": args.diagram_zoom, "split_webcam": args.split_webcam,
            "enhance": enhance_mode, "audio_mode": audio_mode,
            "encoder": encoder, "selector_model": client.model, "vision_model": vision_model,
            "feedback": feedback[1] if feedback else None,
        },
    }
    if session:
        output["fuente"]["adquisicion_url"] = session.source.get("acquisition_url")
        output["trazabilidad"]["source_edit"] = timer.telemetry.resources["source_edit"]
        output["trazabilidad"]["original_source_hash"] = session.source["source_sha256"]
        output["fuente"]["dominio_publicacion"] = (publication_domain or "original") if source_url else None
    for index, (row, clip) in enumerate(zip(output["clips"], candidates)):
        growth_features = {}
        if args.tiktok:
            row["crecimiento"] = notes[index]
            hidden = args.no_hook or args.no_subtitles or args.viral_fx == "off"
            growth_features = {
                "series": args.series, "hook_type": "sin_banner" if hidden else args.hook_variant,
                "cta_type": "seguir_serie" if args.series else "editorial",
            }
        applied_editorial_model = editorial_model if clip.razonamiento_editorial else None
        render_path = Path(row["archivo"]) if row["archivo"] else None
        row["trazabilidad"] = {
            **(clip_provenance(session, edited, clip, original_intervals[index]) if session else
               _compose_provenance(args.composition, clip)),
            "render_hash": file_hash(render_path) if render_path else None,
            "features": {
                "topic": clip.tags[0] if clip.tags else None,
                **growth_features,
                "model": applied_editorial_model,
                "model_digest": client.known_model_digest(applied_editorial_model),
                "prompt_hash": prompt_hash,
                **({"source_kind": "master"} if args.composition else {}),
                **({"source_kind": "edited" if edited else "original",
                    "source_edit_profile": edited.manifest["profile"] if edited else None} if session else {}),
            },
        }
    output_path = Path(args.output).expanduser().resolve()
    started = timer.start("json_output")
    atomic_json(output_path, output)
    timer.telemetry.event("export", "json_output")
    timer.mark("json_output", started)
    print(f"Listo: {output_path} ({len(candidates)} clips)")
    for index, clip in enumerate(candidates, start=1):
        print(f"  {index:02d}. {clip.start:.1f}-{clip.end:.1f}s  {clip.title}")
    return 0



def _compose_provenance(composition: dict | None, clip: ClipCandidate) -> dict:
    if not composition:
        return {}
    from .compose.project import master_to_sources

    return {"composition_id": composition["project_id"], "master_version": composition["version"],
            "source_hash": composition["master_sha256"],
            "effective_interval": {"start": clip.start, "end": clip.end},
            "original_intervals": master_to_sources(composition["timeline"], clip.start, clip.end)}


def _source_enrichment(payload: dict, duration: float) -> AudioEnrichment:
    if payload.get("transcript", {}).get("segments") == []:
        return AudioEnrichment(Transcript([], duration=duration), {}, {})
    return restore_enrichment(payload, duration)
