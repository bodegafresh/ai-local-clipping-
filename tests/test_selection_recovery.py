from __future__ import annotations

import json
import unittest
from unittest.mock import patch

from clipper.inference import InferenceError, InferenceErrorKind as Kind
from clipper.ollama import OllamaClient
from clipper.schema import ClipSettings, Segment, Transcript, Word, publication_fields
from clipper.selection import RecoveryAction, RecoveryPolicy, plan_blocks, recovery_action, select_clips


TOPIC = "Separa las dependencias para poder probar el servicio con un ejemplo reproducible de arquitectura y comprobar la interacción entre sus componentes sin cambiar su contrato. "


def transcript_at(*starts):
    return Transcript([Segment(start, start + 20, TOPIC * 3) for start in starts], "es", starts[-1] + 20)


def proposal(start, end, score=0.8):
    return {"inicio": start, "fin": end, "titulo": "Separa tus dependencias", "descripcion": "Te muestro el contrato.",
            "tags": ["arquitectura", "python"], "razon": "Demostración técnica", "score": score}


def reply(*clips, reason="stop", topics=("software",)):
    payload = {"resumen": {"general": "Ejemplos de arquitectura", "temas": list(topics),
                           "tono": "educativo", "audiencia": "devs"}, "clips": list(clips)}
    return {"done": True, "done_reason": reason, "response": json.dumps(payload)}


def http(status):
    return InferenceError(Kind.HTTP, f"HTTP {status}", http_status=status)


class Clock:
    def __init__(self):
        self.now = 100.0
        self.waits = []

    def __call__(self):
        return self.now

    def sleep(self, duration):
        self.waits.append(duration)
        self.now += duration


class ScriptedTransport:
    def __init__(self, responses=(), *, tags=None):
        self.responses = iter(responses)
        self.tags = tags
        self.calls = []

    def request(self, endpoint, payload, deadline, limit):
        self.calls.append((endpoint, payload, deadline))
        if endpoint == "/api/tags":
            if self.tags is not None:
                raise self.tags
            return {"models": [{"name": "text:latest"}]}
        if endpoint == "/api/show":
            return {"capabilities": ["completion"]}
        response = next(self.responses)
        if callable(response):
            return response(deadline)
        if isinstance(response, BaseException):
            raise response
        return response

    @property
    def generations(self):
        return [(payload, cutoff) for endpoint, payload, cutoff in self.calls if endpoint == "/api/generate"]


class SelectionRecoveryTests(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        self.env = patch.dict("os.environ", {}, clear=True)
        self.env.start()
        self.addCleanup(self.env.stop)

    def run_selection(
        self, transcript, replies=(), *, count=2, chunk_chars=650, policy=RecoveryPolicy(), min_words=None, tags=None,
    ):
        self.client = OllamaClient("localhost", "text")
        self.transport = ScriptedTransport(replies, tags=tags)
        self.client.transport = self.transport
        return select_clips(
            self.client, transcript, ClipSettings(count, 10, 20),
            chunk_chars=chunk_chars, style="educar", policy=policy,
            min_words=min_words, clock=self.clock, sleeper=self.clock.sleep,
        )

    def test_classification_contract(self):
        for status in (408, 429, 500, 503):
            self.assertIs(recovery_action(http(status)), RecoveryAction.RETRY)
        for status in (400, 401, 403, 404):
            self.assertIs(recovery_action(http(status)), RecoveryAction.PERMANENT)
        for kind in (Kind.INVALID_JSON, Kind.INVALID_SCHEMA):
            self.assertIs(recovery_action(InferenceError(kind, "")), RecoveryAction.REPAIR)
        for kind in (Kind.INPUT_BUDGET, Kind.OUTPUT_BUDGET, Kind.TRUNCATED):
            self.assertIs(recovery_action(InferenceError(kind, "")), RecoveryAction.SPLIT)

    def test_late_timeout_preserves_llm_and_fills_from_failed_range(self):
        def expire(cutoff):
            self.clock.now = cutoff
            raise InferenceError(Kind.TIMEOUT, "timeout")

        selection = self.run_selection(
            transcript_at(60, 90), [reply(proposal(60, 80)), expire],
            policy=RecoveryPolicy(12, 1),
        )
        first, second = selection.candidates
        self.assertEqual((first.start, first.end, first.reason), (60, 80, "Demostración técnica"))
        self.assertEqual((second.start, second.end), (90, 110))
        self.assertIn("FALLBACK_HEURISTICO", second.reason)
        self.assertIn("Cuéntame", publication_fields(second)["descripcion_sin_link"])
        self.assertTrue(any("RESULTADO_DEGRADADO" in warning for warning in selection.warnings))
        self.assertEqual(len(self.transport.generations), 2)
        self.assertLess(self.transport.generations[0][1], self.transport.generations[1][1])

    def test_exhausted_global_budget_skips_pending_blocks_and_ranking(self):
        def expire(cutoff):
            self.clock.now = 102.0
            raise InferenceError(Kind.TIMEOUT, "timeout")

        selection = self.run_selection(transcript_at(60, 90, 120), [expire], policy=RecoveryPolicy(2, 3))
        self.assertEqual(len(self.transport.generations), 1)
        self.assertEqual(self.clock.waits, [])
        self.assertTrue(any("presupuesto temporal de selección" in warning for warning in selection.warnings))
        self.assertTrue(all("FALLBACK_HEURISTICO" in clip.reason for clip in selection.candidates))

    def test_unavailable_service_recovers_without_generation(self):
        selection = self.run_selection(transcript_at(60, 90), tags=InferenceError(Kind.CONNECTION, "conexión caída"))
        self.assertFalse(selection.model_ready)
        self.assertEqual([path for path, _, _ in self.transport.calls], ["/api/tags"] * 3)
        self.assertEqual(len(self.clock.waits), 2)
        self.assertEqual(len(selection.candidates), 2)
        self.assertTrue(any("conexión caída" in warning for warning in selection.warnings))

    def test_permanent_failure_and_interrupt_do_not_retry(self):
        for error in (http(403), http(404), KeyboardInterrupt(), RuntimeError("error del código")):
            with self.subTest(error=type(error).__name__), self.assertRaises(type(error)):
                self.run_selection(transcript_at(60), [error], count=1)
            self.assertEqual(len(self.transport.generations), 1)
            self.assertEqual(self.clock.waits, [])

    def test_missing_model_ends_before_generation(self):
        class MissingModel(ScriptedTransport):
            def request(self, endpoint, payload, deadline, limit):
                if endpoint == "/api/tags":
                    return {"models": []}
                raise AssertionError(f"Sonda no esperada: {endpoint}")

        client = OllamaClient("localhost", "text")
        client.transport = MissingModel()
        with self.assertRaises(InferenceError) as error:
            select_clips(client, transcript_at(60), ClipSettings(1, 10, 20), clock=self.clock)
        self.assertEqual(error.exception.kind, Kind.CAPABILITY)

    def test_overload_retries_with_bounded_backoff(self):
        selection = self.run_selection(transcript_at(60), [http(429), http(503), reply(proposal(60, 80))], count=1)
        self.assertEqual(len(self.transport.generations), 3)
        self.assertEqual(len(self.clock.waits), 2)
        self.assertTrue(0.4 <= self.clock.waits[0] <= 0.6)
        self.assertTrue(0.8 <= self.clock.waits[1] <= 1.2)
        self.assertEqual(selection.candidates[0].reason, "Demostración técnica")

    def test_invalid_json_repairs_once_then_uses_heuristic(self):
        invalid = {"done": True, "done_reason": "stop", "response": "{error"}
        selection = self.run_selection(transcript_at(60), [invalid, invalid], count=1)
        self.assertEqual(len(self.transport.generations), 2)
        repaired = self.transport.generations[1][0]
        self.assertIn("todas las claves requeridas", repaired["prompt"])
        self.assertNotIn("razonamiento_editorial", repaired["format"]["properties"]["clips"]["items"]["properties"])
        self.assertIn("FALLBACK_HEURISTICO", selection.candidates[0].reason)

    def test_truncation_subdivides_and_keeps_both_children(self):
        selection = self.run_selection(
            transcript_at(60, 85),
            [reply(proposal(64, 79), reason="length"), reply(proposal(60, 80)), reply(proposal(85, 105)), http(400)],
            chunk_chars=2000,
        )
        self.assertEqual([(item.start, item.end) for item in selection.candidates], [(60, 80), (85, 105)])
        self.assertEqual(len(self.transport.generations), 4)
        self.assertIn("subdividido por truncated", selection.warnings[0])
        self.assertIn("ranking determinista", selection.warnings[-1])
        for (payload, _), (start, stop) in zip(self.transport.generations[1:3], [(60, 80), (85, 105)]):
            self.assertIn(f"bloque: {start:.3f} a {stop:.3f}", payload["prompt"])

    def test_format_downgrade_and_retries_share_wire_quota(self):
        unsupported = InferenceError(Kind.SCHEMA_UNSUPPORTED, "formato no admitido", http_status=400)
        selection = self.run_selection(transcript_at(60), [unsupported, http(503), http(503)], count=1)
        self.assertEqual(len(self.transport.generations), 3)
        self.assertEqual(self.transport.generations[1][0]["format"], "json")
        self.assertEqual(self.transport.generations[2][0]["format"], "json")
        self.assertIn("FALLBACK_HEURISTICO", selection.candidates[0].reason)

    def test_ranking_failure_retries_and_keeps_candidates_and_topics(self):
        selection = self.run_selection(
            transcript_at(60, 90),
            [reply(proposal(60, 80), topics=("python",)), reply(proposal(90, 110), topics=("rust",)), http(503), http(503)],
        )
        self.assertEqual([(item.start, item.end) for item in selection.candidates], [(60, 80), (90, 110)])
        self.assertEqual(selection.summary["temas"], ["python", "rust"])
        self.assertEqual(len(self.transport.generations), 4)
        self.assertTrue(any("ranking determinista" in warning for warning in selection.warnings))

    def test_overlapping_candidates_and_invented_rank_are_removed(self):
        source = Transcript([Segment(start, start + 10, TOPIC) for start in (0, 10, 20, 30, 100)], "es", 110)
        selection = self.run_selection(
            source, [reply(proposal(10, 29.8)), reply(proposal(20, 36)), reply(proposal(80, 95))],
            count=1, chunk_chars=760,
        )
        self.assertEqual(selection.candidates[0].start, 10)
        self.assertIn("ranking determinista", " ".join(selection.warnings))
        ranking_input = self.transport.generations[-1][0]["prompt"].split("CANDIDATOS:\n", 1)[1]
        self.assertEqual(len(json.loads(ranking_input.split("\n\n", 1)[0])), 1)

    def test_zero_llm_candidates_and_invalid_heuristics(self):
        empty = self.run_selection(Transcript([Segment(0, 20, "eh em ya")], "es", 20), [reply()], count=1)
        self.assertEqual(empty.candidates, [])
        filled = self.run_selection(transcript_at(60), [reply()], count=1)
        self.assertEqual(len(filled.candidates), 1)
        self.assertIn("FALLBACK_HEURISTICO", filled.candidates[0].reason)

    def test_quality_threshold_applies_to_heuristics(self):
        source = Transcript([Segment(0, 20, "probando audio " + TOPIC * 3), Segment(60, 80, TOPIC)], "es", 80)
        result = self.run_selection(source, [reply()], count=2, min_words=12, chunk_chars=2000)
        self.assertEqual(len(result.candidates), 1)
        self.assertGreaterEqual(result.candidates[0].start, 40)


class BlockPlanningTests(unittest.TestCase):
    def test_root_blocks_are_stable_and_overlap_within_char_limit(self):
        source = Transcript([Segment(start, start + 10, TOPIC) for start in (0, 10, 20, 30, 40)])
        blocks = plan_blocks(source, 760, overlap_seconds=15)
        self.assertEqual([item.id for item in blocks], ["1", "2"])
        self.assertLess(blocks[1].start, blocks[1].core_range[0])
        self.assertTrue(all(sum(len(segment.text) + 24 for segment in item.segments) <= 760 for item in blocks))
        self.assertEqual(blocks, plan_blocks(source, 760, overlap_seconds=15))

    def test_long_segment_splits_at_word_timestamps(self):
        words = [Word(index / 10, (index + 1) / 10, "programacion") for index in range(180)]
        source = Transcript([Segment(0, 18, " ".join(word.text for word in words), words)], "es", 18)
        blocks = plan_blocks(source, 650, overlap_seconds=0)
        self.assertGreater(len(blocks), 1)
        preserved = [word for block in blocks for segment in block.core for word in segment.words]
        self.assertEqual(words, preserved)
        self.assertEqual(blocks[0].start, 0)
        self.assertEqual(blocks[-1].end, 18)

    def test_untimed_fragment_keeps_original_bounds(self):
        source = Transcript([Segment(60, 80, TOPIC * 12)], "es", 80)
        blocks = plan_blocks(source, 450, overlap_seconds=15)
        self.assertGreater(len(blocks), 3)
        self.assertTrue(all((block.start, block.end) == (60, 80) for block in blocks))
