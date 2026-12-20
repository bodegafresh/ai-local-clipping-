"""Corroborate ASR with acoustics from the original audio streams."""

from __future__ import annotations

from bisect import bisect_right
from dataclasses import replace
from pathlib import Path
import re

from .checkpoints import Checkpoints
from .media import run
from .schema import Segment, Transcript

VALIDATION_VERSION = 3
MARKER = re.compile(r"silence_(start|end):\s*([\d.eE+-]+)")


def scan_silence(source: Path, track: int, duration: float, *, floor: int, minimum: float) -> list[tuple[float, float]]:
    command = ["ffmpeg", "-nostdin", "-hide_banner", "-nostats", "-i", str(source), "-map",
               f"0:a:{track}", "-af", f"silencedetect=n={floor}dB:d={minimum:.6f}", "-f", "null", "-"]
    result = run(command, capture=True, description=f"evidencia acústica de pista {track}")
    intervals = []
    start = None
    for event, value in MARKER.findall(result.stderr):
        when = min(duration, max(0.0, float(value)))
        if event == "start":
            start = when
        elif start is not None:
            if when > start:
                intervals.append((start, when))
            start = None
    if start is not None and duration > start:
        intervals.append((start, duration))
    return intervals


def track_evidence(
    source: Path, count: int, duration: float, cache: Checkpoints,
) -> tuple[int, list[list[tuple[float, float]]]]:
    key = {"video": cache.video_sha, "tracks": count, "duration": duration, "validation": VALIDATION_VERSION}
    raw = cache.get("acoustic_evidence", key)
    if raw is None:
        silences = [scan_silence(source, index, duration, floor=-55, minimum=.35) for index in range(count)]
        cache.put("acoustic_evidence", key, silences)
    else:
        silences = [[tuple(item) for item in track] for track in raw]
    # Prefer the first track with signal. In OBS an unused first track may be entirely silent.
    selected = next((i for i, track in enumerate(silences)
                     if duration - sum(end - start for start, end in track) > .5), 0)
    return selected, silences


def intersect_silences(tracks: list[list[tuple[float, float]]]) -> list[tuple[float, float]]:
    if not tracks:
        return []
    result = tracks[0]
    for track in tracks[1:]:
        overlap = []
        i = j = 0
        while i < len(result) and j < len(track):
            first, second = result[i], track[j]
            start, end = max(first[0], second[0]), min(first[1], second[1])
            if start < end:
                overlap.append((start, end))
            if first[1] < second[1]:
                i += 1
            else:
                j += 1
        result = overlap
    return result


def _in_silence(start: float, end: float, silences: list[tuple[float, float]], starts: list[float]) -> bool:
    length = end - start
    if length <= 0:
        return False
    # Allow small decoder/ASR boundary drift only at the edges of independently measured silence.
    index = bisect_right(starts, start + max(.035, length * .02)) - 1
    for left, right in silences[max(0, index - 1):index + 1]:
        if min(end, right + .035) - max(start, left - .035) >= .98 * length:
            return True
    return False


def validate_asr(transcript: Transcript, silences: list[tuple[float, float]]) -> tuple[Transcript, list[dict]]:
    kept: list[Segment] = []
    findings = []
    starts = [start for start, _ in silences]
    for index, segment in enumerate(transcript.segments):
        if segment.end <= segment.start:
            findings.append({"segment": index, "start": segment.start, "end": segment.end,
                             "action": "discard", "reason": "invalid_timing"})
            continue
        raw_words = segment.words
        silent_words = [word for word in raw_words if _in_silence(word.start, word.end, silences, starts)]
        silent = _in_silence(segment.start, segment.end, silences, starts)
        duration = segment.end - segment.start
        sparse = duration >= 30 and len(segment.text.split()) / duration < .75
        if sparse and not raw_words and any(
            min(segment.end, hi) - max(segment.start, lo) >= .85 * duration for lo, hi in silences
        ):
            findings.append({"segment": index, "start": segment.start, "end": segment.end,
                             "action": "discard", "reason": "sparse_coarse_timing_in_confirmed_silence"})
            continue
        if not silent and not silent_words:
            kept.append(segment)
            continue
        confirmed = [word for word in raw_words if word not in silent_words and word.end > word.start
                     and word.start >= segment.start - .05 and word.end <= segment.end + .05]
        tokens = re.findall(r"\w+", segment.text.casefold())
        confidence = segment.asr or {}
        reasons = ["measured_silence"]
        if len(tokens) >= 4 and len(set(tokens)) / len(tokens) <= .65:
            reasons.append("low_lexical_diversity")
        if any(tokens[i:i+2] == tokens[i+2:i+4] for i in range(len(tokens) - 3)):
            reasons.append("consecutive_repetition")
        if (confidence.get("no_speech_prob") or 0) > .6:
            reasons.append("high_no_speech_probability")
        if confidence.get("avg_logprob") is not None and confidence["avg_logprob"] < -1:
            reasons.append("low_log_probability")
        if (confidence.get("compression_ratio") or 0) > 2.4:
            reasons.append("high_compression_ratio")
        if any(word.probability is not None and word.probability < .25 for word in silent_words):
            reasons.append("low_word_probability")
        if confirmed and not silent:
            kept.append(replace(segment, start=confirmed[0].start, end=confirmed[-1].end,
                                text=" ".join(word.text for word in confirmed), words=confirmed))
        findings.append({"segment": index, "start": segment.start, "end": segment.end,
                         "action": "trim" if confirmed and not silent else "discard",
                         "discarded_words": len(silent_words), "evidence": reasons})
    return replace(transcript, segments=sorted(kept, key=lambda item: item.start)), findings
