from __future__ import annotations

from collections import Counter
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timezone
import math
import re
from threading import Lock
from time import perf_counter
from typing import TYPE_CHECKING
from uuid import uuid4

if TYPE_CHECKING:
    from .inference import InferenceMetrics

_SCOPE: ContextVar[tuple[str, str] | None] = ContextVar("inference_scope", default=None)
_ENDPOINTS = {"/api/generate", "/api/chat", "/api/tags", "/api/show", "/api/ps", "/api/version"}
_ROLES = {"selector", "ranking", "editorial", "vision", "subtitles", "source_editor", "social_analyst", "discovery"}
_STATES = {"complete", "degraded", "failed", "cancelled", "reused", "skipped"}
_EVENTS = {
    "block_planned", "block_started", "block_complete", "block_failed", "block_split", "retry",
    "candidate_rejected", "candidate_selected", "fallback", "admission_rejected",
    "cache", "export",
}
_REASONS = {
    "http", "timeout", "resource_exhausted", "configuration", "connection", "capability", "input_budget", "output_budget", "truncated",
    "incomplete", "invalid_json", "invalid_schema", "schema_unsupported", "request_budget", "unexpected",
    "low_word_count", "mic_check", "quality_gate", "heuristic", "editorial", "visual", "subtitles", "encoder",
    "bounded_time", "missing_model", "disabled", "not_applicable", "deduplicated", "diversity",
    "original", "corrupt", "miss", "hit", "write", "forced", "bypassed", "outside_block", "invalid_score",
}
_TIMINGS = {"face", "layout_cv", "subtitulos", "ffmpeg_render", "metadata"}


def model_label(value: str | None) -> str | None:
    if value and re.fullmatch(r"[A-Za-z0-9._-]+(?:/[A-Za-z0-9._-]+)*(?::[A-Za-z0-9._-]+)?", value):
        return value[:150]
    return None


def _code(value: str | None) -> str | None:
    return value if value in _REASONS else None


def _seconds(value: float | int | None) -> float | None:
    return round(value, 6) if value is not None and math.isfinite(value) and value >= 0 else None


@contextmanager
def inference_scope(kind: str, identifier: str | int):
    identifier = str(identifier)
    unit = (kind, identifier) if kind in ("block", "clip") and re.fullmatch(r"\d+(?:\.\d+)*", identifier) else None
    token = _SCOPE.set(unit)
    try:
        yield
    finally:
        _SCOPE.reset(token)


class RunTelemetry:
    """Collect allowlisted measurements. Callers never pass raw messages or media."""

    def __init__(self, run_id: str | None = None) -> None:
        self.run_id = run_id or uuid4().hex
        self.started_at = datetime.now(timezone.utc).isoformat()
        self.started = perf_counter()
        self.stages: list[dict] = []
        self.requests: list[dict] = []
        self.events: list[dict] = []
        self.clips: list[dict] = []
        self.resources: dict = {}
        self._attempts: Counter = Counter()
        self._lock = Lock()

    def stage(self, name: str, elapsed: float, state: str = "complete") -> None:
        if re.fullmatch(r"[a-z0-9_]{1,50}", name) and state in _STATES:
            with self._lock:
                self.stages.append({"stage": name, "status": state, "wall_seconds": _seconds(elapsed)})

    def event(
        self, kind: str, stage: str, *, reason: str | None = None,
        count: int = 1, unit: tuple[str, str] | None = None,
    ) -> None:
        if kind not in _EVENTS or not re.fullmatch(r"[a-z0-9_]{1,50}", stage):
            return
        scope = unit or _SCOPE.get()
        unit_data = None
        if scope and scope[0] in ("block", "clip") and re.fullmatch(r"\d+(?:\.\d+)*", scope[1]):
            unit_data = {"kind": scope[0], "id": scope[1]}
        with self._lock:
            self.events.append({"type": kind, "stage": stage, "reason": _code(reason),
                                "count": count, "unit": unit_data})

    def inference(self, metric: InferenceMetrics) -> None:
        profile = metric.profile
        self._request({
            "endpoint": metric.endpoint,
            "role": metric.role,
            "model": model_label(metric.model),
            "model_digest": metric.model_digest if metric.model_digest and
            re.fullmatch(r"(?:sha256:)?[a-fA-F0-9]{12,64}", metric.model_digest) else None,
            "status": metric.status if metric.status in ("ok", "cancelled") else _code(metric.status) or "unexpected",
            "http_status": metric.http_status,
            "options": {"temperature": profile.temperature, "repeat_penalty": profile.repeat_penalty,
                        "num_predict": profile.num_predict, "num_ctx": profile.num_ctx,
                        "timeout_seconds": profile.timeout, "effective_timeout_seconds": _seconds(metric.effective_timeout_seconds),
                        "thinking": metric.thinking, "seed": profile.seed,
                        "keep_alive": metric.keep_alive},
            "format": metric.response_format if metric.response_format in ("schema", "json") else None,
            "wall_seconds": _seconds(metric.elapsed_seconds),
            "ollama": {"metric_source": "response_fields",
                       "done_reason": metric.done_reason if metric.done_reason in ("length", "stop", "unknown") else None,
                       "total_seconds": _seconds(metric.total_seconds), "load_seconds": _seconds(metric.load_seconds),
                       "prompt_tokens": metric.prompt_tokens, "prompt_seconds": _seconds(metric.prompt_seconds),
                       "generated_tokens": metric.output_tokens,
                       "generation_seconds": _seconds(metric.generation_seconds),
                       "tokens_per_second": _seconds(metric.tokens_per_second)},
            "body_bytes": {"request": metric.request_bytes, "response": metric.response_bytes,
                           "read_limit": metric.response_limit_bytes},
        })

    def probe(self, endpoint: str, wall: float, status: str, http_status: int | None, transfer) -> None:
        self._request({"endpoint": endpoint, "role": "discovery", "model": None, "model_digest": None,
                       "status": status if status in ("ok", "cancelled") else _code(status) or "unexpected",
                       "http_status": http_status, "options": None, "format": None,
                       "wall_seconds": _seconds(wall), "ollama": None,
                       "body_bytes": {"request": transfer.request_bytes if transfer else None,
                                      "response": transfer.response_bytes if transfer else None,
                                      "read_limit": transfer.response_limit_bytes if transfer else None}})

    def _request(self, row: dict) -> None:
        row["endpoint"] = row["endpoint"] if row["endpoint"] in _ENDPOINTS else None
        row["role"] = row["role"] if row["role"] in _ROLES else None
        scope = _SCOPE.get()
        row["unit"] = {"kind": scope[0], "id": scope[1]} if scope else None
        with self._lock:
            key = (row["role"], row["endpoint"], scope)
            self._attempts[key] += 1
            row["attempt"] = self._attempts[key]
            row["request_id"] = f"{self.run_id}:{len(self.requests) + 1}"
            self.requests.append(row)

    def clip(
        self, index: int, state: str, timings: dict[str, float] | None = None, *, encoder: str | None = None,
    ) -> None:
        if state not in _STATES:
            return
        with self._lock:
            self.clips.append({"clip": index, "status": state,
                               "encoder": encoder if encoder in ("libx264", "h264_vaapi") else None,
                               "timing_source": "checkpoint" if state == "reused" else "current_run",
                               "stages": {key: _seconds(val) for key, val in (timings or {}).items() if key in _TIMINGS}})

    def report(self, status: str, *, exit_code: int, error_kind: str | None = None) -> dict:
        events = Counter()
        reasons = {}
        for event in self.events:
            events[event["type"]] += event["count"]
            if event["reason"]:
                reasons.setdefault(event["type"], Counter())[event["reason"]] += event["count"]
        return {
            "schema_version": 1, "run_id": self.run_id, "status": status, "exit_code": exit_code,
            "error_kind": _code(error_kind), "started_at": self.started_at,
            "finished_at": datetime.now(timezone.utc).isoformat(),
            "wall_seconds": _seconds(perf_counter() - self.started),
            "resources": self.resources, "stages": self.stages, "requests": self.requests, "events": self.events,
            "clips": sorted(self.clips, key=lambda row: row["clip"]),
            "counters": {"events": dict(events), "by_reason": reasons,
                         "requests_by_role": dict(Counter(req["role"] or "unknown" for req in self.requests)),
                         "request_status": dict(Counter(req["status"] for req in self.requests))},
        }
