from __future__ import annotations

import math
import os
from pathlib import Path
import shutil
from typing import Any

from .audio_enrich import AudioEnrichment
from .checkpoints import file_hash, sync_directory
from .media import find_sfx_dir, probe_duration, probe_video_dimensions
from .schema import ClipError, Transcript

MEDIA_EXTENSIONS = ("mp4", "srt", "ass")
EXPORT_EXTENSIONS = ("txt", "json")


def binary_identity(binary: str) -> tuple[str, int, int] | None:
    name = shutil.which(binary)
    if not name:
        return None
    path = Path(name).resolve()
    stat = path.stat()
    return str(path), stat.st_size, stat.st_mtime_ns


def sfx_identity() -> dict[str, str]:
    path = find_sfx_dir()
    if path is None:
        return {}
    return {file.name: file_hash(file) for file in path.glob("*.wav") if file.is_file()}


def validated_transcript(
    payload: dict[str, Any], duration: float, *, legacy_import: bool = False,
) -> Transcript:
    try:
        # Check source timestamp types before the legacy decoder can supply its
        # permissive zero default. Overlapping Whisper segments are supported.
        segments = payload.get("segmentos", payload.get("segments"))
        for segment in segments:
            items = [segment, *segment.get("palabras", segment.get("words", []))]
            last = -math.inf
            for item in items:
                start = float(item.get("inicio", item.get("start")))
                end = float(item.get("fin", item.get("end")))
                if not (math.isfinite(start) and math.isfinite(end) and 0 <= start <= end <= duration + 0.5):
                    raise ValueError("timestamps fuera de la fuente")
                if item is not segment:
                    if start < last:
                        raise ValueError("palabras fuera de orden")
                    last = start
        transcript = Transcript.from_dict(payload)
        stored_duration = payload.get("duracion_segundos", payload.get("duration"))
        if stored_duration is not None:
            declared = float(stored_duration)
            last_segment = max(segment.end for segment in transcript.segments)
            speech_only = legacy_import and abs(declared - last_segment) <= 0.5 and declared <= duration
            if not math.isfinite(declared) or declared <= 0 or (abs(declared - duration) > 0.5 and not speech_only):
                raise ValueError("duración incompatible con la fuente")
        if transcript.language is not None and not isinstance(transcript.language, str):
            raise ValueError("idioma inválido")
        if any(a.start > b.start for a, b in zip(transcript.segments, transcript.segments[1:])):
            raise ValueError("segmentos fuera de orden")
        transcript.duration = duration
        return transcript
    except (AttributeError, ValueError, TypeError, OverflowError) as exc:
        raise ClipError(f"Transcripción incompatible: {exc}") from exc


def restore_enrichment(payload: dict[str, Any], duration: float) -> AudioEnrichment:
    transcript = validated_transcript(payload["transcript"], duration)
    peaks = {int(index): float(value) for index, value in payload["peaks"].items()}
    events = {int(index): tags for index, tags in payload["events"].items()}
    if set(peaks) != set(range(len(transcript.segments))) or any(
        not math.isfinite(value) or not 0 <= value <= duration + 0.5 for value in peaks.values()
    ) or not events.keys() <= peaks.keys() or any(
        not isinstance(tags, list) or any(not isinstance(tag, str) for tag in tags) for tags in events.values()
    ):
        raise ValueError("Enriquecimiento acústico incompleto")
    return AudioEnrichment(transcript, peaks, events)


def render_manifest(staging: Path, index: int, expected_duration: float) -> dict[str, str]:
    stem = f"clip_{index:02d}"
    video = staging / f"{stem}.mp4"
    probe_video_dimensions(video)
    actual = probe_duration(video)
    if not math.isfinite(actual) or actual <= 0 or abs(actual - expected_duration) > 0.75:
        raise ClipError(f"Duración del MP4 inválida para {stem}: {actual:.3f}s")
    hashes = {}
    for ext in (*MEDIA_EXTENSIONS, *EXPORT_EXTENSIONS):
        path = staging / f"{stem}.{ext}"
        if not path.is_file() or (ext != "srt" and not path.stat().st_size):
            raise ClipError(f"Falta un archivo válido en la salida: {path.name}")
        with path.open("rb") as handle:
            os.fsync(handle.fileno())
        hashes[ext] = file_hash(path)
    return hashes


def publish_clip(staging: Path, destination: Path, index: int) -> None:
    for ext in (*MEDIA_EXTENSIONS, *EXPORT_EXTENSIONS):
        name = f"clip_{index:02d}.{ext}"
        os.replace(staging / name, destination / name)
    sync_directory(destination)


def valid_files(destination: Path, index: int, hashes: dict[str, str], extensions: tuple[str, ...]) -> bool:
    try:
        return all(file_hash(destination / f"clip_{index:02d}.{ext}") == hashes[ext] for ext in extensions)
    except (OSError, KeyError, TypeError):
        return False
