"""Validación opt-in con medios y Ollama locales. Ejecutar desde la raíz del repo."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import subprocess
import sys
from tempfile import mkdtemp


def _timestamp(value: str) -> float:
    hours, minutes, seconds, millis = map(int, re.split(r"[:,]", value))
    return hours * 3600 + minutes * 60 + seconds + millis / 1000


def check_exports(output: Path, render: Path | None, limit: int) -> int:
    report = json.loads(output.with_suffix(".run.json").read_bytes())
    if report["exit_code"] != 0 or report["status"] not in ("complete", "degraded"):
        raise ValueError(f"Estado de corrida inválido: {report['status']}")
    for request in report["requests"]:
        if request["options"] is None:
            continue
        if not 1 <= request["options"]["num_predict"] <= 4096:
            raise ValueError("Se registró una petición fuera del límite de generación")
    data = json.loads(output.read_bytes())
    clips = data["clips"]
    if not 0 < len(clips) <= limit:
        raise ValueError("Cantidad de clips fuera de los límites solicitados")
    if render is None:
        return len(clips)
    for index, clip in enumerate(clips, 1):
        stem = render / f"clip_{index:02d}"
        for ext in (".mp4", ".srt", ".ass", ".txt", ".json"):
            if not stem.with_suffix(ext).is_file():
                raise ValueError(f"Falta {stem.name}{ext}")
        probe = subprocess.run([
            "ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json",
            str(stem.with_suffix(".mp4")),
        ], check=True, capture_output=True, text=True, timeout=15)
        media = json.loads(probe.stdout)
        streams = {item["codec_type"]: item for item in media["streams"]}
        expected = clip["fin"] - clip["inicio"]
        if abs(float(media["format"]["duration"]) - expected) > .75:
            raise ValueError(f"Duración inesperada en {stem.name}")
        if any(kind not in streams for kind in ("video", "audio")):
            raise ValueError(f"Falta un stream de video o audio en {stem.name}")
        for key in ("start_time", "duration"):
            if abs(float(streams["video"][key]) - float(streams["audio"][key])) > .25:
                raise ValueError(f"Diferencia A/V excesiva en {key} de {stem.name}")
        if streams["video"]["height"] <= streams["video"]["width"]:
            raise ValueError(f"El MP4 no es vertical en {stem.name}")
        cues = re.findall(r"(\d\d:\d\d:\d\d,\d{3}) --> (\d\d:\d\d:\d\d,\d{3})",
                          stem.with_suffix(".srt").read_text(encoding="utf-8"))
        if not cues or any(not 0 <= _timestamp(start) <= _timestamp(end) <= expected + .05 for start, end in cues):
            raise ValueError(f"Subtítulos ausentes o fuera del rango en {stem.name}")
        if "[Events]" not in stem.with_suffix(".ass").read_text(encoding="utf-8"):
            raise ValueError(f"ASS incompleto en {stem.name}")
        if not stem.with_suffix(".txt").read_text(encoding="utf-8").strip():
            raise ValueError(f"TXT vacío en {stem.name}")
        metadata = json.loads(stem.with_suffix(".json").read_bytes())
        if metadata["publicacion"] != clip["publicacion"]:
            raise ValueError(f"Publicación inconsistente en {stem.name}")
    return len(clips)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="Video local")
    parser.add_argument("--transcript", type=Path, help="Transcripción existente; si se omite se usa Whisper")
    parser.add_argument("--workspace", required=True, type=Path, help="Directorio padre para una corrida privada")
    parser.add_argument("--resume-run", type=Path, help="Repite una corrida en su mismo directorio")
    parser.add_argument("--mode", choices=("selection", "education", "gaming"), default="selection")
    parser.add_argument("--model", default="qwen2.5:7b")
    parser.add_argument("--vision-model")
    parser.add_argument("--clips", type=int, choices=(1, 2, 3, 4), default=4)
    parser.add_argument("--selection-budget", type=float, default=360)
    args = parser.parse_args()
    if not args.source.is_file() or (args.transcript is not None and not args.transcript.is_file()):
        parser.error("Se requieren archivos locales existentes")
    if args.resume_run:
        root = args.resume_run.resolve()
        if not root.is_dir() or root.parent != args.workspace.resolve() or not root.name.startswith("validation-"):
            parser.error("--resume-run debe apuntar a una corrida de este workspace")
    else:
        args.workspace.mkdir(parents=True, exist_ok=True)
        root = Path(mkdtemp(prefix="validation-", dir=args.workspace)).resolve()
    print(root, flush=True)
    output = root / "clips.json"
    command = [
        sys.executable, "-m", "clipper", str(args.source.resolve()), "--ollama-host", "http://127.0.0.1:11434",
        "--ollama-model", args.model, "--editorial-model", args.model, "--clips", str(args.clips),
        "--selection-budget", str(args.selection_budget),
        "--style", "gaming" if args.mode == "gaming" else "educar",
        "--render-workers", "1", "--resource-report", "--resume", "--cache-dir", str(root / "cache"),
        "-o", str(output),
    ]
    if args.transcript:
        command += ["--transcript", str(args.transcript.resolve())]
    if args.vision_model:
        command += ["--vision", "--vision-model", args.vision_model]
    else:
        command += ["--no-vision"]
    render = None
    if args.mode != "selection":
        render = root / "render"
        command += ["--render-dir", str(render)]
    try:
        code = subprocess.run(command, check=False).returncode
        if code:
            return 130 if code == -2 else code
        count = check_exports(output, render, args.clips)
    except KeyboardInterrupt:
        return 130
    except (ValueError, KeyError, OSError, subprocess.SubprocessError) as exc:
        print(f"Validación fallida: {exc}", file=sys.stderr)
        return 1
    print(f"Validación estructural aprobada: {count} clip(s). Informe: {output.with_suffix('.run.json')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
