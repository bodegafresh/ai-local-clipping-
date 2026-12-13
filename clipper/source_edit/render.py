"""Render a standalone video from kept source spans using FFmpeg."""

from __future__ import annotations

from fractions import Fraction
import math
from pathlib import Path
import tempfile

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
        try:
            run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", str(video),
                 "-map", "0:v:0", "-map", "0:a?", "-map_metadata", "-1", "-map_chapters", "-1",
                 "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", str(target)],
                capture=True, description="remultiplexación del video sin cortes")
            return "copy", None
        except ClipError:
            pass
    try:
        _encode_spans(video, target, timeline, encoder, device)
        return encoder, None
    except ClipError:
        if encoder == "libx264":
            raise
        _encode_spans(video, target, timeline, "libx264", None)
        return "libx264", "El encoder acelerado falló y se completó mediante CPU."


def validate_render(video: Path, source_streams: list[dict], timeline: Timeline) -> dict:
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
    if timeline.edited_duration != timeline.original_duration and any(
        not math.isfinite(value) or abs(value) > tolerance for value in (*skew, *audio_gap)
    ):
        raise ClipError("La diferencia de duración o inicio entre audio y video supera la tolerancia.")
    return {"status": "VALIDATED", "duration": duration, "expected_duration": timeline.edited_duration,
            "duration_tolerance": tolerance, "audio_end_offset": skew, "audio_start_offset": audio_gap,
            "video_dimensions": dimensions(rendered), "audio_tracks": audio_count}
