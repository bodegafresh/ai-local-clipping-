"""Normalize kept spans in bounded passes, then mux a frame-accurate master."""

from __future__ import annotations

from fractions import Fraction
from pathlib import Path
import shutil
import subprocess
import tempfile

from ..checkpoints import atomic_json, file_hash, fingerprint, sync_directory
from ..media import encoder_options, probe_duration, resolve_encoder, run
from ..media_checkpoints import binary_identity
from ..schema import ClipError
from ..source_edit.analysis import probe_streams
from ..source_edit.render import _volume, check_dts
from ..source_edit.session import read_json


EFFECT_PROFILES = ("off", "subtle", "educational", "dynamic")


def effects_for(spans: list[dict], profile: str, options: dict) -> list[dict]:
    if profile not in EFFECT_PROFILES:
        raise ClipError("Perfil de efectos inválido.")
    for name, bounds in {"noise_reduction_db": (0, 12), "sharpen": (0, 0.35)}.items():
        value = options.get(name, 0)
        if type(value) not in (int, float) or not bounds[0] <= value <= bounds[1]:
            raise ClipError(f"Valor fuera de límites para {name}.")
    if set(options) - {"noise_reduction_db", "sharpen"}:
        raise ClipError("El manifiesto solicita un efecto desconocido.")
    if profile == "off":
        return []
    result = []
    for i, span in enumerate(spans):
        audio = span["audio_track"] is not None
        length = span["master_end"] - span["master_start"]
        settings = {}
        if audio and len(spans) > 1:
            settings["edge_fade_seconds"] = min(0.012, length / 4)
        if audio and profile in ("educational", "dynamic"):
            settings["compressor_ratio"] = 2 if profile == "educational" else 2.5
        if audio and options.get("noise_reduction_db", 0) > 0:
            settings["noise_reduction_db"] = options["noise_reduction_db"]
        if options.get("sharpen", 0) > 0:
            settings["sharpen"] = options["sharpen"]
        if settings:
            result.append({"span": i, "type": "bounded_postprocess", "start": span["master_start"],
                           "end": span["master_end"], "region": "full_frame" if "sharpen" in settings else None,
                           "origin": "authorized_profile", "evidence": "user_effect_profile",
                           "reason": "Continuidad acústica o nitidez autorizada, sin recorte ni sobreimpresión.",
                           "settings": settings})
    return result


def fit(spec: dict) -> str:
    w, h = spec["width"], spec["height"]
    return (f"scale=w='max(2,trunc(min({w},{h}*dar)/2)*2)':h='max(2,trunc(min({h},{w}/dar)/2)*2)'"
            f":flags=lanczos,setsar=1,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2:color=0x14181e")


def _segment(source: dict, span: dict, spec: dict, effects: dict, output: Path,
             encoder: str, device: Path | None) -> None:
    fps, rate = spec["fps"], spec["sample_rate"]
    duration = span["frames"] / fps
    offset = span["first_frame"]
    samples = round((offset + span["frames"]) * rate / fps) - round(offset * rate / fps)
    vfilter = ["setpts=PTS-STARTPTS", f"fps={fps}", fit(spec)]
    if "sharpen" in effects:
        vfilter.append(f"unsharp=5:5:{effects['sharpen']}:5:5:0")
    vfilter += [f"tpad=stop_mode=clone:stop_duration={2/fps:.8f}", f"trim=end_frame={span['frames']}",
                f"setpts=N/({fps}*TB)", "format=yuv420p" if device is None else "format=nv12,hwupload"]
    afilter = [f"aresample={rate}:async=1:first_pts=0", f"aformat=sample_rates={rate}:channel_layouts=stereo"]
    if "noise_reduction_db" in effects:
        afilter.append(f"afftdn=nr={effects['noise_reduction_db']}")
    if "compressor_ratio" in effects:
        afilter.append(f"acompressor=threshold=0.125:ratio={effects['compressor_ratio']}:attack=10:release=90")
    afilter += [f"apad=whole_len={samples}", f"atrim=end_sample={samples}"]
    fade = effects.get("edge_fade_seconds", 0)
    if fade:
        afilter += [f"afade=t=in:d={fade:.8f}", f"afade=t=out:st={duration-fade:.8f}:d={fade:.8f}"]
    cmd = ["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-y", "-filter_threads", "1"]
    if device:
        cmd += ["-vaapi_device", str(device)]
    cmd += ["-ss", f"{span['source_start']:.9f}", "-t", f"{span['source_end']-span['source_start']:.9f}",
            "-i", source["path"]]
    video_filter = ["-map", f"0:{source['streams'][0]['index']}", "-vf", ",".join(vfilter), "-an", "-map_metadata", "-1",
                    "-c:v", encoder, *encoder_options(encoder), "-bf", "0", "-threads:v", "2",
                    "-video_track_timescale", "90000", str(output.with_suffix(".mp4"))]
    track = span["audio_track"]
    if track is None:
        cmd += ["-f", "lavfi", "-i", f"anullsrc=r={rate}:cl=stereo"]
    run([*cmd, *video_filter, "-map", "1:a:0" if track is None else f"0:a:{track}", "-vn", "-af",
         ",".join(afilter), "-f", "s16le", str(output.with_suffix(".pcm"))], capture=True, description="montaje de tramo")
    stream = next(s for s in probe_streams(output.with_suffix(".mp4")) if s["codec_type"] == "video")
    if int(stream.get("nb_frames", 0)) != span["frames"] or output.with_suffix(".pcm").stat().st_size != samples * 4:
        raise ClipError("El tramo no produjo la cantidad de cuadros o muestras prevista.")


def _cached_span(source, row, spec, effects, output, encoder, device, checkpoint, ffmpeg) -> bool:
    if checkpoint is None:
        _segment(source, row, spec, effects, output, encoder, device)
        return False
    key = fingerprint({"renderer": 2, "ffmpeg": ffmpeg, "source_sha256": row["source_sha256"],
                       "range": [row["source_start"], row["source_end"]], "audio_track": row["audio_track"],
                       "frames": row["frames"], "spec": spec, "effects": effects,
                       "first_frame": row["first_frame"] % (2*spec["fps"]), "encoder": encoder, "device": str(device)})
    folder = checkpoint / key
    if folder.exists():
        try:
            hashes = read_json(folder / "hashes.json")
            if all(file_hash(folder / suffix) == hashes[suffix] for suffix in ("mp4", "pcm")):
                for suffix in ("mp4", "pcm"):
                    output.with_suffix(f".{suffix}").unlink(missing_ok=True)
                    output.with_suffix(f".{suffix}").hardlink_to(folder / suffix)
                return True
        except (OSError, ClipError, KeyError, TypeError):
            pass
        shutil.rmtree(folder)
    with tempfile.TemporaryDirectory(prefix=".span-", dir=checkpoint) as directory:
        stage = Path(directory)
        _segment(source, row, spec, effects, stage / "encoded", encoder, device)
        for suffix in ("mp4", "pcm"):
            (stage / f"encoded.{suffix}").rename(stage / suffix)
        atomic_json(stage / "hashes.json", {suffix: file_hash(stage / suffix) for suffix in ("mp4", "pcm")})
        stage.rename(folder)
        sync_directory(checkpoint)
    for suffix in ("mp4", "pcm"):
        output.with_suffix(f".{suffix}").unlink(missing_ok=True)
        output.with_suffix(f".{suffix}").hardlink_to(folder / suffix)
    return False


def render(plan: dict, effects: list[dict], stage: Path, *, acceleration: str,
           checkpoint: Path | None = None) -> tuple[str, list[str], int]:
    spec, spans = plan["output"], plan["spans"]
    duration = spans[-1]["master_end"]
    # Audio is spooled as PCM, one chunk at a time, before a single AAC encode.
    needed = 64 * 1024**2 + duration * (spec["sample_rate"] * 8 + max(400_000, spec["width"]*spec["height"]/2))
    if shutil.disk_usage(stage).free < needed:
        raise ClipError("Espacio insuficiente para el maestro y sus tramos temporales.")
    sources = {row["id"]: row for row in plan["sources"]}
    if any(sources[row["source_id"]]["streams"][0].get("color_transfer") in {"smpte2084", "arib-std-b67"}
           for row in spans):
        raise ClipError("Entrada HDR detectada. La conversión HDR a SDR requiere una política explícita.")
    settings = {effect["span"]: effect["settings"] for effect in effects}
    encoder, device = resolve_encoder() if acceleration == "auto" else ("libx264", None)
    warnings = []
    if acceleration == "auto" and not device:
        warnings.append("VA-API no disponible. Se utilizó libx264.")
    if checkpoint:
        checkpoint.mkdir(parents=True, exist_ok=True)
    ffmpeg = binary_identity("ffmpeg")
    hits = 0
    with tempfile.TemporaryDirectory(prefix="assemble-", dir=stage) as directory:
        scratch = Path(directory)
        for i, span in enumerate(spans):
            print(f"Montando tramo {i+1}/{len(spans)}", flush=True)
            target = scratch / f"{i:08d}"
            try:
                hits += _cached_span(sources[span["source_id"]], span, spec, settings.get(i, {}), target,
                                     encoder, device, checkpoint, ffmpeg)
            except ClipError:
                if not device:
                    raise
                # Mixing hardware and software codec headers in a stream-copy concat is unsafe.
                warnings.append("Falló VA-API. Se reconstruyeron todos los tramos en CPU.")
                hits = sum(_cached_span(sources[old["source_id"]], old, spec, settings.get(j, {}),
                                        scratch / f"{j:08d}", "libx264", None, checkpoint, ffmpeg)
                           for j, old in enumerate(spans[:i+1]))
                encoder, device = "libx264", None
        chapters = scratch / "video.ffconcat"
        # FFconcat uses microseconds. Round cumulative endpoints to avoid cumulative seam drift.
        chapters.write_text("ffconcat version 1.0\n" + "".join(
            f"file {i:08d}.mp4\nduration {(round(s['master_end']*1e6)-round(s['master_start']*1e6))/1e6:.6f}\n"
            for i, s in enumerate(spans)), encoding="utf-8")
        audio = scratch / "audio.pcm"
        with audio.open("wb") as writer:
            for i in range(len(spans)):
                piece = scratch / f"{i:08d}.pcm"
                with piece.open("rb") as reader:
                    shutil.copyfileobj(reader, writer)
                piece.unlink()
        run(["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-f", "concat", "-safe", "1", "-i", str(chapters),
             "-f", "s16le", "-ar", str(spec["sample_rate"]), "-ac", "2", "-i", str(audio),
             "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy", "-video_track_timescale", "90000", "-c:a", "aac",
             "-b:a", "192k", "-movflags", "+faststart", str(stage / "master.mp4")], capture=True,
            description="multiplexado del maestro")
    return encoder, warnings, hits


def _frame_luma(path: str, when: float, track: int, filter_spec: str) -> bytes:
    try:
        frame = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-ss", f"{when:.8f}", "-i", path,
                                "-map", f"0:{track}", "-an", "-frames:v", "1", "-filter_threads", "1", "-vf",
                                filter_spec+"scale=32:18,format=gray", "-f", "rawvideo", "-"],
                               check=True, capture_output=True, timeout=25).stdout
    except (subprocess.SubprocessError, OSError):
        return b""
    return frame if len(frame) == 576 else b""


def _sample_fidelity(path: Path, plan: dict) -> tuple[list[dict], list[str]]:
    spans, spec = plan["spans"], plan["output"]
    sources = {row["id"]: row for row in plan["sources"]}
    selected = sorted({round(i*(len(spans)-1)/11) for i in range(12)})
    rows, warnings = [], []
    for i in selected:
        row = spans[i]
        source = sources[row["source_id"]]
        duration = min(row["source_end"]-row["source_start"], row["master_end"]-row["master_start"])
        offset = duration / 2 if duration >= 3/spec["fps"] else 0
        original = _frame_luma(source["path"], row["source_start"]+offset, source["streams"][0]["index"], fit(spec)+",")
        result = _frame_luma(str(path), row["master_start"]+offset, 0, "")
        difference = sum(abs(a-b) for a, b in zip(original, result))/576 if original and result else None
        sampled = {"span": i, "visual_mean_absolute_error": difference}
        if difference is None or difference > 45:
            warnings.append(f"Tramo {i+1}: revisar correspondencia visual de la muestra.")
        if duration >= .25 and row["audio_track"] is not None:
            width = min(1.0, duration/2)
            try:
                original_db = _volume(Path(source["path"]), row["source_start"]+offset-width/2, width, row["audio_track"])
                master_db = _volume(path, row["master_start"]+offset-width/2, width, 0)
                sampled["source_dbfs"], sampled["master_dbfs"] = original_db, master_db
                if original_db > -40 and master_db < -55:
                    warnings.append(f"Tramo {i+1}: señal original ausente en la muestra del maestro.")
            except ClipError:
                warnings.append(f"Tramo {i+1}: no se pudo medir la fidelidad acústica de la muestra.")
        rows.append(sampled)
    return rows, warnings


def validate_master(path: Path, plan: dict) -> dict:
    spec, spans = plan["output"], plan["spans"]
    duration = spans[-1]["master_end"]
    video, audio = probe_streams(path)
    if ((video.get("width"), video.get("height")) != (spec["width"], spec["height"])
            or int(video.get("nb_frames", 0)) != sum(row["frames"] for row in spans)
            or audio.get("sample_rate") != str(spec["sample_rate"]) or audio.get("channels") != 2
            or abs(probe_duration(path)-duration) > max(1/spec["fps"], .03)):
        raise ClipError("El maestro no coincide con el plan de cuadros, audio o duración.")
    rate = spec["sample_rate"]
    tolerance = max(1 / spec["fps"], 1024 / rate)
    for stream in (video, audio):
        if (abs(float(stream.get("start_time", "0"))) > tolerance
                or abs(float(stream.get("duration", "0")) - duration) > tolerance):
            raise ClipError("Desfase audiovisual fuera de tolerancia.")
    timing = check_dts(path)
    video_base = Fraction(video["time_base"])
    packets = ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "packet=pts",
               "-of", "csv=p=0", str(path)]
    with subprocess.Popen(packets, stdout=subprocess.PIPE, text=True) as process:
        assert process.stdout is not None
        frames = 0
        try:
            for line in process.stdout:
                try:
                    pts = int(line.strip().split(",")[0])
                except ValueError as exc:
                    raise ClipError("Falta el tiempo de presentación de un cuadro.") from exc
                if abs(pts * video_base - Fraction(frames, spec["fps"])) > 2 * video_base:
                    raise ClipError("La presentación de un cuadro no coincide con la rejilla maestra.")
                frames += 1
            if process.wait() or frames != int(video["nb_frames"]):
                raise ClipError("No se pudo validar la rejilla de cuadros del maestro.")
        finally:
            if process.poll() is None:
                process.kill()
    run(["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-threads", "2", "-i", str(path), "-map", "0:v:0",
         "-map", "0:a:0", "-f", "null", "-"], capture=True, description="decodificación del maestro")
    samples, warnings = _sample_fidelity(path, plan)
    return {"status": "VALIDATED", "duration": duration, "frames": int(video["nb_frames"]), "dts": timing,
            "video_time_base": str(video_base), "audio_time_base": audio["time_base"], "frame_grid_verified": True,
            "audio_duration": float(audio["duration"]), "sync_tolerance_seconds": tolerance, "software_decode": True,
            "fidelity_samples": samples, "warnings": warnings}
