from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
import math
import re
from typing import Protocol
from urllib.parse import parse_qs, urlencode, urlsplit

from ..checkpoints import fingerprint


class SocialError(ValueError):
    def __init__(self, message: str, kind: str = "data"):
        super().__init__(message)
        self.kind = kind


VIDEO_COUNTS = ("views", "likes", "comments", "shares", "saves", "attributed_followers")
ACCOUNT_COUNTS = ("followers", "following", "likes", "videos")
RETENTION = ("average_watch_time", "completion_ratio")
VIDEO_METRICS = VIDEO_COUNTS + RETENTION
PLATFORMS = ("tiktok", "youtube", "instagram", "other")
WINDOWS = (1, 6, 12, 24, 48, 72, 168, 336, 720)


def utc(value: str | datetime | None = None) -> str:
    parsed = datetime.now(timezone.utc) if value is None else (
        datetime.fromisoformat(value.replace("Z", "+00:00")) if isinstance(value, str) else value
    )
    if not isinstance(parsed, datetime) or parsed.utcoffset() is None:
        raise SocialError("Las fechas deben indicar zona horaria ISO 8601")
    return parsed.astimezone(timezone.utc).isoformat(timespec="microseconds")


def number(value, *, integer=False):
    if value is None or value == "":
        return None
    if isinstance(value, bool):
        raise SocialError("Una métrica numérica no admite booleanos")
    if integer:
        try:
            n = Decimal(str(value))
        except InvalidOperation:
            raise SocialError("Contador inválido") from None
        if not n.is_finite() or n < 0 or n > 2**63 - 1 or n != n.to_integral_value():
            raise SocialError("Contador fuera de rango")
        return int(n)
    n = float(value)
    if not math.isfinite(n) or n < 0:
        raise SocialError("Métrica numérica fuera de rango")
    return n


def metrics(values: dict, *, account=False) -> dict:
    counts = ACCOUNT_COUNTS if account else VIDEO_COUNTS
    names = counts if account else VIDEO_METRICS
    clean = {key: number(values.get(key), integer=key in counts) for key in names}
    if not account:
        if clean["completion_ratio"] is not None and clean["completion_ratio"] > 1:
            raise SocialError("completion_ratio debe estar entre 0 y 1")
        intervals = values.get("retention_intervals")
        if intervals is not None:
            if not isinstance(intervals, list) or len(intervals) > 300:
                raise SocialError("Curva de retención inválida")
            clean["retention_intervals"] = [
                {"second": number(item["second"]), "ratio": number(item["ratio"])} for item in intervals
            ]
            seconds = [item["second"] for item in clean["retention_intervals"]]
            if None in seconds or seconds != sorted(set(seconds)) or any(
                item["ratio"] is None for item in clean["retention_intervals"]
            ):
                raise SocialError("La curva requiere segundos únicos ordenados y ratios conocidos")
    return clean


def identifier(kind: str, *parts) -> str:
    return f"{kind}_{fingerprint(parts)}"


def public_url(value: str | None) -> str | None:
    if not value:
        return None
    url = urlsplit(value)
    if url.scheme not in ("http", "https") or not url.hostname or url.username or url.password:
        raise SocialError("Se requiere una URL pública HTTP(S)")
    query = ""
    if url.hostname.lower() in {"www.youtube.com", "youtube.com", "m.youtube.com"} and url.path == "/watch":
        video_id = parse_qs(url.query, max_num_fields=20).get("v", [""])[0]
        if re.fullmatch(r"[a-zA-Z0-9_-]{11}", video_id):
            query = urlencode({"v": video_id})
    return url._replace(query=query, fragment="").geturl()


@dataclass(frozen=True)
class SocialAccount:
    id: str
    platform: str
    external_id: str
    name: str | None = None
    provider: str = "manual"
    scopes: tuple[str, ...] = ()


@dataclass(frozen=True)
class PipelineRun:
    id: str
    processed_at: str | None
    pipeline_version: str | None
    configuration: dict


@dataclass(frozen=True)
class EditorialFeatures:
    topic: str | None = None
    style: str | None = None
    hook_type: str | None = None
    cta_type: str | None = None
    composition: str | None = None
    has_face: bool | None = None
    diagram: bool | None = None
    subtitles: bool | None = None
    model: str | None = None
    model_digest: str | None = None
    prompt_hash: str | None = None
    source_kind: str | None = None
    source_edit_profile: str | None = None
    series: str | None = None


@dataclass(frozen=True)
class GeneratedClip:
    id: str
    source_key: str | None
    start: float | None
    end: float | None
    editorial_id: str
    render_hash: str | None
    version_id: str
    title: str | None
    description: str | None
    hashtags: tuple[str, ...]
    features: EditorialFeatures


@dataclass(frozen=True)
class SocialPublication:
    account_id: str
    external_id: str
    published_at: str | None = None
    title: str | None = None
    description: str | None = None
    duration: float | None = None
    url: str | None = None
    promoted: bool | None = None
    origin: str = "manual"

    @property
    def id(self):
        return identifier("post", self.account_id, self.external_id)


@dataclass(frozen=True)
class PublicationSnapshot:
    publication_id: str
    observed_at: str
    values: dict
    origin: str


@dataclass(frozen=True)
class AccountSnapshot:
    account_id: str
    observed_at: str
    values: dict
    origin: str


@dataclass(frozen=True)
class MetricCapabilities:
    publication: tuple[str, ...]
    account: tuple[str, ...]
    automatic: bool


@dataclass(frozen=True)
class CollectionJob:
    publication_id: str
    hours: int
    due_at: str


@dataclass(frozen=True)
class Experiment:
    id: str
    hypothesis: str
    objective: str
    variable: str
    variants: tuple[str, ...]
    control: dict
    primary: str
    secondary: tuple[str, ...]
    criterion: str
    starts_at: str
    ends_at: str | None = None
    limitations: tuple[str, ...] = ()


@dataclass(frozen=True)
class ExperimentAssignment:
    experiment_id: str
    publication_id: str
    variant: str


@dataclass(frozen=True)
class Recommendation:
    evidence_refs: list[str]
    sample_size: int
    confidence: str
    objective: str
    action: str
    expected_metric: str
    limitations: list[str]


@dataclass(frozen=True)
class FeedbackProfile:
    id: str
    version: int
    account_id: str
    platform: str
    created_at: str
    expires_at: str | None
    evidence: list[str]
    sample_size: int
    configuration: dict
    status: str = "draft"
    history: list[dict] = field(default_factory=list)


class SocialMetricsProvider(Protocol):
    def capabilities(self) -> MetricCapabilities: ...
    def account_info(self) -> tuple[SocialAccount, AccountSnapshot | None]: ...
    def list_publications(self) -> list[tuple[SocialPublication, PublicationSnapshot | None]]: ...
    def query_publications(self, ids: list[str]) -> list[tuple[SocialPublication, PublicationSnapshot | None]]: ...
    def refresh(self) -> None: ...
    def revoke(self) -> None: ...
