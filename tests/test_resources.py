import json
import unittest
from unittest.mock import patch

from clipper.cli import build_parser
from clipper.inference import InferenceError, InferenceErrorKind as Kind, _http_error_kind, resolve_profiles
from clipper.ollama import OllamaClient
from clipper.resources import snapshot_resources
from clipper.schema import ClipSettings
from clipper.selection import select_clips
from clipper.telemetry import RunTelemetry
from test_selection_recovery import ScriptedTransport, proposal, reply, transcript_at


class ResourceTests(unittest.TestCase):
    def test_keep_alive_precedence_wire_value_and_cache_compatibility(self):
        args = build_parser().parse_args(["source.mp4", "--ollama-keep-alive", "0", "--render-workers", "1"])
        env = {"CLIPS_OLLAMA_KEEP_ALIVE": "30s", "CLIPS_OLLAMA_VISION_KEEP_ALIVE": "15s"}
        with patch.dict("os.environ", env, clear=True):
            client = OllamaClient("localhost", "text", overrides={"keep_alive": args.ollama_keep_alive})
            transport = ScriptedTransport([reply()])
            client.transport = transport
            client._models = {"text": "existing-digest"}
            client.generate("fragmento")
        self.assertEqual(transport.generations[0][0]["keep_alive"], 0)
        self.assertNotIn("keep_alive", client.cache_identity("selector")["profile"])
        profiles = resolve_profiles(env, {})
        self.assertEqual((profiles["editorial"].keep_alive, profiles["vision"].keep_alive), ("30s", "15s"))
        for invalid in ("-1", "24h1m", "25h", "unspecified"):
            with self.subTest(invalid=invalid), self.assertRaises(InferenceError):
                resolve_profiles({}, {"keep_alive": invalid})

    def test_oom_avoids_more_requests_and_preserves_candidates(self):
        self.assertIs(_http_error_kind(500, b"HIP error: hipErrorOutOfMemory"), Kind.RESOURCE_EXHAUSTED)
        self.assertIs(_http_error_kind(503, b"temporarily busy"), Kind.HTTP)
        telemetry = RunTelemetry()
        client = OllamaClient("localhost", "text", telemetry=telemetry)
        client.transport = ScriptedTransport([
            reply(proposal(0, 18)), InferenceError(Kind.RESOURCE_EXHAUSTED, "LLM OOM"),
        ])
        result = select_clips(client, transcript_at(0, 35, 70), ClipSettings(2, 10, 20),
                              chunk_chars=650, overlap_seconds=0, style="educar")
        self.assertEqual(len(client.transport.generations), 2)
        self.assertTrue(any(clip.start == 0 for clip in result.candidates))
        self.assertTrue(any("sin memoria" in warning for warning in result.warnings))
        self.assertEqual(telemetry.report("degraded", exit_code=0)["counters"]["by_reason"]
                         ["block_failed"]["resource_exhausted"], 2)

    def test_snapshot_separates_local_resources_and_redacts_ollama_metadata(self):
        client = OllamaClient("localhost")
        data = {"models": [
            {"name": "qwen3:4b", "size": 100, "size_vram": 80, "context_length": 8192, "path": "/secret"},
            {"name": "https://user:token@host/path", "size_vram": False},
        ]}
        with patch.object(client, "runtime_snapshot", return_value=data) as probe:
            snapshot = snapshot_resources(client, "after_selector")
        probe.assert_called_once_with("/api/ps", timeout=2)
        self.assertEqual(snapshot["ollama_models"][0]["size_vram_bytes"], 80)
        self.assertIsNone(snapshot["ollama_models"][1]["size_vram_bytes"])
        self.assertNotIn("secret", json.dumps(snapshot))
        self.assertNotIn("token", json.dumps(snapshot))
        with patch.object(client, "runtime_snapshot", side_effect=InferenceError(Kind.TIMEOUT, "secret")):
            snapshot = snapshot_resources(client, "after_selector")
        self.assertEqual(snapshot["ollama_status"], "timeout")
        self.assertIsNone(snapshot["ollama_models"])
