"""Compara modelos locales con los especialistas de producción."""

from __future__ import annotations

import argparse
from collections import Counter
from contextlib import redirect_stderr, redirect_stdout
import csv
from dataclasses import asdict, dataclass, replace
import io
import json
import math
import os
from pathlib import Path
import platform
import re
import shutil
import statistics
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Event, Thread
from time import monotonic, perf_counter
from typing import Any
from urllib.parse import urlsplit

from clipper.checkpoints import Checkpoints, atomic_json, atomic_write, file_hash, fingerprint
from clipper.editorial import apply_editorial
from clipper.inference import INFERENCE_DEFAULTS, TEMPLATE_MARGIN, InferenceError, RequestBudget
from clipper.media import probe_duration
from clipper.media_checkpoints import validated_transcript
from clipper.ollama import OllamaClient, OllamaTransport
from clipper.schema import ClipCandidate, ClipError, ClipSettings, Transcript
from clipper.selection import RecoveryPolicy, select_clips, validate_overlap
from clipper.telemetry import RunTelemetry
from clipper.vision import detect_layout_cv, refine_candidates

TEXT_MODELS = ("qwen2.5:7b", "qwen3:4b", "qwen3:8b", "qwen3:14b", "gemma3:12b")
VISION_MODELS = ("qwen3-vl:4b", "qwen3-vl:8b", "minicpm-v:8b")
ROLES = ("selector", "editorial", "vision", "pipeline")
DEFAULT_FIXTURE = Path(__file__).with_name("fixtures") / "clipping-es-v1.json"
MODEL_PATTERN = r"[A-Za-z0-9._-]+(?:/[A-Za-z0-9._-]+)*(?::[A-Za-z0-9._-]+)?"
SAMPLE_INTERVAL = 0.1


@dataclass(frozen=True)
class Fixture:
    transcript: Transcript
    style: str
    expected: list[tuple[float, float]]
    editorial: tuple[float, float]
    visual: tuple[float, float]
    diagram_roi: tuple[float, float, float, float] | None
    webcam_corner: str
    digest: str

    @classmethod
    def load(cls, path: Path) -> Fixture:
        try:
            payload = json.loads(path.read_bytes())
            if payload["version"] != 1:
                raise ValueError("Versión de fixture incompatible")
            duration = float(payload["transcript"]["duracion_segundos"])
            if not math.isfinite(duration) or duration <= 0:
                raise ValueError("Duración inválida")

            def interval(raw) -> tuple[float, float]:
                start, end = map(float, raw)
                if not 0 <= start < end <= duration:
                    raise ValueError("Rango marcado fuera del fixture")
                return start, end

            visual = payload["visual"]
            roi = visual["diagram_roi"]
            if roi is not None:
                x, y, width, height = map(float, roi)
                if not (0 <= x < 1 and 0 <= y < 1 and 0 < width <= 1 - x and 0 < height <= 1 - y):
                    raise ValueError("ROI del fixture inválida")
                roi = (x, y, width, height)
            if visual["webcam_corner"] not in {"none", "top-left", "top-right", "bottom-left", "bottom-right"}:
                raise ValueError("Esquina de webcam inválida")
            if payload["style"] not in {"auto", "educar", "gaming", "humor", "noticias", "vender", "debate"}:
                raise ValueError("Estilo de fixture inválido")
            expected = [interval(row) for row in payload["reference_ranges"]]
            if not expected:
                raise ValueError("El fixture requiere referencias de selección")
            return cls(validated_transcript(payload["transcript"], duration), payload["style"], expected,
                       interval(payload["editorial_range"]), interval(visual["range"]),
                       roi, visual["webcam_corner"], fingerprint(payload))
        except (KeyError, TypeError, ValueError, OSError) as exc:
            raise ClipError(f"Fixture inválido: {exc}") from exc


@dataclass(frozen=True)
class Case:
    role: str
    model: str


def _csv_values(value: str) -> list[str]:
    items = list(dict.fromkeys(item.strip() for item in value.split(",") if item.strip()))
    if not items:
        raise argparse.ArgumentTypeError("Se espera al menos un valor")
    return items


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, required=True, help="Directorio padre para las corridas")
    parser.add_argument("--fixture", type=Path, default=DEFAULT_FIXTURE)
    parser.add_argument("--video", type=Path, help="Video local con la misma duración del fixture")
    parser.add_argument("--ollama-host", help="Servidor Ollama. Por defecto usa OLLAMA_HOST o localhost")
    parser.add_argument("--roles", type=_csv_values, default=list(ROLES[:3]),
                        help="selector,editorial,vision,pipeline (pipeline hace render)")
    parser.add_argument("--models", type=_csv_values, default=list(TEXT_MODELS))
    parser.add_argument("--vision-models", type=_csv_values, default=list(VISION_MODELS))
    parser.add_argument("--pipeline-vision-model", help="Modelo visual fijo para la matriz pipeline")
    parser.add_argument("--warm-runs", type=int, default=3)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--num-ctx", type=int, default=8192)
    parser.add_argument("--timeout", type=float, default=90.0, help="Segundos por petición")
    parser.add_argument("--budget", type=float, default=180.0, help="Presupuesto en segundos por etapa")
    parser.add_argument("--chunk-chars", type=int, default=1400)
    parser.add_argument("--chunk-overlap-seconds", type=float, default=15.0)
    parser.add_argument("--keep-alive", default="5m", help="Retención Ollama por petición")
    parser.add_argument("--render-workers", type=int, choices=(1, 2), default=2)
    parser.add_argument("--resource-report", action="store_true", help="Incluye transiciones de recursos en modo pipeline")
    parser.add_argument("--review-pack", action="store_true",
                        help="Genera artefactos locales con copy y rangos para evaluación humana ciega")
    return parser


def _configure(client: OllamaClient, args: argparse.Namespace) -> None:
    # A benchmark fixes all sampling controls used here, regardless of CLIPS_OLLAMA_*.
    client.profiles = {
        role: replace(profile, num_ctx=args.num_ctx, timeout=args.timeout, seed=args.seed, keep_alive=args.keep_alive)
        for role, profile in INFERENCE_DEFAULTS.items()
    }
    client.timeout = args.timeout
    client.text_models.update(editorial=client.model, subtitles=client.model)


def _synthetic_video(path: Path, duration: float) -> None:
    boxes = [
        "drawbox=x=48:y=40:w=217:h=97:color=white:t=2",
        "drawbox=x=59:y=54:w=64:h=30:color=white:t=2",
        "drawbox=x=138:y=54:w=108:h=30:color=white:t=2",
        "drawbox=x=59:y=93:w=187:h=30:color=white:t=2",
    ]
    try:
        subprocess.run([
            "ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i", "color=c=steelblue:s=320x180:r=6",
            "-f", "lavfi", "-i", "sine=f=440:r=16000", "-t", str(duration), "-vf", ",".join(boxes),
            "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac", str(path),
        ], check=True, timeout=max(60, duration * 2), capture_output=True)
    except (OSError, subprocess.SubprocessError) as exc:
        raise ClipError("No se pudo construir el video sintético con FFmpeg.") from exc


def _overlap(a: tuple[float, float], b: tuple[float, float]) -> float:
    union = max(a[1], b[1]) - min(a[0], b[0])
    return max(0, min(a[1], b[1]) - max(a[0], b[0])) / union if union > 0 else 0.0


def _roi_iou(a: tuple | None, b: tuple | None) -> float | None:
    if b is None:
        return None
    if a is None:
        return 0.0
    overlap = max(0.0, min(a[0] + a[2], b[0] + b[2]) - max(a[0], b[0])) * max(
        0.0, min(a[1] + a[3], b[1] + b[3]) - max(a[1], b[1])
    )
    return overlap / (a[2] * a[3] + b[2] * b[3] - overlap)


def _range_metrics(predicted: list[tuple[float, float]], expected: list[tuple[float, float]]) -> dict:
    # Match in descending IoU, each interval at most once.
    pairs = sorted(((_overlap(a, b), i, j) for i, a in enumerate(predicted)
                    for j, b in enumerate(expected)), reverse=True)
    matched_predicted: set[int] = set()
    matched_expected: set[int] = set()
    for iou, i, j in pairs:
        if iou >= 0.5 and i not in matched_predicted and j not in matched_expected:
            matched_predicted.add(i)
            matched_expected.add(j)
    matches = len(matched_expected)
    return {"candidate_count": len(predicted), "reference_count": len(expected), "range_matches_iou_50": matches,
            "range_precision_iou_50": matches / len(predicted) if predicted else None,
            "range_recall_iou_50": matches / len(expected) if expected else None}


def _candidate(bounds: tuple[float, float]) -> ClipCandidate:
    return ClipCandidate(*bounds, "Fragmento", "", [], "", 0.5)


def _select(client: OllamaClient, fixture: Fixture, args: argparse.Namespace) -> tuple[dict, dict]:
    result = select_clips(
        client, fixture.transcript, ClipSettings(len(fixture.expected), 15, 35),
        chunk_chars=args.chunk_chars, overlap_seconds=args.chunk_overlap_seconds,
        style=fixture.style, policy=RecoveryPolicy(args.budget, 3),
        cache=Checkpoints(None),
    )
    ranges = [(clip.start, clip.end) for clip in result.candidates]
    return _range_metrics(ranges, fixture.expected), {"candidates": [
        {"range": [clip.start, clip.end], "reason": clip.reason, "evidence": clip.evidencia_acustica_visual,
         "excerpt": fixture.transcript.text_for_range(clip.start, clip.end)} for clip in result.candidates
    ]}


def _edit(client: OllamaClient, fixture: Fixture, args: argparse.Namespace) -> tuple[dict, dict]:
    result = apply_editorial(
        client, [_candidate(fixture.editorial)], fixture.transcript, fixture.style, cache=Checkpoints(None),
        budget=RequestBudget(monotonic() + args.budget), enabled=True, warnings=[],
    )[0]
    excerpt = fixture.transcript.text_for_range(*fixture.editorial)
    return {"editorial_evidence_present": bool(result.razonamiento_editorial),
            "hook_within_limit": 2 <= len(result.hook_visual_pantalla.split()) <= 5,
            "hashtag_count": len(result.hashtags)}, {
        "range": fixture.editorial, "excerpt": excerpt, "title": result.title, "copy": result.descripcion_redes,
        "hook": result.hook_visual_pantalla, "hashtags": result.hashtags,
    }


def _vision(
    client: OllamaClient, case: Case, fixture: Fixture, video: Path, work: Path, args: argparse.Namespace,
) -> tuple[dict, dict]:
    start, end = fixture.visual
    if case.model != "opencv":
        clip = refine_candidates(
            client, case.model, video, [_candidate(fixture.visual)], fixture.transcript, fixture.style,
            ClipSettings(1, 15, 35), work, warnings=[], budget=RequestBudget(monotonic() + args.budget),
        )[0]
        roi, corner = clip.diagram_roi, clip.webcam_corner
    else:
        roi, corner = None, "none"
    used_cv = case.model == "opencv" or roi is None
    if used_cv:
        layout = detect_layout_cv(video, start, end, work, 1)
        roi = layout.roi
        if corner == "none":
            corner = layout.webcam_corner
    return {"diagram_iou": _roi_iou(roi, fixture.diagram_roi), "diagram_detected": roi is not None,
            "webcam_match": corner == fixture.webcam_corner, "used_opencv": used_cv}, {
        "range": fixture.visual, "predicted_roi": roi, "reference_roi": fixture.diagram_roi,
        "predicted_webcam_corner": corner, "reference_webcam_corner": fixture.webcam_corner,
    }


def _pipeline(
    client: OllamaClient, case: Case, fixture: Fixture, video: Path, work: Path, args: argparse.Namespace,
) -> tuple[dict, dict, dict]:
    transcript_file, output = work / "transcript.json", work / "clips.json"
    atomic_json(transcript_file, fixture.transcript.to_dict())
    flags = [
        str(video), "--transcript", str(transcript_file), "--style", fixture.style,
        "--ollama-host", client.host, "--ollama-model", case.model, "--editorial-model", case.model,
        "--ollama-num-ctx", str(args.num_ctx), "--ollama-timeout", str(args.timeout), "--ollama-seed", str(args.seed),
        "--selection-budget", str(args.budget), "--vision-budget", str(args.budget), "--editorial-budget", str(args.budget),
        "--subtitles-budget", str(args.budget), "--clips", str(len(fixture.expected)),
        "--min-duration", "15", "--max-duration", "35", "--chunk-chars", str(args.chunk_chars),
        "--chunk-overlap-seconds", str(args.chunk_overlap_seconds), "--ollama-keep-alive", args.keep_alive,
        "--render-workers", str(args.render_workers), "--render-dir", str(work / "render"),
        "-o", str(output), "--no-cache",
    ]
    if args.resource_report:
        flags.append("--resource-report")
    if args.pipeline_vision_model:
        flags += ["--vision", "--vision-model", args.pipeline_vision_model]
    else:
        flags.append("--no-vision")
    # Pin the same profiles as the isolated role experiments. Subtitles have an
    # independent environment override and CLI profiles otherwise honor env.
    clean_env = {key: value for key, value in os.environ.items() if not key.startswith("CLIPS_OLLAMA_")}
    clean_env["CLIPS_OLLAMA_SUBTITLES_MODEL"] = case.model
    code = subprocess.run(
        [sys.executable, "-m", "clipper", *flags], env=clean_env,
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False,
    ).returncode
    if code in (130, -2):
        raise KeyboardInterrupt
    report_path = output.with_suffix(".run.json")
    report = json.loads(report_path.read_text()) if report_path.is_file() else {"status": "failed"}
    data = json.loads(output.read_text()) if output.is_file() else {"clips": []}
    clips = data["clips"]
    metrics = _range_metrics([(clip["inicio"], clip["fin"]) for clip in clips], fixture.expected)
    metrics.update(exit_code=code, output_clips=sum(bool(clip.get("archivo")) for clip in clips))
    review = {"clips": [{"range": [clip["inicio"], clip["fin"]], "title": clip["titulo"],
                         "copy": clip["descripcion_redes"],
                         "excerpt": fixture.transcript.text_for_range(clip["inicio"], clip["fin"])}
                        for clip in clips]}
    return metrics, review, report


def _rss_bytes() -> int | None:
    try:
        for line in Path("/proc/self/status").read_text().splitlines():
            if line.startswith("VmRSS:"):
                return int(line.split()[1]) * 1024
    except (OSError, ValueError, IndexError):
        pass
    return None


class MemorySampler:
    def __enter__(self):
        self.peak = _rss_bytes()
        self.stop = Event()
        self.thread = Thread(target=self._sample, daemon=True)
        self.thread.start()
        return self

    def _sample(self):
        while not self.stop.wait(SAMPLE_INTERVAL):
            value = _rss_bytes()
            if value is not None:
                self.peak = max(self.peak or 0, value)

    def __exit__(self, *args):
        self.stop.set()
        self.thread.join()
        finishing = _rss_bytes()
        if finishing is not None:
            self.peak = max(self.peak or 0, finishing)


def _snapshot(client: OllamaClient, model: str, digest: str | None) -> dict[str, Any]:
    if model == "opencv":
        return {"resident": None, "size_vram_bytes": None, "context_length": None}
    try:
        active = client.runtime_snapshot("/api/ps")["models"]
        if not isinstance(active, list):
            raise ValueError
        item = next((row for row in active if (
            row.get("name") in (model, f"{model}:latest") or row.get("model") in (model, f"{model}:latest")
            or (digest and row.get("digest") == digest)
        )), None)
        fields = {name: item.get(name) if item and type(item.get(name)) is int else None
                  for name in ("size_vram", "size", "context_length")}
        return {"resident": item is not None, "size_vram_bytes": fields["size_vram"],
                "loaded_size_bytes": fields["size"], "context_length": fields["context_length"]}
    except (InferenceError, KeyError, ValueError, TypeError, AttributeError):
        return {"resident": None, "size_vram_bytes": None, "context_length": None}


def _run_trial(
    case: Case, client: OllamaClient, fixture: Fixture, args: argparse.Namespace, video: Path | None,
    work: Path, phase: str, repeat: int, before: dict, digest: str | None,
) -> tuple[dict, dict]:
    telemetry = RunTelemetry()
    client.telemetry = telemetry
    started = perf_counter()
    metrics, review = {}, {}
    pipeline_report = None
    error, status = None, "complete"
    with MemorySampler() as memory:
        try:
            with open(os.devnull, "w") as quiet, redirect_stdout(quiet), redirect_stderr(quiet):
                if case.role == "selector":
                    metrics, review = _select(client, fixture, args)
                elif case.role == "editorial":
                    metrics, review = _edit(client, fixture, args)
                elif case.role == "vision":
                    metrics, review = _vision(client, case, fixture, video, work, args)
                else:
                    metrics, review, pipeline_report = _pipeline(client, case, fixture, video, work, args)
        except (ClipError, OSError) as exc:
            error = exc.kind.value if isinstance(exc, InferenceError) else "execution_failed"
            status = "failed"
    elapsed = perf_counter() - started
    local_report = telemetry.report(status, exit_code=1 if error else 0)
    report = pipeline_report or local_report
    if status == "complete" and pipeline_report is not None:
        status = pipeline_report.get("status", "failed")
    requests = [row for row in report.get("requests", []) if row["role"] != "discovery"]
    counts = Counter(row["status"] for row in requests)
    events = report.get("counters", {}).get("events", {})
    fallbacks = events.get("fallback", 0)
    if metrics.get("used_opencv") and case.model != "opencv" and not fallbacks:
        fallbacks = 1
    if status == "complete" and (fallbacks or (counts.get("ok", 0) == 0 and case.model != "opencv")):
        status = "degraded"
    token_totals = {}
    for field in ("generated_tokens", "prompt_tokens"):
        available = [row["ollama"][field] for row in requests
                     if row["ollama"] is not None and row["ollama"][field] is not None]
        token_totals[field] = sum(available) if available else None
    generated_per_sec = [row["ollama"]["tokens_per_second"] for row in requests
                         if row["ollama"] is not None and row["ollama"]["tokens_per_second"] is not None]
    observed_phase = phase
    if phase == "warm" and before["resident"] is not True:
        observed_phase = "warm_not_resident" if before["resident"] is False else "warm_unverified"
    row = {
        "role": case.role, "model": case.model, "model_digest": digest, "phase": observed_phase, "repeat": repeat,
        "status": status, "reason": error, "wall_seconds": round(elapsed, 6),
        "memory": {"scope": "benchmark_process_rss", "sampling_seconds": SAMPLE_INTERVAL,
                   "observed_peak_bytes": memory.peak},
        "ollama_before": before, "ollama_after": _snapshot(client, case.model, digest),
        "json_contract_successes": counts.get("ok", 0),
        "truncated_requests": counts.get("truncated", 0),
        "failed_requests": len(requests) - counts.get("ok", 0),
        "fallback_count": fallbacks, "generation_requests": len(requests), **token_totals,
        "generation_tps_median": statistics.median(generated_per_sec) if generated_per_sec else None,
        "deterministic_metrics": metrics, "requests": requests, "stages": report.get("stages", []),
    }
    if pipeline_report and "resources" in pipeline_report:
        row["pipeline_resources"] = pipeline_report["resources"]
    return row, review


def _case_support(client: OllamaClient, case: Case, args: argparse.Namespace) -> tuple[str | None, str | None]:
    if case.model == "opencv":
        return None, None
    deadline = monotonic() + 10
    try:
        actual = client.installed_name(case.model, deadline)
        if actual is None:
            return "model_not_installed", None
        identity = client.cache_identity("vision" if case.role == "vision" else "selector", actual)
        raw_digest = identity["digest"] if identity else ""
        digest = raw_digest if re.fullmatch(r"(?:sha256:)?[0-9a-fA-F]{64}", raw_digest) else None
        capabilities = client.model_capabilities(actual, deadline)
        if case.role == "vision" and capabilities.supports("vision") is not True:
            return "vision_not_advertised", digest
        if capabilities.supports("completion") is False:
            return "completion_not_advertised", digest
        if capabilities.context_length is not None and capabilities.context_length < args.num_ctx:
            return "model_context_below_comparison_context", digest
        return None, digest
    except InferenceError as exc:
        return f"discovery_{exc.kind.value}", None


def _distribution(samples: list[float]) -> dict[str, Any]:
    row = {"n": len(samples), "median": None, "mad": None, "minimum": None, "maximum": None}
    if samples:
        median = statistics.median(samples)
        row.update(median=median, mad=statistics.median(abs(sample - median) for sample in samples),
                   minimum=min(samples), maximum=max(samples))
        if len(samples) >= 20:
            row["p95_linear"] = statistics.quantiles(samples, n=100, method="inclusive")[94]
    return row


def _request_rates(rows: list[dict]) -> dict:
    requests = sum(row.get("generation_requests", 0) for row in rows)
    return {"generation_requests": requests, **{
        f"{name}_rate": sum(row.get(key, 0) for row in rows) / requests if requests else None
        for name, key in (("contract_success", "json_contract_successes"), ("truncation", "truncated_requests"),
                          ("failure", "failed_requests"))
    }}


def summarize(rows: list[dict]) -> list[dict]:
    groups = {}
    for row in rows:
        key = (row["role"], row["model"], row["phase"])
        groups.setdefault(key, []).append(row)
    return [
        {"role": role, "model": model, "phase": phase, "n_rows": len(items),
         "statuses": dict(Counter(row["status"] for row in items)),
         **_request_rates(items),
         "wall_seconds": _distribution([row["wall_seconds"] for row in items if "wall_seconds" in row]),
         "generation_tps": _distribution([row["generation_tps_median"] for row in items
                                          if row.get("generation_tps_median") is not None])}
        for (role, model, phase), items in groups.items()
    ]


def _write_csv(path: Path, rows: list[dict]) -> None:
    stream = io.StringIO(newline="")
    fields = ("role", "model", "model_digest", "phase", "repeat", "status", "reason", "wall_seconds",
              "generation_requests", "json_contract_successes", "truncated_requests", "failed_requests",
              "fallback_count", "prompt_tokens", "generated_tokens",
              "generation_tps_median", "resident_before", "observed_vram_bytes", "process_rss_observed_peak_bytes",
              "candidate_count", "range_matches_iou_50", "diagram_iou", "webcam_match")
    writer = csv.DictWriter(stream, fieldnames=fields, extrasaction="ignore")
    writer.writeheader()
    for row in rows:
        writer.writerow({**row, **row.get("deterministic_metrics", {}),
                         "resident_before": row.get("ollama_before", {}).get("resident"),
                         "observed_vram_bytes": row.get("ollama_after", {}).get("size_vram_bytes"),
                         "process_rss_observed_peak_bytes": row.get("memory", {}).get("observed_peak_bytes")})
    atomic_write(path, stream.getvalue().encode("utf-8"))


def _runtime_version(client: OllamaClient) -> str | None:
    try:
        result = client.runtime_snapshot("/api/version").get("version")
        return result if isinstance(result, str) and re.fullmatch(r"[0-9][0-9A-Za-z.+-]{0,60}", result) else None
    except InferenceError:
        return None


def _machine() -> dict:
    cpu = platform.processor() or None
    if not cpu:
        try:
            cpu = next(line.split(":", 1)[1].strip() for line in Path("/proc/cpuinfo").read_text().splitlines()
                       if line.startswith("model name"))
        except (OSError, StopIteration):
            pass
    try:
        ram = os.sysconf("SC_PHYS_PAGES") * os.sysconf("SC_PAGE_SIZE")
    except (AttributeError, OSError, ValueError):
        ram = None
    return {"os": platform.system(), "kernel": platform.release(), "cpu": cpu,
            "arch": platform.machine(), "visible_cpu_count": os.cpu_count(), "ram_bytes": ram,
            "python": platform.python_version()}


def _ffmpeg_version() -> str | None:
    try:
        first = subprocess.check_output(["ffmpeg", "-version"], text=True, timeout=5).splitlines()[0]
        return first.split()[2]
    except (OSError, subprocess.SubprocessError, IndexError):
        return None


def run_benchmark(
    args: argparse.Namespace, *, transport_factory=OllamaTransport,
) -> Path:
    validate_overlap(args.chunk_overlap_seconds)
    fixture = Fixture.load(args.fixture)
    environment_client = OllamaClient(args.ollama_host)
    environment_client.transport = transport_factory(environment_client.host)
    ollama_version = _runtime_version(environment_client)
    run_id = RunTelemetry().run_id
    out = args.output_dir / run_id
    out.mkdir(mode=0o700, parents=True)
    rows, reviews, review_key = [], [], []
    duration = fixture.transcript.total_duration()
    with TemporaryDirectory(prefix="clipping-bench-") as directory:
        root = Path(directory)
        video = None
        if {"vision", "pipeline"}.intersection(args.roles):
            if args.video is None and args.fixture.resolve() != DEFAULT_FIXTURE.resolve():
                raise ClipError("Un fixture visual propio requiere --video con el material etiquetado.")
            video = args.video or root / "fixture.mp4"
            if args.video is None:
                _synthetic_video(video, duration)
            if abs(probe_duration(video) - duration) > 0.5:
                raise ClipError("La duración del video es incompatible con el fixture.")
        video_digest = file_hash(video) if video is not None else None
        cases = [Case(role, model) for role in args.roles
                 for model in (dict.fromkeys([*args.vision_models, "opencv"]) if role == "vision" else args.models)]
        for number, case in enumerate(cases, 1):
            print(f"[{number}/{len(cases)}] {case.role} {case.model}", file=sys.stderr)
            client = OllamaClient(args.ollama_host, case.model)
            client.transport = transport_factory(client.host)
            _configure(client, args)
            skip, digest = _case_support(client, case, args)
            vision_digest = None
            if not skip and case.role == "pipeline" and args.pipeline_vision_model:
                skip, vision_digest = _case_support(client, Case("vision", args.pipeline_vision_model), args)
                skip = f"pipeline_{skip}" if skip else None
            if skip:
                rows.append({"role": case.role, "model": case.model, "model_digest": digest, "phase": "discovery",
                             "status": "not_applicable", "reason": skip})
                continue
            phases = [("baseline", index) for index in range(1, args.warm_runs + 1)] if case.model == "opencv" else [
                ("cold", 1), ("warmup", 1), *(("warm", index) for index in range(1, args.warm_runs + 1))
            ]
            for phase, repeat in phases:
                client.telemetry = None
                before = _snapshot(client, case.model, digest)
                if phase == "cold" and before["resident"] is not False:
                    rows.append({"role": case.role, "model": case.model, "model_digest": digest, "phase": phase,
                                 "repeat": repeat, "status": "not_applicable",
                                 "reason": "already_resident" if before["resident"] else "residency_unknown",
                                 "ollama_before": before})
                    continue
                work = root / f"{number}-{phase}-{repeat}"
                work.mkdir()
                row, review = _run_trial(case, client, fixture, args, video, work, phase, repeat, before, digest)
                if phase != "warmup":
                    if vision_digest:
                        row["pipeline_vision_digest"] = vision_digest
                    rows.append(row)
                    if args.review_pack and review:
                        code = fingerprint([run_id, number, phase, repeat])[:12]
                        reviews.append({"sample": code, "role": case.role, "scores": {}, "observations": "", **review})
                        review_key.append({"sample": code, "model": case.model, "digest": digest, "phase": row["phase"]})
                shutil.rmtree(work)

    configuration = {"preset": "fixed", "seed_requested": args.seed, "num_ctx_requested": args.num_ctx,
                     "timeout_seconds": args.timeout, "stage_budget_seconds": args.budget,
                     "chunk_chars": args.chunk_chars, "chunk_overlap_seconds": args.chunk_overlap_seconds,
                     "warm_runs_requested": args.warm_runs, "render_workers": args.render_workers,
                     "resource_report": args.resource_report,
                     "pipeline_vision_model": args.pipeline_vision_model, "cache": "disabled",
                     "profiles": {role: asdict(replace(profile, num_ctx=args.num_ctx, timeout=args.timeout,
                                                      seed=args.seed, keep_alive=args.keep_alive))
                                  for role, profile in INFERENCE_DEFAULTS.items()}}
    configuration["fingerprint"] = fingerprint(configuration)
    report = {"schema_version": 1, "run_id": run_id, "fixture_sha256": fixture.digest, "video_sha256": video_digest,
              "environment": {**_machine(), "ffmpeg": _ffmpeg_version(), "ollama_server_version": ollama_version,
                              "ollama_host_scope": "loopback" if urlsplit(environment_client.host).hostname
                              in ("localhost", "127.0.0.1", "::1") else "remote_or_unspecified"},
              "configuration": configuration,
              "summary": summarize(rows), "trials": rows}
    atomic_json(out / "benchmark.json", report)
    _write_csv(out / "benchmark.csv", rows)
    if args.review_pack:
        atomic_json(out / "blind-review.json", sorted(reviews, key=lambda item: item["sample"]))
        atomic_json(out / "blind-review-key.json", review_key)
    return out


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if any(role not in ROLES for role in args.roles):
        parser.error("--roles debe usar selector, editorial, vision o pipeline")
    models = [*args.models, *args.vision_models]
    if args.pipeline_vision_model:
        models.append(args.pipeline_vision_model)
    if any(not re.fullmatch(MODEL_PATTERN, name) or len(name) > 150 for name in models):
        parser.error("Indica nombres o etiquetas de modelos sin URLs ni credenciales")
    context_floor = max(profile.num_predict for profile in INFERENCE_DEFAULTS.values()) + TEMPLATE_MARGIN
    if (args.warm_runs < 3 or args.chunk_chars < 1000 or args.num_ctx <= context_floor
            or not 0 <= args.seed <= 2**31 - 1 or not math.isfinite(args.timeout) or args.timeout <= 0
            or not math.isfinite(args.budget) or args.budget <= 0):
        parser.error(f"Se requieren 3 repeticiones, bloques >=1000, contexto >{context_floor} y presupuestos y semilla válidos")
    try:
        result = run_benchmark(args)
    except KeyboardInterrupt:
        print("Benchmark cancelado.", file=sys.stderr)
        return 130
    except (ClipError, OSError, ValueError) as exc:
        print(f"Error en benchmark: {exc}", file=sys.stderr)
        return 1
    print(result)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
