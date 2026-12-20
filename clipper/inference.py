from __future__ import annotations

from dataclasses import dataclass, replace
from enum import Enum
import http.client
import json
import math
import re
import socket
from threading import TIMEOUT_MAX, Event, Lock, Thread, local
from time import monotonic
from typing import Any, Callable, Mapping
from urllib.parse import urlsplit

from .schema import ClipError


MAX_OUTPUT_TOKENS = 4096
METADATA_BYTES = 512 * 1024
MAX_RESPONSE_BYTES = 2 * 1024 * 1024
ERROR_BYTES = 4096
TEMPLATE_MARGIN = 512
IMAGE_TOKEN_ESTIMATE = 1024


class InferenceErrorKind(str, Enum):
    CONFIGURATION = "configuration"
    TIMEOUT = "timeout"
    CONNECTION = "connection"
    HTTP = "http"
    RESOURCE_EXHAUSTED = "resource_exhausted"
    CAPABILITY = "capability"
    SCHEMA_UNSUPPORTED = "schema_unsupported"
    REQUEST_BUDGET = "request_budget"
    INPUT_BUDGET = "input_budget"
    OUTPUT_BUDGET = "output_budget"
    INCOMPLETE = "incomplete"
    TRUNCATED = "truncated"
    INVALID_JSON = "invalid_json"
    INVALID_SCHEMA = "invalid_schema"


class InferenceError(ClipError):
    def __init__(
        self,
        kind: InferenceErrorKind,
        message: str,
        *,
        http_status: int | None = None,
    ) -> None:
        super().__init__(message)
        self.kind = kind
        self.http_status = http_status


@dataclass
class RequestBudget:
    deadline: float
    remaining_requests: int | None = None
    clock: Callable[[], float] = monotonic

    def available(self) -> bool:
        return self.clock() < self.deadline and self.remaining_requests != 0

    def consume(self, deadline: float) -> None:
        if self.clock() >= min(self.deadline, deadline):
            raise _timeout()
        if self.remaining_requests is not None:
            if self.remaining_requests <= 0:
                raise InferenceError(InferenceErrorKind.REQUEST_BUDGET, "Cupo de solicitudes Ollama agotado")
            self.remaining_requests -= 1


def is_memory_error(detail: str) -> bool:
    return bool(re.search(
        r"out of (?:device |host |gpu )?memory|hiperroroutofmemory|cuda_error_out_of_memory|"
        r"not enough (?:system |gpu )?memory|requires more (?:system |gpu )?memory|"
        r"failed to allocate (?:.*(?:buffer|memory|tensor))|unable to allocate .*memory",
        detail.casefold(),
    ))


def _http_error_kind(status: int, body: bytes) -> InferenceErrorKind:
    if status in (400, 422, 500, 503, 507) and is_memory_error(body.decode("utf-8", errors="replace")):
        return InferenceErrorKind.RESOURCE_EXHAUSTED
    if _schema_unsupported(status, body):
        return InferenceErrorKind.SCHEMA_UNSUPPORTED
    if status == 413:
        return InferenceErrorKind.INPUT_BUDGET
    if status in (400, 422):
        detail = body.decode("utf-8", errors="replace").lower()
        if any(text in detail for text in ("context length", "context window", "context size")) and any(
            text in detail for text in ("exceed", "too long", "too large", "too small", "maximum")
        ):
            return InferenceErrorKind.INPUT_BUDGET
    return InferenceErrorKind.HTTP


@dataclass(frozen=True)
class InferenceProfile:
    timeout: float = 180.0
    num_ctx: int = 16384
    num_predict: int = MAX_OUTPUT_TOKENS
    temperature: float = 0.2
    repeat_penalty: float = 1.1
    thinking: str = "auto"
    seed: int | None = None
    keep_alive: str = "5m"

    def __post_init__(self) -> None:
        for name in ("timeout", "temperature", "repeat_penalty"):
            value = getattr(self, name)
            if type(value) not in (int, float) or not math.isfinite(value):
                raise ValueError(f"{name} debe ser un número finito")
        if not 0 < self.timeout < TIMEOUT_MAX:
            raise ValueError("timeout debe ser positivo y admisible para el reloj de espera")
        if self.repeat_penalty <= 0 or self.temperature < 0:
            raise ValueError("repeat_penalty debe ser positivo y temperature no negativa")
        if type(self.num_predict) is not int or not 1 <= self.num_predict <= MAX_OUTPUT_TOKENS:
            raise ValueError(f"num_predict debe estar entre 1 y {MAX_OUTPUT_TOKENS}")
        if type(self.num_ctx) is not int or self.num_ctx <= self.num_predict + TEMPLATE_MARGIN:
            raise ValueError("num_ctx debe dejar espacio para num_predict y la plantilla")
        if self.thinking not in ("auto", "require-off", "model-default"):
            raise ValueError("thinking debe ser auto, require-off o model-default")

        if self.seed is not None and (type(self.seed) is not int or not 0 <= self.seed <= 2**31 - 1):
            raise ValueError("seed debe ser un entero de 0 a 2147483647")

        match = re.fullmatch(r"(0|[1-9][0-9]{0,4})([smh]?)", self.keep_alive) if isinstance(self.keep_alive, str) else None
        if not match or int(match[1]) * {"": 1, "s": 1, "m": 60, "h": 3600}[match[2]] > 86400:
            raise ValueError("keep_alive debe ser una duración de 0 a 24h (ej. 0, 30s, 5m)")

    def options(self) -> dict[str, int | float]:
        settings = {
            "num_ctx": self.num_ctx,
            "num_predict": self.num_predict,
            "temperature": self.temperature,
            "repeat_penalty": self.repeat_penalty,
        }
        if self.seed is not None:
            settings["seed"] = self.seed
        return settings


INFERENCE_DEFAULTS = {
    "selector": InferenceProfile(num_predict=2048),
    "ranking": InferenceProfile(temperature=0.1),
    "editorial": InferenceProfile(num_predict=768),
    "vision": InferenceProfile(num_ctx=8192, num_predict=768, temperature=0.1),
    "subtitles": InferenceProfile(num_predict=1024, temperature=0.1),
    "source_editor": InferenceProfile(timeout=90, num_ctx=8192, num_predict=512, temperature=0.1),
    "content_director": InferenceProfile(timeout=90, num_ctx=8192, num_predict=1024, temperature=0.1),
    "social_analyst": InferenceProfile(timeout=90, num_ctx=8192, num_predict=1536, temperature=0.2, thinking="auto"),
}
PROFILE_FIELDS = {
    "timeout": float,
    "num_ctx": int,
    "num_predict": int,
    "temperature": float,
    "repeat_penalty": float,
    "thinking": str,
    "seed": int,
    "keep_alive": str,
}


def resolve_profiles(
    env: Mapping[str, str], overrides: Mapping[str, Any], *, extra_roles: tuple[str, ...] = ()
) -> dict[str, InferenceProfile]:
    profiles = {}
    for role, defaults in INFERENCE_DEFAULTS.items():
        if role in {"social_analyst", "source_editor", "content_director"} and role not in extra_roles:
            continue
        values = {}
        try:
            for field, convert in PROFILE_FIELDS.items():
                general = f"CLIPS_OLLAMA_{field.upper()}"
                specific = f"CLIPS_OLLAMA_{role.upper()}_{field.upper()}"
                raw = overrides.get(field)
                if raw is None:
                    raw = env.get(specific, env.get(general))
                if raw is not None:
                    values[field] = convert(raw) if isinstance(raw, str) else raw
            profiles[role] = replace(defaults, **values)
        except (ValueError, TypeError, OverflowError) as exc:
            raise InferenceError(
                InferenceErrorKind.CONFIGURATION, f"Perfil Ollama {role} inválido: {exc}"
            ) from exc
    return profiles


@dataclass(frozen=True)
class ModelCapabilities:
    capabilities: frozenset[str] | None
    supports_thinking: bool | None
    allows_thinking_off: bool
    context_length: int | None

    @classmethod
    def from_show(cls, data: dict[str, Any]) -> ModelCapabilities:
        advertised = data.get("capabilities")
        capabilities = (
            frozenset(advertised)
            if isinstance(advertised, list) and all(isinstance(item, str) for item in advertised)
            else None
        )
        thinking = data.get("thinking")
        values = thinking.get("values") if isinstance(thinking, dict) else None
        details = data.get("details")
        family = details.get("family") if isinstance(details, dict) else None
        supports_thinking = None if capabilities is None else "thinking" in capabilities
        if isinstance(values, list) and values:
            # [false] describes a model without thinking, so omit the option.
            supports_thinking = any(value is True or isinstance(value, str) for value in values)
            allows_off = supports_thinking and any(value is False for value in values)
        else:
            # Legacy Ollama versions advertise the capability without values.
            allows_off = supports_thinking is True and family == "qwen3"
        info = data.get("model_info")
        context = None
        if isinstance(info, dict):
            architecture = info.get("general.architecture")
            if isinstance(architecture, str):
                length = info.get(f"{architecture}.context_length")
                if type(length) is int and length > 0:
                    context = length
            else:
                lengths = [
                    value for key, value in info.items()
                    if key.endswith(".context_length") and key.count(".") == 1
                    and type(value) is int and value > 0
                ]
                if len(set(lengths)) == 1:
                    context = lengths[0]
        return cls(capabilities, supports_thinking, allows_off, context)

    def supports(self, capability: str) -> bool | None:
        if self.capabilities is None:
            return None
        return capability in self.capabilities


@dataclass(frozen=True)
class InferenceMetrics:
    role: str
    endpoint: str
    model: str
    model_digest: str | None
    response_format: str
    profile: InferenceProfile
    thinking: bool | None
    elapsed_seconds: float
    status: str
    http_status: int | None
    done_reason: str | None
    total_seconds: float | None
    load_seconds: float | None
    prompt_tokens: int | None
    prompt_seconds: float | None
    output_tokens: int | None
    generation_seconds: float | None
    request_bytes: int | None = None
    response_bytes: int | None = None
    response_limit_bytes: int | None = None
    keep_alive: str | int | None = None
    effective_timeout_seconds: float | None = None

    @property
    def tokens_per_second(self) -> float | None:
        if self.output_tokens is None or not self.generation_seconds:
            return None
        return self.output_tokens / self.generation_seconds

    @classmethod
    def build(
        cls, *, envelope: dict[str, Any], **fields: Any
    ) -> InferenceMetrics:
        def count(field: str) -> int | None:
            value = envelope.get(field)
            return value if type(value) is int and 0 <= value <= 2**63 - 1 else None

        def seconds(field: str) -> float | None:
            value = count(field)
            return value / 1e9 if value is not None else None

        reason = envelope.get("done_reason")
        if reason not in ("stop", "length"):
            reason = "unknown" if reason is not None else None
        return cls(
            **fields,
            done_reason=reason,
            total_seconds=seconds("total_duration"),
            load_seconds=seconds("load_duration"),
            prompt_tokens=count("prompt_eval_count"),
            prompt_seconds=seconds("prompt_eval_duration"),
            output_tokens=count("eval_count"),
            generation_seconds=seconds("eval_duration"),
        )


def estimated_input_tokens(texts: list[str], images: int) -> int:
    # Estimate for admission, not an Ollama tokenizer. Leave room for templates
    # and image embeddings even when the model does not report their exact cost.
    size = sum(len(text.encode("utf-8")) for text in texts)
    return (size + 2) // 3 + TEMPLATE_MARGIN + images * IMAGE_TOKEN_ESTIMATE


def strict_json(data: str | bytes) -> dict[str, Any]:
    def reject_constant(_: str) -> None:
        raise ValueError("constante JSON no finita")

    def parse_number(value: str) -> float:
        number = float(value)
        if not math.isfinite(number):
            raise ValueError("número JSON no finito")
        return number

    def parse_integer(value: str) -> int:
        number = int(value)
        if number.bit_length() > 1023:
            raise ValueError("entero JSON fuera de rango")
        return number

    def object_pairs(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        result: dict[str, Any] = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("clave JSON duplicada")
            key.encode("utf-8")
            result[key] = value
        return result

    try:
        parsed = json.loads(
            data, parse_constant=reject_constant, parse_float=parse_number,
            parse_int=parse_integer, object_pairs_hook=object_pairs,
        )
    except (ValueError, RecursionError) as exc:
        raise InferenceError(InferenceErrorKind.INVALID_JSON, "Ollama devolvió JSON inválido") from exc
    if not isinstance(parsed, dict):
        raise InferenceError(InferenceErrorKind.INVALID_JSON, "Ollama debe devolver un objeto JSON")
    return parsed


_JSON_TYPES = {
    "object": (dict,),
    "array": (list,),
    "integer": (int,),
    "number": (int, float),
    "string": (str,),
    "boolean": (bool,),
    "null": (type(None),),
}


def validate_schema(value: Any, schema: dict[str, Any], path: str = "$") -> None:
    """Validate the JSON Schema vocabulary used by the clipping contracts."""
    def invalid() -> None:
        raise InferenceError(InferenceErrorKind.INVALID_SCHEMA, f"Respuesta Ollama fuera de contrato en {path}")

    expected = schema.get("type")
    if expected and type(value) not in _JSON_TYPES[expected]:
        invalid()
    if "enum" in schema and not any(type(value) is type(item) and value == item for item in schema["enum"]):
        invalid()
    if isinstance(value, dict):
        properties = schema.get("properties", {})
        if any(key not in value for key in schema.get("required", ())):
            invalid()
        if schema.get("additionalProperties") is False and value.keys() - properties.keys():
            invalid()
        for key, subschema in properties.items():
            if key in value:
                validate_schema(value[key], subschema, f"{path}.{key}")
    if isinstance(value, list):
        if not schema.get("minItems", 0) <= len(value) <= schema.get("maxItems", len(value)):
            invalid()
        if "items" in schema:
            for index, item in enumerate(value):
                validate_schema(item, schema["items"], f"{path}[{index}]")


def _timeout() -> InferenceError:
    return InferenceError(InferenceErrorKind.TIMEOUT, "Ollama excedió el tiempo máximo de la petición")


def _schema_unsupported(status: int, body: bytes) -> bool:
    if status not in (400, 422):
        return False
    detail = body.decode("utf-8", errors="replace").lower()
    return (
        "format" in detail and (
            "cannot unmarshal object" in detail
            or "unsupported format" in detail and "json" in detail
            or "format must be" in detail and "string" in detail
        )
        or "json schema" in detail and ("not supported" in detail or "unsupported" in detail)
    )


@dataclass
class Transfer:
    response_limit_bytes: int
    request_bytes: int | None = None
    response_bytes: int | None = None
    http_status: int | None = None


class OllamaTransport:
    def __init__(self, host: str) -> None:
        try:
            self.url = urlsplit(host)
            self.port = self.url.port
        except ValueError as exc:
            raise InferenceError(InferenceErrorKind.CONFIGURATION, "URL o puerto de Ollama inválidos") from exc
        self._receipts = local()
        if self.url.scheme not in ("http", "https") or not self.url.hostname:
            raise InferenceError(InferenceErrorKind.CONFIGURATION, "URL de Ollama inválida")

    @property
    def last_transfer(self) -> Transfer | None:
        return getattr(self._receipts, "last", None)

    def request(
        self, endpoint: str, payload: dict[str, Any] | None, deadline: float, limit: int
    ) -> dict[str, Any]:
        receipt = Transfer(limit)
        self._receipts.last = receipt
        if monotonic() >= deadline:
            raise _timeout()
        data = None if payload is None else json.dumps(payload, ensure_ascii=False).encode("utf-8")
        remaining = deadline - monotonic()
        if remaining <= 0:
            raise _timeout()
        connection_cls = http.client.HTTPSConnection if self.url.scheme == "https" else http.client.HTTPConnection
        connection = connection_cls(self.url.hostname, self.port, timeout=remaining)
        path = self.url.path.rstrip("/") + endpoint
        complete = Event()
        cancelled = Event()
        lock = Lock()
        active_socket: socket.socket | None = None
        result: dict[str, Any] | InferenceError | None = None

        def cancel() -> None:
            cancelled.set()
            with lock:
                if active_socket is not None:
                    try:
                        active_socket.shutdown(socket.SHUT_RDWR)
                    except OSError:
                        pass

        def exchange() -> None:
            nonlocal active_socket, result
            try:
                if cancelled.is_set() or monotonic() >= deadline:
                    raise _timeout()
                connection.connect()
                with lock:
                    if cancelled.is_set() or monotonic() >= deadline:
                        raise _timeout()
                    active_socket = connection.sock
                headers = {"Connection": "close", "Accept": "application/json"}
                if data is not None:
                    headers["Content-Type"] = "application/json"
                connection.request("GET" if data is None else "POST", path, data, headers)
                receipt.request_bytes = len(data) if data is not None else 0
                with connection.getresponse() as response:
                    receipt.http_status = response.status
                    if not 200 <= response.status < 300:
                        receipt.response_limit_bytes = ERROR_BYTES
                        detail = response.read(ERROR_BYTES)
                        receipt.response_bytes = len(detail)
                        kind = _http_error_kind(response.status, detail)
                        raise InferenceError(kind, f"Ollama devolvió HTTP {response.status}", http_status=response.status)
                    if response.length is not None and response.length > limit:
                        raise InferenceError(InferenceErrorKind.OUTPUT_BUDGET, "Respuesta Ollama demasiado grande")
                    expected_size = response.length
                    raw = response.read(limit + 1)
                    receipt.response_bytes = len(raw)
                    if len(raw) > limit:
                        raise InferenceError(InferenceErrorKind.OUTPUT_BUDGET, "Respuesta Ollama demasiado grande")
                    if expected_size is not None and len(raw) != expected_size:
                        raise InferenceError(InferenceErrorKind.INCOMPLETE, "Cuerpo HTTP incompleto de Ollama")
                result = strict_json(raw)
            except InferenceError as exc:
                result = exc
            except TimeoutError:
                result = _timeout()
            except http.client.IncompleteRead as exc:
                receipt.response_bytes = len(exc.partial)
                result = InferenceError(InferenceErrorKind.INCOMPLETE, "Cuerpo HTTP incompleto de Ollama")
            except (OSError, http.client.HTTPException):
                result = InferenceError(InferenceErrorKind.CONNECTION, "No se completó la conexión HTTP con Ollama")
            finally:
                connection.close()
                complete.set()

        # A watchdog bounds wall time even during DNS resolution, HTTP headers
        # or bodies that trickle bytes within the socket inactivity timeout.
        worker = Thread(target=exchange, name="ollama-http", daemon=True)
        worker.start()
        try:
            if not complete.wait(max(0.0, deadline - monotonic())) or monotonic() >= deadline:
                cancel()
                raise _timeout()
        except KeyboardInterrupt:
            cancel()
            raise
        if isinstance(result, InferenceError):
            raise result
        if result is None:
            raise InferenceError(InferenceErrorKind.CONNECTION, "Sin respuesta del transporte de Ollama")
        return result
