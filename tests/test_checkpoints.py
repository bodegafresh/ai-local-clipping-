from dataclasses import asdict
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from clipper.checkpoints import Checkpoints, destination_lock
from clipper.media_checkpoints import valid_files, validated_transcript
from clipper.ollama import OllamaClient
from clipper.schema import ClipError, ClipSettings, Segment, Transcript
from clipper.selection import select_clips
from test_selection_recovery import Clock, ScriptedTransport, proposal, reply, transcript_at


class CheckpointsTests(unittest.TestCase):
    def test_raw_reuse_resume_force_and_damage(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            key = {"source": "video"}
            cache = Checkpoints(root)
            cache.put("transcript", key, {"test": 2})
            cache.put("selection", key, ["candidate"])
            self.assertEqual(cache.get("transcript", key), {"test": 2})
            self.assertIsNone(cache.get("selection", key))
            resumed = Checkpoints(root, resume=True)
            self.assertEqual(resumed.get("selection", key), ["candidate"])
            self.assertNotEqual(resumed.get("selection", {"source": "other"}), ["candidate"])
            forced = Checkpoints(root, resume=True, force=["ranking"])
            self.assertEqual(forced.get("selection", key), ["candidate"])
            self.assertIn("render", forced.forced)
            next((root / "checkpoints" / "selection").rglob("*.json")).write_text("{")
            self.assertIsNone(resumed.get("selection", key))
            self.assertTrue(resumed.warnings)

    def test_numeric_segment_indexes_keep_the_same_digest_after_json(self):
        with TemporaryDirectory() as directory:
            cache = Checkpoints(Path(directory))
            content = {"peaks": {1: 1.5, 2: 2.5, 10: 10.5}}
            cache.put("enrichment", "key", content)
            self.assertEqual(cache.get("enrichment", "key")["peaks"]["10"], 10.5)

    def test_legacy_transcript_times(self):
        transcript = asdict(Transcript([Segment(3, 20, "Fragmento")], "es", 20))
        self.assertEqual(validated_transcript(transcript, 30, legacy_import=True).duration, 30)
        with self.assertRaises(ClipError):
            validated_transcript(transcript, 5, legacy_import=True)

    def test_partial_outputs_do_not_count_and_destination_locks(self):
        from clipper.checkpoints import file_hash

        with TemporaryDirectory() as directory:
            root = Path(directory)
            video = root / "clip_01.mp4"
            video.write_bytes(b"video")
            hashes = {"mp4": file_hash(video), "srt": "wrong"}
            self.assertTrue(valid_files(root, 1, hashes, ("mp4",)))
            self.assertFalse(valid_files(root, 1, hashes, ("mp4", "srt")))
            video.write_bytes(b"partial")
            self.assertFalse(valid_files(root, 1, hashes, ("mp4",)))
            with destination_lock(root / ".lock"):
                with self.assertRaises(ClipError), destination_lock(root / ".lock"):
                    self.fail("Un segundo publicador no debe tomar el destino")
            with destination_lock(root / ".lock"):
                pass

    def test_resume_keeps_successful_blocks_after_interrupt(self):
        class TransportWithDigest(ScriptedTransport):
            def __init__(self, responses, digest):
                super().__init__(responses)
                self.digest = digest

            def request(self, endpoint, payload, deadline, limit):
                if endpoint == "/api/tags":
                    return {"models": [{"name": "text:latest", "digest": self.digest}]}
                return super().request(endpoint, payload, deadline, limit)

        def run(cache, responses, digest):
            clock = Clock()
            client = OllamaClient("localhost", "text")
            client.transport = TransportWithDigest(responses, digest)
            result = select_clips(client, transcript_at(60, 90), ClipSettings(2, 10, 20),
                                  chunk_chars=650, cache=cache, clock=clock, sleeper=clock.sleep)
            return result, client.transport.generations

        with TemporaryDirectory() as directory:
            root = Path(directory)
            first, second = proposal(60, 80), proposal(90, 110)
            with self.assertRaises(KeyboardInterrupt):
                run(Checkpoints(root), [reply(first), KeyboardInterrupt()], "digest-a")
            result, calls = run(Checkpoints(root, resume=True), [reply(second)], "digest-a")
            self.assertEqual([c.start for c in result.candidates], [59.85, 89.85])
            self.assertIn("90.000", calls[0][0]["prompt"])
            self.assertEqual(len(calls), 1)
            _, calls = run(Checkpoints(root, resume=True), [reply(first), reply(second)], "digest-b")
            self.assertEqual(len(calls), 2)
