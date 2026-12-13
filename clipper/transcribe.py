from __future__ import annotations

from inspect import signature
import json
import math
from pathlib import Path
from typing import Any

from .audio_enrich import read_pcm_wav
from .media import require_binary, run
from .schema import ClipError, Segment, Transcript, Word

class NoSpeechError(ClipError):
    pass


DEFAULT_WHISPER_PROMPT = (
    "Transcripción en español de Chile sobre desarrollo de software, Linux, Fedora, "
    "Python, C++, FFmpeg, UDP, WebSockets, GitHub, APIs, Whisper y Ollama."
)


def transcribe_audio(
    audio: Path,
    workdir: Path,
    *,
    model_name: str,
    language: str | None,
    device: str | None,
    backend: str = "auto",
    whisper_prompt: str = DEFAULT_WHISPER_PROMPT,
) -> Transcript:
    if backend in {"auto", "faster"}:
        transcript = _transcribe_faster_whisper(audio, model_name, language, device, whisper_prompt)
        if transcript:
            return transcript
        if backend == "faster":
            raise ClipError("faster-whisper no está instalado (pip install faster-whisper)")
    if backend in {"auto", "openai"}:
        transcript = _transcribe_openai_whisper(audio, model_name, language, device, whisper_prompt)
        if transcript:
            return transcript
        if backend == "openai":
            raise ClipError("openai-whisper no está instalado (pip install openai-whisper)")
    if backend == "cli":
        return _transcribe_whisper_cli(audio, workdir, model_name, language, whisper_prompt)
    if backend == "auto":
        raise ClipError(
            "No hay ningún backend de Whisper instalado. Ejecuta: "
            "python3 -m pip install openai-whisper (o instala el paquete con 'python3 -m pip install -e .')"
        )
    raise ClipError(f"Backend de Whisper desconocido: {backend}")


def _anti_hallucination_options(transcribe) -> dict:
    available = signature(transcribe).parameters
    return {name: value for name, value in {
        "condition_on_previous_text": False, "hallucination_silence_threshold": 2.0,
    }.items() if name in available}


def _metric(value: Any) -> float | None:
    return float(value) if isinstance(value, (int, float)) and math.isfinite(value) else None


def _transcribe_openai_whisper(
    audio: Path,
    model_name: str,
    language: str | None,
    device: str | None,
    prompt: str,
) -> Transcript | None:
    try:
        import whisper
    except ImportError:
        return None
    try:
        model = whisper.load_model(model_name, device=device) if device else whisper.load_model(model_name)
        result = model.transcribe(
            str(audio),
            language=language,
            word_timestamps=True,
            verbose=False,
            initial_prompt=prompt,
            **_anti_hallucination_options(model.transcribe),
        )
    except Exception as exc:
        raise ClipError(f"Error al transcribir con openai-whisper: {exc}") from exc
    return _build_transcript(result.get("segments", []), result.get("language", language))


def _transcribe_faster_whisper(
    audio: Path,
    model_name: str,
    language: str | None,
    device: str | None,
    prompt: str = DEFAULT_WHISPER_PROMPT,
) -> Transcript | None:
    try:
        from faster_whisper import WhisperModel
    except ImportError:
        return None
    try:
        compute_type = "float16" if device == "cuda" else "int8"
        model = WhisperModel(model_name, device=device or "cpu", compute_type=compute_type)
        sample_rate, samples = read_pcm_wav(audio)
        if sample_rate != 16000:
            raise ClipError("faster-whisper requiere el WAV preparado a 16000 Hz.")
        segments, info = model.transcribe(
            samples,
            language=language,
            word_timestamps=True,
            beam_size=1,
            vad_filter=True,
            vad_parameters=dict(min_silence_duration_ms=750, speech_pad_ms=250),
            initial_prompt=prompt,
            **_anti_hallucination_options(model.transcribe),
        )
        raw_segments = [
            {
                "start": segment.start,
                "end": segment.end,
                "text": segment.text,
                "no_speech_prob": getattr(segment, "no_speech_prob", None),
                "avg_logprob": getattr(segment, "avg_logprob", None),
                "compression_ratio": getattr(segment, "compression_ratio", None),
                "words": [
                    {"start": word.start, "end": word.end, "word": word.word,
                     "probability": getattr(word, "probability", None)}
                    for word in (segment.words or [])
                ],
            }
            for segment in segments
        ]
        return _build_transcript(raw_segments, info.language or language)
    except NoSpeechError:
        raise
    except Exception as exc:
        raise ClipError(f"Error al transcribir con faster-whisper: {exc}") from exc


def _transcribe_whisper_cli(
    audio: Path,
    workdir: Path,
    model_name: str,
    language: str | None,
    prompt: str,
) -> Transcript:
    require_binary("whisper")
    output_json = workdir / f"{audio.stem}.json"
    output_json.unlink(missing_ok=True)
    command = [
        "whisper",
        str(audio),
        "--model",
        model_name,
        "--word_timestamps",
        "True",
        "--condition_on_previous_text",
        "False",
        "--output_format",
        "json",
        "--output_dir",
        str(workdir),
    ]
    if language:
        command += ["--language", language]
    command += ["--initial_prompt", prompt]
    run(command, description="Whisper CLI")
    if not output_json.exists():
        raise ClipError(f"Whisper no generó {output_json}")
    try:
        data = json.loads(output_json.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ClipError(f"JSON de Whisper inválido: {exc}") from exc
    return _build_transcript(data.get("segments", []), data.get("language", language))


def _build_transcript(raw_segments: list[dict[str, Any]], language: str | None) -> Transcript:
    segments: list[Segment] = []
    for raw in raw_segments:
        words: list[Word] = []
        for raw_word in raw.get("words") or []:
            text = str(raw_word.get("word", raw_word.get("text", ""))).strip()
            if not text:
                continue
            start = float(raw_word.get("start", 0.0))
            end = float(raw_word.get("end", start + 0.2))
            words.append(Word(start=start, end=end, text=text, probability=_metric(raw_word.get("probability"))))
        text = str(raw.get("text", "")).strip()
        if not text and words:
            text = " ".join(word.text for word in words)
        start = float(raw.get("start", words[0].start if words else 0.0))
        end = float(raw.get("end", words[-1].end if words else start + 0.1))
        if text:
            metrics = {name: value for name in ("no_speech_prob", "avg_logprob", "compression_ratio")
                       if (value := _metric(raw.get(name))) is not None}
            segments.append(Segment(start=start, end=end, text=text, words=words, asr=metrics or None))
    if not segments:
        raise NoSpeechError("Whisper no devolvió ningún segmento con texto")
    return Transcript(segments=segments, language=language, duration=segments[-1].end)
