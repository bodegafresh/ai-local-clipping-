"""Deterministic edit decisions and mapping between audiovisual timelines."""

from __future__ import annotations

from bisect import bisect_right
from dataclasses import asdict, dataclass, replace
import math
import re
from typing import Any

from ..audio_enrich import AudioEnrichment
from ..schema import ClipError, Segment, Transcript, Word

SCHEMA_VERSION = 1
MIN_CUT = 0.12
ACOUSTIC_FILLERS = {"eh", "em", "mmm"}
ACOUSTIC_TAG = re.compile(r"\s*\[(?:PAUSA [0-9.]+s|ÉNFASIS ALTO|REACCIÓN/RISAS)\]")
SEMANTIC_GUARDS = re.compile(
    r"\d|[=/<>_]|\b(?:no|nunca|jamás|ni|sin|solo|sólo|excepto|salvo|si|aunque|pero|"
    r"debe|puede|antes|después|porque|entonces|cuidado|error|sudo|http|git|digo|dice|pronuncia|pronunciar|muletilla|significa)\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class Interval:
    start: float
    end: float

    @property
    def duration(self) -> float:
        return self.end - self.start

    def overlaps(self, other: Interval) -> bool:
        return self.start < other.end and other.start < self.end


@dataclass(frozen=True)
class Decision:
    id: str
    start: float
    end: float
    category: str
    action: str
    origin: str
    reason: str
    confidence: float | None = None
    evidence: tuple[str, ...] = ()
    semantic_risk: str = "unknown"
    visual_risk: str = "unknown"
    context_before: str = ""
    context_after: str = ""

    @property
    def interval(self) -> Interval:
        return Interval(self.start, self.end)


@dataclass(frozen=True)
class Span:
    original_start: float
    original_end: float
    edited_start: float
    edited_end: float


class Timeline:
    """Intervals are half-open. A seam belongs to the following kept span."""

    def __init__(self, duration: float, removed: list[Interval]):
        self.original_duration = duration
        self.spans: list[Span] = []
        original = edited = 0.0
        for cut in [*removed, Interval(duration, duration)]:
            if original < cut.start:
                end = edited + (cut.start - original)
                self.spans.append(Span(original, cut.start, edited, end))
                edited = end
            original = cut.end
        self.edited_duration = edited
        self._original_starts = [span.original_start for span in self.spans]
        self._edited_starts = [span.edited_start for span in self.spans]

    def original_to_edited(self, when: float) -> float | None:
        if when == self.original_duration and self.spans[-1].original_end == when:
            return self.edited_duration
        index = bisect_right(self._original_starts, when) - 1
        if index >= 0:
            span = self.spans[index]
            if when < span.original_end:
                return span.edited_start + (when - span.original_start)
        return None

    def edited_to_original(self, when: float) -> float | None:
        if when == self.edited_duration:
            return self.spans[-1].original_end
        if 0 <= when < self.edited_duration:
            span = self.spans[bisect_right(self._edited_starts, when) - 1]
            return span.original_start + (when - span.edited_start)
        return None

    def map_interval(self, interval: Interval, *, to_original: bool = False) -> list[Interval]:
        starts = self._edited_starts if to_original else self._original_starts
        index = max(0, bisect_right(starts, interval.start) - 1)
        result = []
        for offset in range(index, len(self.spans)):
            span = self.spans[offset]
            start, end, target = (
                (span.edited_start, span.edited_end, span.original_start) if to_original
                else (span.original_start, span.original_end, span.edited_start)
            )
            if start >= interval.end:
                break
            lo, hi = max(start, interval.start), min(end, interval.end)
            if lo < hi:
                result.append(Interval(target + (lo - start), target + (hi - start)))
        return result

    def to_dict(self) -> dict[str, Any]:
        return {"schema_version": SCHEMA_VERSION, "original_duration": self.original_duration,
                "edited_duration": self.edited_duration, "segments": [asdict(span) for span in self.spans]}


def intervals_union(intervals: list[Interval]) -> list[Interval]:
    union: list[Interval] = []
    for interval in sorted(intervals, key=lambda item: (item.start, item.end)):
        if union and interval.start <= union[-1].end:
            union[-1] = Interval(union[-1].start, max(union[-1].end, interval.end))
        else:
            union.append(interval)
    return union


def word_intervals(segment: Segment) -> list[Interval]:
    words = segment.words
    if not words or any(word.end <= word.start or word.start < segment.start - 0.025
                        or word.end > segment.end + 0.025 for word in words):
        return [Interval(segment.start, segment.end)]
    return [Interval(word.start, word.end) for word in words]


def protected_speech(transcript: Transcript) -> list[Interval]:
    return intervals_union([
        Interval(max(0.0, interval.start - 0.035), interval.end + 0.035)
        for segment in transcript.segments for interval in word_intervals(segment)
    ])


def validate_decisions(
    decisions: list[Decision], duration: float, guards: list[Interval],
    reviewed_tokens: dict[str, Interval],
) -> tuple[list[Decision], list[Interval]]:
    seen: set[str] = set()
    manual_guards = [decision.interval for decision in decisions if decision.action == "KEEP"]
    kept = intervals_union(guards + manual_guards)
    guard_ends = [interval.end for interval in kept]
    accepted: list[Decision] = []
    cuts: list[Interval] = []
    for decision in decisions:
        item = decision.interval
        if (not decision.id or decision.id in seen or decision.action not in {"KEEP", "REMOVE", "SHORTEN", "REVIEW"}
                or not (0 <= item.start < item.end <= duration)):
            raise ClipError("EDL inválido: ID, acción o intervalo fuera de la fuente.")
        seen.add(decision.id)
        if decision.action in {"REMOVE", "SHORTEN"}:
            # Speech corrections may only reuse exact, previously validated token candidates.
            token = reviewed_tokens.get(decision.id)
            index = bisect_right(guard_ends, item.start)
            overlaps = index < len(kept) and kept[index].overlaps(item)
            token_allowed = token == item and not any(guard.overlaps(item) for guard in manual_guards)
            if item.duration < MIN_CUT or (overlaps and not token_allowed):
                decision = replace(decision, action="REVIEW", reason="El corte intersecta contenido protegido o es demasiado corto.")
            else:
                cuts.append(item)
        accepted.append(decision)
    removed = intervals_union(cuts)
    if duration - math.fsum(item.duration for item in removed) < min(0.35, duration) - 1e-9:
        raise ClipError("El plan eliminaría todo el contenido útil.")
    return accepted, removed


def load_decisions(payload: Any, source_hash: str, duration: float) -> list[Decision]:
    try:
        if (payload["schema_version"] != SCHEMA_VERSION or payload["source_sha256"] != source_hash
                or not math.isfinite(payload["duration"]) or abs(payload["duration"] - duration) > 0.001):
            raise ValueError
        decisions = []
        for value in payload["decisions"]:
            if type(value["start"]) not in (float, int) or type(value["end"]) not in (float, int):
                raise ValueError
            if not all(isinstance(value[key], str) for key in ("id", "category", "action")):
                raise ValueError
            decisions.append(Decision(value["id"], value["start"], value["end"], value["category"],
                                      value["action"], "human_override", "Decisión importada para revalidación."))
        return decisions
    except (KeyError, TypeError, ValueError, OverflowError) as exc:
        raise ClipError("EDL incompatible con la fuente o el contrato de edición.") from exc


def remap_enrichment(enrichment: AudioEnrichment, timeline: Timeline) -> AudioEnrichment:
    segments: list[Segment] = []
    peaks: dict[int, float] = {}
    events: dict[int, list[str]] = {}
    for index, segment in enumerate(enrichment.transcript.segments):
        for span in timeline.map_interval(Interval(segment.start, segment.end)):
            source_start = timeline.edited_to_original(span.start)
            if source_start is None:
                continue
            source_end = source_start + span.duration
            words: list[Word] = []
            for word in segment.words:
                if word.start >= source_start - 1e-7 and word.end <= source_end + 1e-7:
                    words.append(Word(span.start + max(0.0, word.start - source_start),
                                      min(span.end, span.start + (word.end - source_start)), word.text))
            complete = source_start <= segment.start + 1e-7 and source_end >= segment.end - 1e-7
            if not complete and not words:
                continue
            text = ACOUSTIC_TAG.sub("", segment.text).strip() if complete else " ".join(word.text for word in words)
            peak = enrichment.peaks.get(index)
            mapped_peak = timeline.original_to_edited(peak) if peak is not None else None
            peaks[len(segments)] = (
                mapped_peak if mapped_peak is not None and span.start <= mapped_peak <= span.end else span.start
            )
            segments.append(Segment(span.start, span.end, text, words))
    order = sorted(range(len(segments)), key=lambda index: segments[index].start)
    segments = [segments[index] for index in order]
    peaks = {index: peaks[old] for index, old in enumerate(order)}
    for index, (segment, following) in enumerate(zip(segments, segments[1:])):
        gap = following.start - segment.end
        if gap >= 1.4:
            tag = f"[PAUSA {gap:.1f}s]"
            segment.text = f"{segment.text} {tag}"
            events[index] = [tag]
    return AudioEnrichment(Transcript(segments, enrichment.transcript.language, timeline.edited_duration), peaks, events)
