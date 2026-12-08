from __future__ import annotations

from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from threading import Event, Thread
from time import monotonic
import unittest
from unittest.mock import patch

from clipper.cli import build_parser
from clipper.inference import (
    InferenceError,
    InferenceErrorKind as ErrorKind,
    InferenceProfile,
    OllamaTransport,
    PROFILE_FIELDS,
    resolve_profiles,
)
from clipper.ollama import OllamaClient, analyze_transcript, polish_clip_subtitles
from clipper.schema import ClipSettings, Segment, Transcript
from clipper.vision import find_vision_model


SELECTION = {
    "resumen": {"general": "Prueba", "temas": ["software"], "tono": "educativo", "audiencia": "devs"},
    "clips": [],
}
VISION = {"score_visual": 78, "start_ajustado": 10, "end_ajustado": 30}
SHOW = {"capabilities": ["completion"]}


def generated(content=SELECTION, **envelope):
    return {"done": True, "done_reason": "stop", "response": json.dumps(content), **envelope}


class FakeOllama:
    def __init__(self, responses, *, capabilities=None):
        self.responses = iter(responses)
        self.capabilities = capabilities or {"text:latest": SHOW}
        self.calls = []

    def request(self, endpoint, payload, deadline, limit):
        self.calls.append((endpoint, payload, deadline, limit))
        if endpoint == "/api/tags":
            return {"models": [{"name": name, "digest": f"digest:{name}"} for name in self.capabilities]}
        if endpoint == "/api/show":
            return self.capabilities[payload["model"]]
        response = next(self.responses)
        if isinstance(response, Exception):
            raise response
        return response

    @property
    def generation(self):
        return [(payload, deadline) for endpoint, payload, deadline, _ in self.calls
                if endpoint in ("/api/generate", "/api/chat")]


class ProfileTests(unittest.TestCase):
    def test_profile_precedence_and_cli_flags(self):
        args = build_parser().parse_args(["video.mp4", "--ollama-timeout", "22", "--ollama-repeat-penalty", "1.15"])
        overrides = {key: getattr(args, f"ollama_{key}") for key in PROFILE_FIELDS}
        profiles = resolve_profiles(
            {"CLIPS_OLLAMA_TIMEOUT": "300", "CLIPS_OLLAMA_VISION_TIMEOUT": "45",
             "CLIPS_OLLAMA_NUM_PREDICT": "900", "CLIPS_OLLAMA_VISION_NUM_PREDICT": "512"},
            overrides,
        )
        self.assertEqual(profiles["vision"].timeout, 22)
        self.assertEqual(profiles["vision"].num_predict, 512)
        self.assertEqual(profiles["vision"].repeat_penalty, 1.15)
        self.assertEqual(profiles["selector"].num_predict, 900)
        self.assertEqual(profiles["ranking"].temperature, 0.1)

    def test_invalid_values_fail_before_network(self):
        for key, value in (("timeout", "nan"), ("num_predict", "-1"), ("num_predict", "4097"),
                           ("num_ctx", "4096"), ("temperature", "-0.01"), ("repeat_penalty", "0")):
            with self.subTest(key=key, value=value), self.assertRaises(InferenceError) as error:
                resolve_profiles({}, {key: value})
            self.assertEqual(error.exception.kind, ErrorKind.CONFIGURATION)

    def test_integer_limits_cannot_be_boolean(self):
        with self.assertRaises(ValueError):
            InferenceProfile(num_predict=True)
        with self.assertRaises(InferenceError):
            resolve_profiles({}, {"num_predict": 2.5})


class OllamaClientTests(unittest.TestCase):
    def setUp(self):
        self.env = patch.dict("os.environ", {}, clear=True)
        self.env.start()
        self.addCleanup(self.env.stop)

    def client(self, replies, *, capabilities=None, **kwargs):
        client = OllamaClient("localhost:11434", "text", **kwargs)
        client.transport = FakeOllama(replies, capabilities=capabilities)
        client.check_model()
        return client

    def test_all_roles_have_finite_wire_budgets(self):
        capabilities = {
            "text:latest": SHOW,
            "vl": {"capabilities": ["completion", "vision"], "thinking": {"values": [True, False]}},
        }
        client = self.client(
            [generated(), generated(), generated({"lineas": ["Corrige esta prueba"]}),
             generated(), {"done": True, "done_reason": "stop", "message": {"content": json.dumps(VISION)}}],
            capabilities=capabilities,
        )
        client.generate("selección")
        client.generate("ranking", role="ranking")
        original = Transcript([Segment(0, 6, "Crrige esta prueba")])
        polished = polish_clip_subtitles(client, original, 0, 6)
        self.assertEqual(polished.segments[0].text, "Corrige esta prueba")
        client.generate("editorial", role="editorial")
        self.assertEqual(client.chat_with_images("vl", "layout", ["image"]), VISION)
        payloads = [payload for payload, _ in client.transport.generation]
        options = [item["options"] for item in payloads]
        self.assertEqual([item["num_predict"] for item in options], [4096, 4096, 1024, 768, 768])
        self.assertEqual([item["temperature"] for item in options], [0.2, 0.1, 0.1, 0.2, 0.1])
        self.assertTrue(all(item["repeat_penalty"] == 1.1 for item in options))
        self.assertEqual(options[-1]["num_ctx"], 8192)
        self.assertTrue(all(item["stream"] is False for item in payloads))
        self.assertTrue(all(isinstance(item["format"], dict) for item in payloads))
        self.assertNotIn("think", payloads[0])
        self.assertIs(payloads[-1]["think"], False)

    def test_capabilities_cached_and_model_context_used(self):
        capabilities = {"text:latest": {"capabilities": ["completion", "thinking"],
            "details": {"family": "qwen3"},
            "model_info": {"general.architecture": "qwen3", "qwen3.context_length": 8192}}}
        client = self.client([generated(), generated()], capabilities=capabilities)
        client.generate("primero")
        client.generate("segundo")
        names = [endpoint for endpoint, *_ in client.transport.calls]
        self.assertEqual(names.count("/api/show"), 1)
        for payload, _ in client.transport.generation:
            self.assertEqual(payload["options"]["num_ctx"], 8192)
            self.assertIs(payload["think"], False)
            self.assertEqual(payload["model"], "text:latest")

    def test_vision_uses_capabilities_even_without_name_hint(self):
        client = self.client([], capabilities={"text:latest": SHOW, "qwen3-vl": SHOW,
                                               "custom": {"capabilities": ["vision", "completion"]}})
        self.assertEqual(find_vision_model(client), "custom")
        with self.assertRaises(InferenceError) as error:
            find_vision_model(client, "qwen3-vl")
        self.assertEqual(error.exception.kind, ErrorKind.CAPABILITY)

    def test_thinking_named_levels_are_not_boolean_controls(self):
        capabilities = {"text:latest": {"capabilities": ["completion", "thinking"],
                                       "thinking": {"values": ["low", "medium", "high"]}}}
        client = self.client([generated()], capabilities=capabilities)
        client.generate("prueba")
        self.assertNotIn("think", client.transport.generation[0][0])
        with self.assertRaises(InferenceError) as error:
            self.client([], capabilities=capabilities, overrides={"thinking": "require-off"})
        self.assertEqual(error.exception.kind, ErrorKind.CAPABILITY)

    def test_require_off_accepts_models_explicitly_without_thinking(self):
        capabilities = {"text:latest": {"thinking": {"values": [False]}}}
        client = self.client([generated()], capabilities=capabilities, overrides={"thinking": "require-off"})
        client.generate("prueba")
        self.assertNotIn("think", client.transport.generation[0][0])

    def test_rejects_model_without_completion(self):
        with self.assertRaises(InferenceError) as error:
            self.client([], capabilities={"text:latest": {"capabilities": ["embedding"]}})
        self.assertEqual(error.exception.kind, ErrorKind.CAPABILITY)

    def test_model_default_omits_think_even_for_boolean_models(self):
        capabilities = {"text:latest": {"capabilities": ["completion", "thinking"],
                                       "thinking": {"values": [False, True]}}}
        client = self.client([generated()], capabilities=capabilities, overrides={"thinking": "model-default"})
        client.generate("prueba")
        self.assertNotIn("think", client.transport.generation[0][0])

    def test_json_fallback_preserves_deadline_and_validation(self):
        rejected = InferenceError(ErrorKind.SCHEMA_UNSUPPORTED, "schema no soportado", http_status=400)
        client = self.client([rejected, generated(), generated({"clips": []})])
        self.assertEqual(client.generate("prueba"), SELECTION)
        with self.assertRaises(InferenceError) as error:
            client.generate("prueba 2")
        self.assertEqual(error.exception.kind, ErrorKind.INVALID_SCHEMA)
        attempts = client.transport.generation
        self.assertEqual(attempts[0][1], attempts[1][1])
        self.assertEqual([item[0]["format"] for item in attempts[1:]], ["json", "json"])
        self.assertIn("cumpla este esquema", attempts[1][0]["prompt"])
        self.assertEqual([item.status for item in client.metrics], ["schema_unsupported", "ok", "invalid_schema"])
        self.assertEqual(len(client.warnings), 1)

    def test_unrelated_http_failure_does_not_retry(self):
        client = self.client([InferenceError(ErrorKind.HTTP, "HTTP 500", http_status=500)])
        with self.assertRaises(InferenceError):
            client.generate("prueba")
        self.assertEqual(len(client.transport.generation), 1)
        self.assertEqual(client.metrics[0].http_status, 500)

    def test_rejects_truncated_incomplete_invalid_or_oversized_content(self):
        cases = [
            (generated(done_reason="length"), ErrorKind.TRUNCATED),
            (generated(done=False), ErrorKind.INCOMPLETE),
            (generated(done_reason="missing"), ErrorKind.INCOMPLETE),
            (generated(done=1), ErrorKind.INCOMPLETE),
            (generated(done_reason=None), ErrorKind.INCOMPLETE),
            (generated(response="texto previo {}"), ErrorKind.INVALID_JSON),
            (generated(response='{"a": NaN}'), ErrorKind.INVALID_JSON),
            (generated(response='{"a": 1e999}'), ErrorKind.INVALID_JSON),
            (generated(response='{"a":1,"a":2}'), ErrorKind.INVALID_JSON),
            (generated(response='{"a":"\\ud800"}'), ErrorKind.INVALID_JSON),
            (generated({"resumen": {}, "clips": []}), ErrorKind.INVALID_SCHEMA),
            (generated(eval_count=4097), ErrorKind.OUTPUT_BUDGET),
            (generated(eval_count=True), ErrorKind.INVALID_SCHEMA),
            (generated(prompt_eval_count=-1), ErrorKind.INVALID_SCHEMA),
            (generated(thinking="a" * 132_000), ErrorKind.OUTPUT_BUDGET),
            (generated(prompt_eval_count=16_383), ErrorKind.INPUT_BUDGET),
        ]
        for reply, kind in cases:
            with self.subTest(kind=kind, fields=reply.keys()):
                client = self.client([reply])
                with self.assertRaises(InferenceError) as error:
                    client.generate("prueba")
                self.assertEqual(error.exception.kind, kind)
                self.assertEqual(client.metrics[0].status, kind.value)

    def test_optional_metrics_and_conversion(self):
        seen = []
        client = self.client([
            generated(load_duration=500_000_000, prompt_eval_count=48, prompt_eval_duration=250_000_000,
                      eval_count=12, eval_duration=2_000_000_000, total_duration=3_000_000_000),
            generated(),
        ], on_metrics=seen.append)
        client.generate("primero")
        client.generate("segundo")
        first, second = seen
        self.assertEqual(first.model_digest, "digest:text:latest")
        self.assertEqual((first.load_seconds, first.prompt_tokens, first.prompt_seconds), (0.5, 48, 0.25))
        self.assertEqual((first.output_tokens, first.tokens_per_second, first.total_seconds), (12, 6.0, 3.0))
        self.assertIsNone(second.tokens_per_second)

    def test_excessive_input_never_sent(self):
        client = self.client([])
        with self.assertRaises(InferenceError) as error:
            client.generate("contenido " * 4500)
        self.assertEqual(error.exception.kind, ErrorKind.INPUT_BUDGET)
        self.assertEqual(client.transport.generation, [])

    def test_oversized_ranking_uses_existing_candidates_and_warns(self):
        first = {"inicio": 0, "fin": 18, "titulo": "Primero", "descripcion": "", "tags": [], "razon": "a" * 9000, "score": 0.9}
        second = {**first, "inicio": 20, "fin": 38, "titulo": "Segundo", "score": 0.8}
        client = self.client([generated({**SELECTION, "clips": [first]}), generated({**SELECTION, "clips": [second]})])
        with patch.dict(client.profiles, {"ranking": InferenceProfile(num_ctx=5120, num_predict=2048)}):
            transcript = Transcript([Segment(0, 18, "a" * 900), Segment(20, 38, "b" * 900)], "es", 38)
            warnings = []
            summary, candidates = analyze_transcript(
                client, transcript, ClipSettings(2, 10, 20), chunk_chars=1000, style="educar", warnings=warnings
            )
        self.assertEqual(len(client.transport.generation), 2)
        self.assertEqual([candidate.start for candidate in candidates], [0, 20])
        self.assertEqual(summary["estilo_aplicado"], "educar")
        self.assertIn("ranking determinista", warnings[0])


@contextmanager
def server_for(respond):
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            respond(self)

        def log_message(self, *args):
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}"
        finally:
            server.shutdown()
            thread.join()


class OllamaTransportTests(unittest.TestCase):
    def request(self, respond, *, budget=2.0, limit=4096):
        with server_for(respond) as host:
            return OllamaTransport(host).request("/api/tags", None, monotonic() + budget, limit)

    def test_wall_timeout_interrupts_trickling_body(self):
        disconnected = Event()

        def slow(response):
            response.send_response(200)
            response.send_header("Content-Length", "100")
            response.end_headers()
            tick = Event()
            for _ in range(100):
                try:
                    response.wfile.write(b" ")
                    response.wfile.flush()
                except OSError:
                    disconnected.set()
                    break
                tick.wait(0.03)

        started = monotonic()
        with self.assertRaises(InferenceError) as error:
            self.request(slow, budget=0.35)
        self.assertEqual(error.exception.kind, ErrorKind.TIMEOUT)
        self.assertLess(monotonic() - started, 1.5)
        self.assertTrue(disconnected.wait(1))

    def test_http_schema_detection_does_not_expose_body(self):
        def send(response):
            raw = b'{"error":"json: cannot unmarshal object into Go struct field request.format of type string"}'
            response.send_response(400)
            response.send_header("Content-Length", str(len(raw)))
            response.end_headers()
            response.wfile.write(raw)

        with self.assertRaises(InferenceError) as error:
            self.request(send)
        self.assertEqual(error.exception.kind, ErrorKind.SCHEMA_UNSUPPORTED)
        self.assertEqual(error.exception.http_status, 400)
        self.assertNotIn("unmarshal", str(error.exception))

    def test_bounded_response_without_content_length(self):
        def send(response):
            response.send_response(200)
            response.end_headers()
            response.wfile.write(b"x" * 200)

        with self.assertRaises(InferenceError) as error:
            self.request(send, limit=64)
        self.assertEqual(error.exception.kind, ErrorKind.OUTPUT_BUDGET)

    def test_short_http_body_even_if_it_parses(self):
        def send(response):
            response.send_response(200)
            response.send_header("Content-Length", "100")
            response.end_headers()
            response.wfile.write(b"{}")

        with self.assertRaises(InferenceError) as error:
            self.request(send)
        self.assertEqual(error.exception.kind, ErrorKind.INCOMPLETE)
