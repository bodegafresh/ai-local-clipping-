from __future__ import annotations

import json
import os
import re
from dataclasses import asdict, replace
from time import monotonic
from typing import Any, Callable, Mapping

from .inference import (
    MAX_RESPONSE_BYTES,
    METADATA_BYTES,
    TEMPLATE_MARGIN,
    InferenceError,
    InferenceErrorKind,
    InferenceMetrics,
    InferenceProfile,
    ModelCapabilities,
    OllamaTransport,
    RequestBudget,
    estimated_input_tokens,
    is_memory_error,
    resolve_profiles,
    strict_json,
    validate_schema,
)

from .telemetry import RunTelemetry

from .schema import (
    ClipCandidate,
    ClipSettings,
    ClipError,
    Transcript,
)

RESPONSE_FORMAT: dict[str, Any] = {
    "type": "object",
    "properties": {
        "resumen": {
            "type": "object",
            "properties": {
                "general": {"type": "string"},
                "temas": {"type": "array", "items": {"type": "string"}},
                "tono": {"type": "string"},
                "audiencia": {"type": "string"},
            },
            "required": ["general", "temas", "tono", "audiencia"],
        },
        "estilo_aplicado": {"type": "string"},
        "clips": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "inicio": {"type": "number"},
                    "fin": {"type": "number"},
                    "titulo": {"type": "string"},
                    "descripcion": {"type": "string"},
                    "tags": {"type": "array", "items": {"type": "string"}},
                    "razon": {"type": "string"},
                    "score": {"type": "number"},
                    "rank": {"type": "integer"},
                    "score_total": {"type": "number"},
                    "subestilo": {"type": "string"},
                    "gancho_3s": {"type": "string"},
                    "razonamiento_editorial": {"type": "string"},
                    "evidencia_acustica_visual": {"type": "string"},
                    "hook_visual_pantalla": {"type": "string"},
                    "titulo_corto": {"type": "string"},
                    "descripcion_redes": {"type": "string"},
                    "hashtags": {"type": "array", "items": {"type": "string"}},
                },
                "required": ["inicio", "fin", "titulo", "descripcion", "tags", "razon", "score"],
            },
        },
    },
    "required": ["resumen", "clips"],
}

_COMPACT_OPTIONAL_FIELDS = {"titulo_corto", "hook_visual_pantalla", "descripcion_redes", "hashtags"}
_clip_schema = RESPONSE_FORMAT["properties"]["clips"]["items"]
COMPACT_SELECTION_FORMAT = {
    **RESPONSE_FORMAT,
    "properties": {
        **RESPONSE_FORMAT["properties"],
        "clips": {
            "type": "array",
            "items": {
                **_clip_schema,
                "properties": {
                    field: spec for field, spec in _clip_schema["properties"].items()
                    if field in _clip_schema["required"] or field in _COMPACT_OPTIONAL_FIELDS
                },
                "additionalProperties": False,
            },
        },
    },
}

SOCIAL_RULES = (
    "Copy solo en primera o segunda persona; nunca El creador, La creadora, El autor, El presentador, El speaker, En este video se explica ni Mencioné una cita inventada. "
    "Usa tres líneas: gancho concreto, solución demostrada y CTA en forma de pregunta abierta y específica (¿...?) para comentarios; nunca ¿Qué piensas?, ¿Qué opinas? ni ¿Te gustó?. "
    "Genera 4–5 hashtags separados, dos generales y dos o tres del tema. No incluyas URLs. "
    "Los hashtags deben corresponder al extracto del clip. Usa finanzas, finanzas personales, dinero o ahorro solo si el extracto habla de gastos, bancos, dinero, tarjetas, presupuestos, finanzas, ahorro, pagos, cobros o Excel. Descarta saludos, pruebas de audio y charla vacía. "
)

SYSTEM_PROMPT = (
    SOCIAL_RULES +
    "Eres un editor profesional de clips virales para TikTok, Instagram Reels y YouTube Shorts. "
    "Trabajas con transcripciones de video en español enriquecidas con etiquetas acústicas. "
    "Razon primero la intención editorial, luego fija los tiempos exactos. "
    "Respondes únicamente con JSON válido, sin texto adicional, sin bloques de código y sin explicaciones."
)
SUBTITLE_CORRECTION_SYSTEM_PROMPT = (
    "Eres un corrector de subtítulos en español de Chile para videos de programación. "
    "Corriges solo errores fonéticos evidentes, palabras pegadas por error, tildes y puntuación. "
    "No resumas, no traduzcas, no cambies el orden ni la cantidad de líneas. "
    "Respondes únicamente con JSON válido."
)
SUBTITLE_CORRECTION_FORMAT: dict[str, Any] = {
    "type": "object",
    "properties": {
        "lineas": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["lineas"],
}

STYLE_GUIDES: dict[str, str] = {
    "auto": (
        "Detecta el género dominante (humor, noticias, venta, educación, debate o gaming) y aplica sus reglas. "
        "Si el video es vertical y hay exclamaciones cortas con picos de energía, elige gaming. "
        "Devuelve el género elegido en 'estilo_aplicado'."
    ),
    "humor": (
        "Busca contradicciones absurdas, exageraciones, remates inesperados y sarcasmo respaldado por "
        "[PAUSA] o [REACCIÓN/RISAS]. Incluye la premisa completa al inicio y extiende el cierre al menos "
        "2.5 segundos después de la reacción o remate final."
    ),
    "noticias": (
        "Busca el titular o hecho central, cifras clave y consecuencias inmediatas. Abre directo con la "
        "noticia o dato más fuerte en los primeros 3 segundos y cierra con la conclusión o pregunta abierta."
    ),
    "vender": (
        "Busca la estructura Problema/Dolor -> Solución/Demostración -> Beneficio/Prueba -> Llamado a la acción. "
        "Elimina introducciones largas: arranca en el problema del cliente y cierra tras la propuesta de valor."
    ),
    "educar": (
        "Busca resolución de problemas técnicos, trucos accionables, comparativas rápidas o desmontar un mito. "
        "Cada clip debe ser una unidad autocontenida: problema y solución completos sin contexto previo."
    ),
    "debate": (
        "Busca posturas categóricas, frases disruptivas, preguntas retóricas y cruces de opinión intensos. "
        "Prioriza el gancho emocional o intelectual más fuerte exactamente en el segundo 0.0 del clip."
    ),
    "gaming": (
        "Busca una unidad narrativa Tensión -> Clímax -> Reacción: arranca en el momento de mayor peligro o "
        "decisión, incluye la jugada decisiva y cierra con la reacción de voz o el resultado. "
        "Prioriza exclamaciones cortas, picos de energía y sonido de gameplay; no penalices la baja densidad "
        "de palabras si la acción y el sonido sostienen el clip. Conserva 1.5 segundos antes y después del clímax."
    ),
}

VISION_RESPONSE_FORMAT: dict[str, Any] = {
    "type": "object",
    "properties": {
        "score_visual": {"type": "number"},
        "coherencia_emocional": {"type": "string"},
        "atractivo_visual": {"type": "string"},
        "start_ajustado": {"type": "number"},
        "end_ajustado": {"type": "number"},
        "razon": {"type": "string"},
        "contiene_diagrama_o_texto": {"type": "boolean"},
        "region_diagrama": {
            "type": "object",
            "properties": {
                "x_pct": {"type": "number"},
                "y_pct": {"type": "number"},
                "w_pct": {"type": "number"},
                "h_pct": {"type": "number"},
            },
            "required": ["x_pct", "y_pct", "w_pct", "h_pct"],
        },
        "tiene_webcam_esquina": {"type": "boolean"},
        "posicion_webcam": {
            "type": "string",
            "enum": ["bottom-right", "bottom-left", "top-right", "top-left", "none"],
        },
    },
    "required": ["score_visual", "start_ajustado", "end_ajustado"],
}


def style_prompt(style: str) -> str:
    return STYLE_GUIDES.get(style, STYLE_GUIDES["auto"])


def _resolve_style(summary: dict[str, Any], requested: str) -> str:
    applied = str(summary.get("estilo_aplicado", "")).strip().lower()
    if applied in STYLE_GUIDES:
        return applied
    return requested if requested in STYLE_GUIDES else "auto"


class OllamaClient:
    def __init__(
        self,
        host: str | None = None,
        model: str | None = None,
        timeout: float | None = None,
        *,
        overrides: Mapping[str, Any] | None = None,
        on_metrics: Callable[[InferenceMetrics], None] | None = None,
        telemetry: RunTelemetry | None = None,
        extra_roles: tuple[str, ...] = (),
    ) -> None:
        raw_host = host or os.environ.get("OLLAMA_HOST", "http://127.0.0.1:11434")
        if not raw_host.startswith(("http://", "https://")):
            raw_host = f"http://{raw_host}"
        self.host = raw_host.rstrip("/")
        self.model = model or os.environ.get("OLLAMA_MODEL", "qwen2.5:7b")
        effective = dict(overrides or {})
        if timeout is not None:
            effective["timeout"] = timeout
        self.profiles = resolve_profiles(os.environ, effective, extra_roles=extra_roles)
        self.text_models = {
            role: os.environ.get(f"CLIPS_OLLAMA_{role.upper()}_MODEL") or self.model
            for role in ("editorial", "subtitles", *extra_roles)
        }
        self.timeout = self.profiles["selector"].timeout
        self.transport = OllamaTransport(self.host)
        self.metrics: list[InferenceMetrics] = []
        self.warnings: list[str] = []
        self.on_metrics = on_metrics
        self.telemetry = telemetry
        self._models: dict[str, str | None] | None = None
        self._capabilities: dict[tuple[str, str | None], ModelCapabilities] = {}
        self._json_only: set[tuple[tuple[str, str | None], str]] = set()

    def _request(
        self, endpoint: str, payload: dict[str, Any] | None, deadline: float, limit: int,
        budget: RequestBudget | None,
    ) -> dict[str, Any]:
        if budget is not None:
            deadline = min(deadline, budget.deadline)
            budget.consume(deadline)
        if self.telemetry is None or endpoint in ("/api/generate", "/api/chat"):
            return self.transport.request(endpoint, payload, deadline, limit)
        started = monotonic()
        status, http_status = "ok", None
        try:
            return self.transport.request(endpoint, payload, deadline, limit)
        except InferenceError as exc:
            status, http_status = exc.kind.value, exc.http_status
            raise
        except KeyboardInterrupt:
            status = "cancelled"
            raise
        except Exception:
            status = "unexpected"
            raise
        finally:
            transfer = getattr(self.transport, "last_transfer", None)
            self.telemetry.probe(endpoint, monotonic() - started, status,
                                 http_status or (transfer.http_status if transfer else None), transfer)

    def runtime_snapshot(self, endpoint: str, timeout: float = 5.0) -> dict[str, Any]:
        if endpoint not in ("/api/version", "/api/ps"):
            raise ValueError("La sonda de entorno solo admite /api/version o /api/ps")
        return self._request(endpoint, None, monotonic() + timeout, METADATA_BYTES, None)

    def list_models(
        self, *, deadline: float | None = None, budget: RequestBudget | None = None,
    ) -> list[str]:
        if self._models is None:
            cutoff = deadline if deadline is not None else monotonic() + 10
            if budget is not None:
                cutoff = min(cutoff, budget.deadline)
            data = self._request("/api/tags", None, cutoff, METADATA_BYTES, budget)
            models = data.get("models")
            if not isinstance(models, list):
                raise InferenceError(InferenceErrorKind.INVALID_SCHEMA, "Lista de modelos Ollama inválida")
            self._models = {
                item["name"]: item.get("digest") if isinstance(item.get("digest"), str) else None
                for item in models
                if isinstance(item, dict) and isinstance(item.get("name"), str) and item["name"]
            }
        return list(self._models)

    def installed_name(
        self, model: str, deadline: float, budget: RequestBudget | None = None,
    ) -> str | None:
        names = self.list_models(deadline=deadline, budget=budget)
        if model in names:
            return model
        latest = f"{model}:latest"
        return latest if latest in names else None

    def _model_key(self, model: str) -> tuple[str, str | None]:
        models = self._models or {}
        known = model if model in models else f"{model}:latest"
        if known in models:
            return known, models[known]
        return model, None

    def known_model_digest(self, model: str | None) -> str | None:
        """Return the digest from a model inventory already fetched by this run."""
        return self._model_key(model)[1] if model else None

    def cache_identity(self, role: str, model: str | None = None) -> dict[str, Any] | None:
        name, digest = self._model_key(model or self.text_models.get(role, self.model))
        if not digest:
            return None
        profile = asdict(self.profiles[role])
        profile.pop("keep_alive")  # Residency affects scheduling, not cached content.
        return {"host": self.host, "model": name, "digest": digest, "profile": profile}

    def model_capabilities(
        self, model: str, deadline: float, budget: RequestBudget | None = None,
    ) -> ModelCapabilities:
        key = self._model_key(model)
        if key not in self._capabilities:
            data = self._request("/api/show", {"model": key[0]}, deadline, METADATA_BYTES, budget)
            capabilities = ModelCapabilities.from_show(data)
            if capabilities.capabilities is None:
                self.warnings.append(f"Ollama: capacidades no informadas para '{key[0]}'.")
            self._capabilities[key] = capabilities
        return self._capabilities[key]

    def check_model(self, *, budget: RequestBudget | None = None) -> None:
        clock = budget.clock if budget is not None else monotonic
        deadline = clock() + min(self.timeout, 10)
        if budget is not None:
            deadline = min(deadline, budget.deadline)
        if self.installed_name(self.model, deadline, budget) is None:
            available = ", ".join(sorted(self.list_models())) or "ninguno"
            raise InferenceError(
                InferenceErrorKind.CAPABILITY,
                f"El modelo '{self.model}' no está en Ollama. Modelos disponibles: {available}. "
                f"Descárgalo con: ollama pull {self.model}",
            )
        self._effective_profile(self.model, "selector", deadline, budget=budget)

    def generate(
        self,
        prompt: str,
        *,
        temperature: float | None = None,
        response_format: dict[str, Any] | None = None,
        system: str | None = None,
        role: str = "selector",
        budget: RequestBudget | None = None,
        attempt_timeout: float | None = None,
    ) -> dict[str, Any]:
        return self._generate(
            "/api/generate", self.text_models.get(role, self.model), prompt,
            RESPONSE_FORMAT if response_format is None else response_format,
            role, system=system or SYSTEM_PROMPT, temperature=temperature,
            budget=budget, attempt_timeout=attempt_timeout,
        )

    def chat_with_images(
        self, model: str, prompt: str, images: list[str], *, budget: RequestBudget | None = None,
        response_format: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        return self._generate(
            "/api/chat", model, prompt, VISION_RESPONSE_FORMAT if response_format is None else response_format,
            "vision", images=images, budget=budget
        )

    def _effective_profile(
        self, model: str, role: str, deadline: float, temperature: float | None = None,
        *, budget: RequestBudget | None = None,
    ) -> tuple[InferenceProfile, bool | None]:
        profile = self.profiles[role]
        capabilities = self.model_capabilities(model, deadline, budget)
        if capabilities.supports("completion") is False:
            raise InferenceError(InferenceErrorKind.CAPABILITY, f"El modelo '{model}' no admite generación de texto")
        if role == "vision" and capabilities.supports("vision") is not True:
            raise InferenceError(InferenceErrorKind.CAPABILITY, f"El modelo '{model}' no anuncia capacidad de visión")

        thinking = None
        if profile.thinking != "model-default":
            if capabilities.allows_thinking_off:
                thinking = False
            elif profile.thinking == "require-off" and capabilities.supports_thinking is not False:
                raise InferenceError(
                    InferenceErrorKind.CAPABILITY, f"No se puede confirmar thinking desactivado para '{model}'"
                )

        context = min(profile.num_ctx, capabilities.context_length or profile.num_ctx)
        if context <= profile.num_predict + TEMPLATE_MARGIN:
            raise InferenceError(
                InferenceErrorKind.INPUT_BUDGET,
                f"Contexto efectivo insuficiente ({context} tokens) para la salida y plantilla del rol {role}",
            )
        try:
            profile = replace(
                profile, num_ctx=context,
                temperature=profile.temperature if temperature is None else temperature,
            )
        except (ValueError, TypeError) as exc:
            raise InferenceError(InferenceErrorKind.CONFIGURATION, f"Perfil Ollama {role} inválido: {exc}") from exc
        return profile, thinking

    def _generate(
        self,
        endpoint: str,
        model: str,
        prompt: str,
        schema: dict[str, Any],
        role: str,
        *,
        system: str = "",
        images: list[str] | None = None,
        temperature: float | None = None,
        budget: RequestBudget | None = None,
        attempt_timeout: float | None = None,
    ) -> dict[str, Any]:
        clock = budget.clock if budget is not None else monotonic
        timeout = self.profiles[role].timeout
        if attempt_timeout is not None:
            timeout = min(timeout, attempt_timeout)
        deadline = clock() + timeout
        if budget is not None:
            deadline = min(deadline, budget.deadline)
        try:
            profile, thinking = self._effective_profile(model, role, deadline, temperature, budget=budget)
        except InferenceError as exc:
            if self.telemetry is not None:
                self.telemetry.event("admission_rejected", role, reason=exc.kind.value)
            raise
        model_key = self._model_key(model)
        format_key = (model_key, endpoint)
        schema_text = json.dumps(schema, ensure_ascii=False, separators=(",", ":"))
        chat = endpoint == "/api/chat"
        attempts = ("json",) if format_key in self._json_only else ("schema", "json")
        for response_format in attempts:
            text = prompt
            if response_format == "json":
                text += f"\nDevuelve solo un objeto JSON que cumpla este esquema: {schema_text}"
            input_tokens = estimated_input_tokens(
                [text, system, schema_text if response_format == "schema" else ""], len(images or [])
            )
            input_limit = profile.num_ctx - profile.num_predict
            if input_tokens > input_limit:
                if self.telemetry is not None:
                    self.telemetry.event("admission_rejected", role, reason="input_budget")
                raise InferenceError(
                    InferenceErrorKind.INPUT_BUDGET,
                    f"Entrada estimada de {input_tokens} tokens supera el presupuesto de {input_limit} del rol {role}",
                )
            payload = {
                "model": model_key[0],
                "stream": False,
                "format": schema if response_format == "schema" else "json",
                "keep_alive": int(profile.keep_alive) if profile.keep_alive.isdecimal() else profile.keep_alive,
                "options": profile.options(),
            }
            if chat:
                payload["messages"] = [{"role": "user", "content": text, "images": images}]
            else:
                payload.update(prompt=text, system=system)
            if thinking is not None:
                payload["think"] = thinking
            try:
                return self._request_generation(
                    endpoint, payload, schema, profile, deadline, model_key, role, response_format, thinking, budget
                )
            except InferenceError as exc:
                if response_format != "schema" or exc.kind != InferenceErrorKind.SCHEMA_UNSUPPORTED:
                    raise
                self._json_only.add(format_key)
                if self.telemetry is not None:
                    self.telemetry.event("retry", role, reason="schema_unsupported")
                self.warnings.append(
                    f"Ollama ({role}, {model}): JSON Schema rechazado. Se usará JSON con validación local."
                )
        raise AssertionError("No se configuró un formato de respuesta")

    def _request_generation(
        self,
        endpoint: str,
        payload: dict[str, Any],
        schema: dict[str, Any],
        profile: InferenceProfile,
        deadline: float,
        model_key: tuple[str, str | None],
        role: str,
        response_format: str,
        thinking: bool | None,
        budget: RequestBudget | None,
    ) -> dict[str, Any]:
        clock = budget.clock if budget is not None else monotonic
        started = clock()
        envelope: dict[str, Any] = {}
        status, http_status = "ok", None
        previous_transfer = getattr(self.transport, "last_transfer", None)
        limit = min(MAX_RESPONSE_BYTES, 8192 + profile.num_ctx * 12 + profile.num_predict * 96)
        try:
            # Generate can include a context token array alongside the response.
            envelope = self._request(endpoint, payload, deadline, limit, budget)
            result = _completed_json(envelope, endpoint, profile, schema)
            if clock() >= deadline:
                raise InferenceError(InferenceErrorKind.TIMEOUT, "Ollama excedió el tiempo máximo de la petición")
            return result
        except InferenceError as exc:
            status, http_status = exc.kind.value, exc.http_status
            raise
        except KeyboardInterrupt:
            status = "cancelled"
            raise
        except Exception:
            status = "unexpected"
            raise
        finally:
            transfer = getattr(self.transport, "last_transfer", None)
            if transfer is previous_transfer:
                transfer = None
            metric = InferenceMetrics.build(
                envelope=envelope, role=role, endpoint=endpoint, model=model_key[0], model_digest=model_key[1],
                response_format=response_format, profile=profile, thinking=thinking,
                elapsed_seconds=clock() - started, status=status,
                http_status=http_status or (transfer.http_status if transfer else None),
                request_bytes=transfer.request_bytes if transfer else None,
                response_bytes=transfer.response_bytes if transfer else None,
                response_limit_bytes=transfer.response_limit_bytes if transfer else limit,
                keep_alive=payload.get("keep_alive"), effective_timeout_seconds=max(0.0, deadline - started),
            )
            self.metrics.append(metric)
            if self.telemetry is not None:
                self.telemetry.inference(metric)
            if self.on_metrics is not None:
                self.on_metrics(metric)


def _completed_json(
    envelope: dict[str, Any], endpoint: str, profile: InferenceProfile, schema: dict[str, Any]
) -> dict[str, Any]:
    if envelope.get("error"):
        kind = (InferenceErrorKind.RESOURCE_EXHAUSTED if is_memory_error(str(envelope["error"]))
                else InferenceErrorKind.INCOMPLETE)
        raise InferenceError(kind, "Ollama devolvió un error en la respuesta")
    if envelope.get("done_reason") == "length":
        raise InferenceError(InferenceErrorKind.TRUNCATED, "Ollama truncó la respuesta por longitud")
    if envelope.get("done") is not True or envelope.get("done_reason") != "stop":
        raise InferenceError(InferenceErrorKind.INCOMPLETE, "Ollama no confirmó el fin de la respuesta")
    for field in ("eval_count", "prompt_eval_count"):
        if field in envelope and (type(envelope[field]) is not int or envelope[field] < 0):
            raise InferenceError(InferenceErrorKind.INVALID_SCHEMA, f"Contador Ollama inválido: {field}")
    count = envelope.get("eval_count")
    if count is not None and count > profile.num_predict:
        raise InferenceError(InferenceErrorKind.OUTPUT_BUDGET, "Ollama excedió num_predict")
    input_count = envelope.get("prompt_eval_count")
    if input_count is not None and input_count + profile.num_predict > profile.num_ctx:
        raise InferenceError(InferenceErrorKind.INPUT_BUDGET, "La entrada observada no deja espacio para num_predict")
    message = envelope.get("message", {}) if endpoint == "/api/chat" else envelope
    if not isinstance(message, dict):
        raise InferenceError(InferenceErrorKind.INVALID_SCHEMA, "Mensaje Ollama inválido")
    content = message.get("content" if endpoint == "/api/chat" else "response")
    if not isinstance(content, str):
        raise InferenceError(InferenceErrorKind.INVALID_SCHEMA, "Ollama no devolvió texto de respuesta")
    reasoning = message.get("thinking", "")
    if not isinstance(reasoning, str):
        raise InferenceError(InferenceErrorKind.INVALID_SCHEMA, "Metadato thinking de Ollama inválido")
    try:
        output_bytes = len(content.encode("utf-8")) + len(reasoning.encode("utf-8"))
    except UnicodeEncodeError as exc:
        raise InferenceError(InferenceErrorKind.INVALID_JSON, "Texto Ollama fuera de UTF-8") from exc
    if output_bytes > max(4096, profile.num_predict * 32):
        raise InferenceError(InferenceErrorKind.OUTPUT_BUDGET, "Texto de salida Ollama demasiado grande")
    parsed = _parse_json(content)
    validate_schema(parsed, schema)
    return parsed


def _strip_bracket_tags(text: str) -> str:
    return re.sub(r"\[[^\]]+\]", "", str(text)).strip()


def _segment_text_in_range(segment: Any, start: float, end: float) -> str:
    if segment.words:
        parts: list[str] = []
        for word in segment.words:
            if word.end <= start or word.start >= end:
                continue
            text = _strip_bracket_tags(word.text)
            if text:
                parts.append(text)
        if parts:
            return re.sub(r"\s+", " ", " ".join(parts)).strip()
    return _strip_bracket_tags(segment.text)


def polish_clip_subtitles(
    client: OllamaClient,
    transcript: Transcript,
    start: float,
    end: float,
    *,
    warnings: list[str] | None = None,
    budget: RequestBudget | None = None,
) -> Transcript:
    selected: list[Any] = []
    originals: list[str] = []
    for segment in transcript.segments:
        if segment.end <= start or segment.start >= end:
            continue
        text = _segment_text_in_range(segment, start, end)
        if not text:
            continue
        selected.append(segment)
        originals.append(text)
    if not selected:
        return transcript

    numbered = "\n".join(f"{index}. {text}" for index, text in enumerate(originals, start=1))
    prompt = (
        f"Corrige exactamente {len(originals)} líneas de subtítulos de un clip de "
        f"{end - start:.1f} segundos en español de Chile.\n"
        "Respeta y corrige términos técnicos como UDP, FFmpeg, GitHub, Python, Linux, Fedora, "
        "WebSockets, APIs, Whisper, Ollama y repositorios. Conserva modismos chilenos y el sentido original.\n"
        "Añade tildes faltantes y signos de interrogación o exclamación cuando corresponda.\n"
        'Separa las palabras pegadas por Whisper, por ejemplo "porrisa" → "por risa", '
        '"aveces" → "a veces" y "osea" → "o sea". Conserva la cantidad de líneas y sus marcas de tiempo.\n'
        "Prohibido resumir, reordenar, cambiar la cantidad de líneas o inventar contenido. "
        f"Devuelve exactamente {len(originals)} líneas corregidas, en el mismo orden.\n"
        'Responde solo con JSON: {"lineas": ["texto 1", "texto 2", ...]}.\n\n'
        f"LÍNEAS NUMERADAS:\n{numbered}"
    )
    try:
        raw = client.generate(
            prompt,
            response_format=SUBTITLE_CORRECTION_FORMAT,
            system=SUBTITLE_CORRECTION_SYSTEM_PROMPT,
            role="subtitles",
            budget=budget,
        )
        corrected = raw.get("lineas", raw.get("lines"))
        if not isinstance(corrected, list) or len(corrected) != len(originals):
            return transcript
        cleaned = [re.sub(r"\s+", " ", str(line)).strip() for line in corrected]
        if any(not line for line in cleaned):
            return transcript
    except ClipError as exc:
        if warnings is not None:
            warnings.append(f"Se conservaron los subtítulos originales: {exc}")
        return transcript
    except RuntimeError:
        if warnings is not None:
            warnings.append("Se conservaron los subtítulos originales tras un fallo del corrector.")
        return transcript

    replacements = {id(segment): cleaned[index] for index, segment in enumerate(selected)}
    new_segments: list[Any] = []
    for segment in transcript.segments:
        correction = replacements.get(id(segment))
        if correction is None:
            new_segments.append(segment)
            continue
        tags = re.findall(r"\[[^\]]+\]", segment.text)
        base = _strip_bracket_tags(correction)
        text = f"{base} {' '.join(tags)}".strip() if tags else base
        new_segments.append(replace(segment, text=text))
    return Transcript(segments=new_segments, language=transcript.language, duration=transcript.duration)


def analyze_transcript(
    client: OllamaClient,
    transcript: Transcript,
    settings: ClipSettings,
    *,
    chunk_chars: int = 12000,
    style: str = "auto",
    warnings: list[str] | None = None,
) -> tuple[dict[str, Any], list[ClipCandidate]]:
    from .selection import select_clips

    result = select_clips(client, transcript, settings, chunk_chars=chunk_chars, style=style)
    if warnings is not None:
        warnings.extend(result.warnings)
    return result.summary, result.candidates


def selection_duration_guidance(settings: ClipSettings) -> str:
    ideal_min = max(settings.min_duration, 32)
    ideal_max = min(settings.max_duration, 50)
    ideal = (
        f"El rango ideal es entre {ideal_min:g} y {ideal_max:g} segundos para incluir gancho, explicación y cierre. "
        if ideal_min <= ideal_max else ""
    )
    short = (
        "Usa 25–28 segundos solo cuando la idea completa realmente dure eso. "
        if settings.min_duration <= 25 and settings.max_duration >= 28 else ""
    )
    return ideal + short + "Empieza y termina en fronteras de oración. Respeta la duración natural de la idea."


def selection_prompt(
    transcript: Transcript, settings: ClipSettings, *, style: str = "auto", compact: bool = False,
) -> str:
    gaming_note = (
        "Para gaming: cada clip debe contener Tensión, Clímax y Reacción completos; prioriza sonido de acción "
        "y exclamaciones sobre cantidad de palabras.\n"
        if style == "gaming"
        else ""
    )
    extra_fields = "" if compact else "rank, score_total (1-100), subestilo, gancho_3s, razonamiento_editorial y evidencia_acustica_visual. "
    bounds = (
        f" Intervalo de este bloque: {transcript.segments[0].start:.3f} a "
        f"{transcript.segments[-1].end:.3f} segundos absolutos."
        if transcript.segments else ""
    )
    return (
        f"Selecciona hasta {settings.clip_count} clips de la siguiente transcripción.\n"
        f"PERFIL EDITORIAL ({style}): {style_prompt(style)}\n"
        f"Duración total: {transcript.total_duration():.1f} segundos. Idioma: {transcript.language or 'detectar'}."
        f"{bounds}\n"
        f"Cada clip debe durar entre {settings.min_duration:.0f} y {settings.max_duration:.0f} segundos.\n"
        f"{selection_duration_guidance(settings)}\n"
        f"{gaming_note}{SOCIAL_RULES}\n"
        "Elige momentos con gancho, tensión, humor, revelación, consejo práctico o cierre memorable. "
        "Cada clip debe entenderse sin contexto previo. No inventes contenido que no esté en la transcripción.\n"
        "Devuelve 'resumen' con: general (2-4 frases), temas (3-6 palabras clave), tono y audiencia.\n"
        "Devuelve 'estilo_aplicado' y 'clips' con: inicio y fin en segundos decimales dentro de la duración total, "
        "titulo (máximo 70 caracteres, gancho), descripcion (1-2 frases lista para publicar), "
        "tags (5-8 palabras clave sin #), razon (por qué puede viralizarse), score (0 a 1), "
        f"{extra_fields}hook_visual_pantalla (4-5 palabras), titulo_corto, "
        "descripcion_redes (gancho, solución y CTA específico) y hashtags (4-5 sin #).\n"
        "Usa las etiquetas [PAUSA x.xs], [ÉNFASIS ALTO] y [REACCIÓN/RISAS] como evidencia.\n\n"
        "TRANSCRIPCIÓN CON MARCAS DE TIEMPO [inicio-fin]:\n"
        f"{format_transcript(transcript)}\n\n"
        "Responde solo con el JSON solicitado."
    )


def ranking_prompt(
    candidates: list[ClipCandidate],
    settings: ClipSettings,
    language: str | None,
) -> str:
    return (
        f"Del siguiente listado de candidatos elige los {settings.clip_count} mejores clips para redes sociales.\n"
        f"Idioma: {language or 'detectar'}. Duración deseada: {settings.min_duration:.0f}-{settings.max_duration:.0f} segundos.\n"
        f"{SOCIAL_RULES}Debes devolver exactamente el mismo esquema JSON: resumen general del video completo y clips con "
        "inicio, fin, titulo, descripcion, tags, razon y score. Puedes ajustar ligeramente los tiempos "
        "para mejorar el gancho, sin salir de los límites de duración. Elimina duplicados.\n\n"
        f"CANDIDATOS:\n{json.dumps([item.to_dict() for item in candidates], ensure_ascii=False, separators=(',', ':'))}\n\n"
        "Responde solo con el JSON solicitado."
    )


def chunk_transcript(transcript: Transcript, max_chars: int) -> list[Transcript]:
    chunks: list[Transcript] = []
    current: list[Any] = []
    size = 0
    for segment in transcript.segments:
        length = len(segment.text) + 24
        if current and size + length > max_chars:
            chunks.append(Transcript(current, transcript.language, transcript.duration))
            current = []
            size = 0
        current.append(segment)
        size += length
    if current:
        chunks.append(Transcript(current, transcript.language, transcript.duration))
    return chunks or [transcript]


def format_transcript(transcript: Transcript) -> str:
    lines: list[str] = []
    for segment in transcript.segments:
        text = re.sub(r"\s+", " ", segment.text).strip()
        if text:
            lines.append(f"[{segment.start:.1f}-{segment.end:.1f}] {text}")
    return "\n".join(lines)


def _parse_json(text: str) -> dict[str, Any]:
    cleaned = text.strip()
    fenced = re.fullmatch(r"```(?:json)?[ \t]*\r?\n(.*)\r?\n```", cleaned, flags=re.DOTALL | re.IGNORECASE)
    parsed = strict_json(fenced[1] if fenced else cleaned)
    try:
        json.dumps(parsed, ensure_ascii=False).encode("utf-8")
    except UnicodeEncodeError as exc:
        raise InferenceError(InferenceErrorKind.INVALID_JSON, "Contenido JSON fuera de UTF-8") from exc
    return parsed
