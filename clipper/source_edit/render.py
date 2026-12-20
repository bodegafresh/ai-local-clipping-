"""Render a standalone video from kept source spans using FFmpeg."""

from __future__ import annotations

from fractions import Fraction
import math
import re
import shutil
import subprocess
from pathlib import Path
import tempfile

import numpy as np

from ..checkpoints import file_hash
from ..media import encoder_options, probe_duration, run, video_hw_filter
from ..schema import ClipError
from .analysis import probe_streams
from .plan import Timeline


def _encode_spans(
    video: Path, target: Path, timeline: Timeline, encoder: str, device: Path | None
) -> None:
    with tempfile.TemporaryDirectory(prefix=".segments-", dir=target.parent) as directory:
        folder = Path(directory)
        concat = []
        pixel_format = "yuv420p" if _even_dimensions(video) else "yuv444p"
        for number, span in enumerate(timeline.spans):
            piece = folder / f"{number:06d}.mov"
            length = span.original_end - span.original_start
            command = ["ffmpeg", "-nostdin", "-v", "error", "-y"]
            if encoder == "h264_vaapi" and device is not None:
                command += ["-vaapi_device", str(device)]
            command += ["-ss", f"{span.original_start:.6f}", "-i", str(video), "-t", f"{length:.6f}",
                        "-map", "0:v:0", "-map", "0:a?", "-map_metadata", "-1", "-map_chapters", "-1",
                        "-fps_mode", "vfr", "-threads", "2"]
            hardware = video_hw_filter(encoder)
            if hardware:
                command += ["-vf", hardware.lstrip(",")]
            command += encoder_options(encoder)
            if not hardware:
                command += ["-pix_fmt", pixel_format]
            command += ["-c:a", "pcm_s16le", str(piece)]
            run(command, capture=True, description=f"render de tramo {number + 1}")
            concat.append(f"file '{piece.name}'\nduration {length:.6f}")
        listing = folder / "parts.txt"
        listing.write_text("\n".join(concat) + "\n", encoding="utf-8")
        run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "concat", "-safe", "1", "-i", str(listing),
             "-map", "0:v:0", "-map", "0:a?", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
             "-movflags", "+faststart", str(target)], capture=True, description="unión de tramos")


def _even_dimensions(video: Path) -> bool:
    stream = next(item for item in probe_streams(video) if item["codec_type"] == "video")
    return stream["width"] % 2 == 0 and stream["height"] % 2 == 0


def render_edited(
    video: Path, target: Path, timeline: Timeline, encoder: str, device: Path | None
) -> tuple[str, str | None]:
    if timeline.edited_duration == timeline.original_duration:
        shutil.copyfile(video, target)
        return "copy_exact", None
    try:
        _encode_spans(video, target, timeline, encoder, device)
        return encoder, None
    except ClipError:
        if encoder == "libx264":
            raise
        _encode_spans(video, target, timeline, "libx264", None)
        return "libx264", "El encoder acelerado falló y se completó mediante CPU."


def validate_render(
    video: Path, source_streams: list[dict], timeline: Timeline, *,
    original: Path, original_sha256: str, level: str,
) -> dict:
    no_changes = timeline.edited_duration == timeline.original_duration
    identical = no_changes and file_hash(video) == original_sha256
    if no_changes and not identical:
        raise ClipError("La copia sin cortes difiere del archivo original.")
    streams = probe_streams(video)
    source_video = next(item for item in source_streams if item["codec_type"] == "video")
    rendered = next((item for item in streams if item["codec_type"] == "video"), None)
    audio = [item for item in streams if item["codec_type"] == "audio"]
    audio_count = sum(item["codec_type"] == "audio" for item in source_streams)
    if rendered is None or len(audio) != audio_count:
        raise ClipError("El video depurado perdió pistas audiovisuales.")
    fps = Fraction(rendered.get("avg_frame_rate", "0/1")) if rendered.get("avg_frame_rate") != "0/0" else 0
    tolerance = max(0.12, min(0.5, 2 / float(fps))) if fps else 0.25
    duration = probe_duration(video)
    if not math.isfinite(duration) or abs(duration - timeline.edited_duration) > tolerance:
        raise ClipError("La duración del render no coincide con el mapa temporal.")
    # ffprobe reports coded dimensions with rotation as display metadata.
    def dimensions(stream: dict) -> tuple[int, int]:
        width, height = stream["width"], stream["height"]
        rotation = next((item["rotation"] for item in stream.get("side_data_list", []) if "rotation" in item), 0)
        return (height, width) if abs(rotation) % 180 == 90 else (width, height)

    if dimensions(rendered) != dimensions(source_video):
        raise ClipError("El render cambió las dimensiones de la fuente.")
    skew = []
    audio_gap = []
    video_end = float(rendered.get("start_time", 0)) + float(rendered.get("duration", duration))
    for stream in audio:
        audio_start = float(stream.get("start_time", 0))
        audio_end = audio_start + float(stream.get("duration", duration))
        skew.append(audio_end - video_end)
        audio_gap.append(audio_start - float(rendered.get("start_time", 0)))
    if not no_changes and any(
        not math.isfinite(value) or abs(value) > tolerance for value in (*skew, *audio_gap)
    ):
        raise ClipError("La diferencia de duración o inicio entre audio y video supera la tolerancia.")
    if not no_changes and any(item["codec_type"] not in {"video", "audio"} for item in streams):
        raise ClipError("El render con cortes contiene pistas no previstas.")
    samples = [] if identical else compare_signal(original, video, timeline, audio_count, complete=level == "full")
    clock = None
    visual_samples = []
    if level == "full":
        run(["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-hwaccel", "none", "-i", str(video),
             "-map", "0:v:0", "-map", "0:a?", "-f", "null", "-"],
            capture=True, description="decodificación audiovisual por software")
        clock = check_dts(video)
        if not identical:
            visual_samples = compare_visual(original, video, timeline)
        for position in (duration / 4, duration / 2, duration * .9):
            frame = run(["ffmpeg", "-nostdin", "-v", "error", "-hwaccel", "none", "-ss", f"{position:.6f}",
                         "-i", str(video), "-map", "0:v:0", "-frames:v", "1", "-f", "framehash", "-"],
                        capture=True, description="búsqueda temporal").stdout
            if not any(line.startswith("0,") for line in frame.splitlines()):
                raise ClipError(f"No se obtuvo una imagen en la búsqueda temporal {position:.3f} s.")
    return {"status": "VALIDATED", "mode": level, "duration": duration, "expected_duration": timeline.edited_duration,
            "duration_tolerance": tolerance, "audio_end_offset": skew, "audio_start_offset": audio_gap,
            "video_dimensions": dimensions(rendered), "audio_tracks": audio_count,
            "exact_copy": identical, "audio_samples": samples, "visual_samples": visual_samples, "dts_by_stream": clock,
            "software_decode": "passed" if level == "full" else "not_requested",
            "streams": [{key: item[key] for key in ("index", "codec_type", "codec_name", "width", "height",
                                                      "time_base", "start_time", "duration", "avg_frame_rate",
                                                      "sample_rate", "channels") if key in item} for item in streams]}


def _volume(file: Path, start: float, length: float, track: int) -> float:
    result = run(["ffmpeg", "-nostdin", "-hide_banner", "-nostats", "-ss", f"{start:.6f}", "-i", str(file),
                  "-t", f"{length:.6f}", "-map", f"0:a:{track}", "-af", "volumedetect", "-f", "null", "-"],
                 capture=True, description="comparación acústica")
    match = re.search(r"mean_volume:\s*(-?[\d.]+) dB", result.stderr)
    if not match:
        raise ClipError(f"No se pudo medir la señal de la pista {track}.")
    return float(match[1])


def compare_signal(original: Path, edited: Path, timeline: Timeline, tracks: int, *, complete: bool) -> list[dict]:
    spans = timeline.spans
    if not complete and len(spans) > 6:
        spans = [spans[round(i * (len(spans) - 1) / 5)] for i in range(6)]
    measurements = []
    for span in spans:
        duration = span.original_end - span.original_start
        length = min(2.0, duration * .6)
        offsets = [(duration - length) / 2] if not complete else sorted({.08 * duration, (duration-length) / 2,
                                                                          .92 * duration - length})
        for offset in offsets:
            for track in range(tracks):
                before = _volume(original, span.original_start + offset, length, track)
                after = _volume(edited, span.edited_start + offset, length, track)
                if before >= -50 and after < before - 12:
                    raise ClipError(f"Se perdió señal en la pista {track} cerca de {span.original_start + offset:.2f} s.")
                measurements.append({"track": track, "original_start": span.original_start + offset,
                                     "edited_start": span.edited_start + offset, "duration": length,
                                     "original_dbfs": before, "edited_dbfs": after})
    return measurements


def compare_visual(original: Path, edited: Path, timeline: Timeline) -> list[dict]:
    def frame(path: Path, at: float) -> np.ndarray:
        command = ["ffmpeg", "-nostdin", "-v", "error", "-hwaccel", "none", "-ss", f"{at:.6f}",
                   "-i", str(path), "-map", "0:v:0", "-frames:v", "1", "-vf", "scale=96:54",
                   "-threads", "1", "-pix_fmt", "gray", "-f", "rawvideo", "-"]
        result = subprocess.run(command, capture_output=True)
        if result.returncode or len(result.stdout) != 96 * 54:
            raise ClipError(f"No se pudo comparar un cuadro cerca de {at:.3f} s.")
        return np.frombuffer(result.stdout, dtype=np.uint8).astype(np.int16)

    comparisons = []
    for span in timeline.spans:
        midpoint = (span.original_end - span.original_start) / 2
        source_at, target_at = span.original_start + midpoint, span.edited_start + midpoint
        delta = float(np.abs(frame(original, source_at) - frame(edited, target_at)).mean())
        if delta > 32:
            raise ClipError(f"Gran diferencia visual en el tramo original cerca de {source_at:.2f} s.")
        comparisons.append({"original_time": source_at, "edited_time": target_at, "mean_luma_delta": delta})
    return comparisons


def check_dts(video: Path) -> dict:
    command = ["ffprobe", "-v", "error", "-show_entries", "packet=stream_index,dts",
               "-of", "csv=p=0", str(video)]
    last: dict[int, int] = {}
    counts: dict[int, int] = {}
    with subprocess.Popen(command, stdout=subprocess.PIPE, text=True) as process:
        try:
            assert process.stdout is not None
            for line in process.stdout:
                fields = line.strip().split(",")
                if len(fields) < 2 or not fields[0].isdigit() or fields[1] == "N/A":
                    continue
                index, timestamp = int(fields[0]), int(fields[1])
                if index in last and timestamp < last[index]:
                    raise ClipError(f"DTS retrocede en la pista {index}.")
                last[index] = timestamp
                counts[index] = counts.get(index, 0) + 1
            if process.wait() or not counts:
                raise ClipError("No fue posible inspeccionar los DTS.")
        finally:
            if process.poll() is None:
                process.kill()
    return counts
