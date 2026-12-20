"""Source inventory, validated assembly and multi-source time mapping."""

from __future__ import annotations

from dataclasses import asdict, dataclass, replace
from fractions import Fraction
from math import isfinite
from pathlib import Path
import re

from ..checkpoints import file_hash, fingerprint
from ..media import probe_duration, run
from ..schema import ClipError, Segment, Transcript
from ..source_edit.analysis import probe_streams
from ..source_edit.plan import ACOUSTIC_TAG, Interval, Timeline

NAMED = re.compile(r"raw_(\d+)(?:_take_(\d+))?", re.I)
EXTENSIONS = {".mp4", ".mkv", ".mov", ".webm", ".avi", ".m4v", ".mts", ".m2ts", ".ts", ".mpg", ".mpeg"}


@dataclass(frozen=True)
class Source:
    id: str
    path: str
    sha256: str
    group: int
    take: int
    duration: float
    streams: list[dict]
    transcript: str | None = None
    protected: tuple[Interval, ...] = ()
    audio_track: int | None = None


def valid_intervals(rows: list, duration: float) -> tuple[Interval, ...]:
    try:
        spans = tuple(Interval(float(row[0]), float(row[1])) for row in rows)
    except (IndexError, ValueError, TypeError, KeyError) as exc:
        raise ClipError("Los intervalos protegidos deben ser pares [inicio, fin].") from exc
    if any(not 0 <= span.start < span.end <= duration for span in spans):
        raise ClipError("Intervalo protegido fuera de la grabación.")
    return spans


def candidates(inputs: list[Path], folder: Path | None, manifest: Path | None, config: dict) -> list[dict]:
    if sum((bool(inputs), folder is not None, manifest is not None)) != 1:
        raise ClipError("Indica una carpeta, una lista de archivos o un manifiesto.")
    if manifest:
        rows = config.get("sources")
        if not isinstance(rows, list) or not all(isinstance(row, dict) and isinstance(row.get("path"), str)
                                                and (row.get("transcript") is None or isinstance(row["transcript"], str))
                                                for row in rows):
            raise ClipError("El manifiesto requiere una lista sources con rutas locales.")
        return [{**row, "path": manifest.parent / row["path"], "group": row.get("group", i),
                 "transcript": manifest.parent / row["transcript"] if row.get("transcript") else None}
                for i, row in enumerate(rows, 1)]
    paths = folder.iterdir() if folder else inputs
    rows = []
    for path in paths:
        if folder and (not path.is_file() or path.suffix.lower() not in EXTENSIONS):
            continue
        match = NAMED.fullmatch(path.stem)
        if not match:
            if folder and not path.stem.lower().startswith("raw_"):
                continue
            raise ClipError(f"Nombre ambiguo: {path.name}. Usa raw_N o un manifiesto explícito.")
        rows.append({"path": path, "group": int(match[1]), "take": int(match[2] or 0)})
    return sorted(rows, key=lambda row: (row["group"], row["take"]))


def inventory(rows: list[dict], root: Path) -> list[Source]:
    if not rows:
        raise ClipError("No hay grabaciones enumeradas.")
    seen, paths, sources = set(), set(), []
    for row in rows:
        path = row["path"].expanduser().resolve()
        group, take = row["group"], row.get("take", 0)
        if type(group) is not int or type(take) is not int or group < 1 or take < 0:
            raise ClipError("Grupo y toma deben ser enteros válidos.")
        if (group, take) in seen or path in paths:
            raise ClipError(f"Grabación o número de toma duplicado: {group}/{take}.")
        if not path.is_file() or path.is_relative_to(root):
            raise ClipError(f"El original debe existir fuera del directorio de producción: {path}")
        if sources and sources[-1].group != group and any(source.group == group for source in sources):
            raise ClipError("Las alternativas de un grupo deben ser consecutivas en el manifiesto.")
        digest = file_hash(path)
        streams = probe_streams(path)
        video = next((stream for stream in streams if stream.get("codec_type") == "video"
                      and not stream.get("disposition", {}).get("attached_pic")), None)
        duration = probe_duration(path)
        if not video or not isfinite(duration) or duration <= 0 or any(
            not isinstance(video.get(field), int) or video[field] <= 0 for field in ("width", "height")
        ):
            raise ClipError(f"Fuente sin video utilizable: {path.name}")
        run(["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-i", str(path), "-map", f"0:{video['index']}",
             "-frames:v", "1", "-an", "-f", "null", "-"], capture=True, description="inspección de toma")
        # Include the chosen video stream first while keeping FFmpeg's physical stream indices.
        streams = [video, *[stream for stream in streams if stream is not video]]
        audio_tracks = sum(stream.get("codec_type") == "audio" for stream in streams)
        track = row.get("audio_track")
        if track is not None and (type(track) is not int or not 0 <= track < audio_tracks):
            raise ClipError(f"Pista de audio inválida en {path.name}.")
        sources.append(Source(f"s{group}t{take}-{digest[:12]}", str(path), digest, group, take, duration, streams,
                              str(row["transcript"].expanduser().resolve()) if row.get("transcript") else None,
                              valid_intervals(row.get("protected", []), duration), track))
        seen.add((group, take))
        paths.add(path)
    return sources


def output_spec(sources: list[Source], requested: dict) -> dict:
    video = sources[0].streams[0]
    try:
        rate = round(float(Fraction(video.get("avg_frame_rate", "30"))))
    except (ValueError, ZeroDivisionError):
        rate = 30
    result = {"width": requested.get("width", 1920), "height": requested.get("height", 1080),
              "fps": requested.get("fps", min(60, max(12, rate))), "sample_rate": 48000, "channels": 2}
    if any(type(result[key]) is not int or not 2 <= result[key] <= 7680 or result[key] % 2
           for key in ("height", "width")) or type(result["fps"]) is not int or not 1 <= result["fps"] <= 60:
        raise ClipError("La salida requiere dimensiones pares hasta 7680 y FPS entero entre 1 y 60.")
    return result


def assemble(chosen: list[Source], analyses: dict, spec: dict, chapters: dict, keep: set[str]) -> list[dict]:
    spans, elapsed, frames = [], 0.0, 0
    fps = spec["fps"]
    for source in chosen:
        analysis = analyses[source.id]
        plan = analysis["plan"]
        protected = source.protected + tuple(Interval(**row) for row in plan.get("speech_guards", []))
        # B10 may remove verified token intervals. Explicit protections always override it.
        cuts = [] if source.id in keep else [cut for cut in (Interval(**row) for row in plan["removed"])
                                              if not any(cut.overlaps(span) for span in source.protected)]
        for span in Timeline(source.duration, cuts).spans:
            elapsed += span.original_end - span.original_start
            end_frame = round(elapsed * fps)
            if end_frame <= frames:
                raise ClipError("Un intervalo conservado es menor que un cuadro. Aumenta FPS o conserva la toma completa.")
            spans.append({"source_id": source.id, "source_sha256": source.sha256, "group": source.group,
                          "take": source.take, "source_start": span.original_start, "source_end": span.original_end,
                          "master_start": frames / fps, "master_end": end_frame / fps, "first_frame": frames,
                          "frames": end_frame - frames, "audio_track": analysis["audio_track"],
                          "chapter": chapters.get(source.group, {}).get("role", "unclassified"),
                          "action": "KEEP", "origin": "human" if source.id in keep else "validated_source_editor",
                          "evidence": ["source_edit_plan", "source_sha256"],
                          "protected_intervals": [asdict(item) for item in protected
                                                  if item.overlaps(Interval(span.original_start, span.original_end))],
                          "transforms": ["aspect_fit", "cfr", "audio_resample"], "validation": "PLANNED"})
            frames = end_frame
    validate_timeline(spans, {source.id: source.duration for source in chosen}, fps)
    return spans


def validate_timeline(spans: list[dict], durations: dict, fps: int) -> None:
    if not spans or fps <= 0:
        raise ClipError("El montaje debe conservar al menos un cuadro.")
    previous, order, per_source = 0, [], {}
    for row in spans:
        sid = row["source_id"]
        start, end = row["source_start"], row["source_end"]
        if (sid not in durations or not 0 <= start < end <= durations[sid] + 1e-6
                or start < per_source.get(sid, 0) or row["frames"] <= 0 or row["first_frame"] != previous
                or row["master_start"] != previous / fps
                or abs((end - start) - row["frames"] / fps) > 1 / fps + 1e-6):
            raise ClipError("Plan de montaje discontinuo o fuera de límites.")
        previous += row["frames"]
        if row["master_end"] != previous / fps:
            raise ClipError("El tiempo maestro no coincide con la rejilla de cuadros.")
        if not order or order[-1] != sid:
            order.append(sid)
        per_source[sid] = end
    if order != list(durations):
        raise ClipError("El montaje cambia el orden o elimina una toma seleccionada.")


def translate(when: float, row: dict, domain: str, target: str) -> float:
    offset = when - row[f"{domain}_start"]
    return min(row[f"{target}_end"], row[f"{target}_start"] + offset)


def master_to_sources(spans: list[dict], start: float, end: float) -> list[dict]:
    fragments = []
    for row in spans:
        lo, hi = max(start, row["master_start"]), min(end, row["master_end"])
        if lo < hi:
            fragments.append({"source_id": row["source_id"], "source_sha256": row["source_sha256"],
                              "start": translate(lo, row, "master", "source"),
                              "end": row["source_end"] if hi == row["master_end"] else translate(hi, row, "master", "source"),
                              "master_start": lo, "master_end": hi})
    return fragments


def source_to_master(spans: list[dict], source_id: str, when: float) -> list[float]:
    return [translate(when, row, "source", "master") for row in spans if row["source_id"] == source_id
            and row["source_start"] <= when < row["source_end"]]


def master_transcript(spans: list[dict], analyses: dict, language: str | None) -> tuple[Transcript, list[dict]]:
    segments, provenance = [], []
    for row in spans:
        lo, hi = row["source_start"], row["source_end"]
        for index, segment in enumerate(analyses[row["source_id"]]["transcript"].segments):
            start, end = max(lo, segment.start), min(hi, segment.end)
            if start >= end:
                continue
            words = [replace(word, start=translate(word.start, row, "source", "master"),
                             end=translate(word.end, row, "source", "master"))
                     for word in segment.words if word.start >= start - 1e-7 and word.end <= end + 1e-7]
            words = [word for word in words if word.end > word.start]
            text = ACOUSTIC_TAG.sub("", segment.text) if start == segment.start and end == segment.end else (
                " ".join(word.text for word in words))
            mapped_start = translate(start, row, "source", "master")
            mapped_end = translate(end, row, "source", "master")
            if text.strip() and round(mapped_end, 3) > round(mapped_start, 3):
                segments.append(Segment(mapped_start, mapped_end, text, words))
                provenance.append({"source_id": row["source_id"], "source_segment": index,
                                   "master_segment": len(segments) - 1, "source_start": start, "source_end": end})
    return Transcript(segments, language, spans[-1]["master_end"]), provenance


def source_key(source: Source, options: dict) -> str:
    return fingerprint({"sha256": source.sha256, "transcription": options,
                        "import": file_hash(Path(source.transcript)) if source.transcript else None})
