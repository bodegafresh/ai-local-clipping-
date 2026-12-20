from __future__ import annotations

from argparse import Namespace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from clipper.checkpoints import Checkpoints, atomic_json
from clipper.compose.cli import compose_main
from clipper.compose.diagnostic import safe_record
from clipper.compose.direction import choose_takes, direct
from clipper.compose.project import Source, assemble, candidates, inventory, master_to_sources, master_transcript, source_to_master
from clipper.compose.render import effects_for
from clipper.compose.workflow import build
from clipper.inference import InferenceError, InferenceErrorKind
from clipper.schema import ClipError, Segment, Transcript, Word
from clipper.source_edit.plan import Interval


def sample(group, take=0, protected=()):
    return Source(f"s{group}t{take}-{'0'*12}", f"raw_{group}_take_{take}.mp4", "0"*64, group, take, 48,
                  [{"width": 640, "height": 480}], protected=protected)


def analysis(text, removed=()):
    return {"plan": {"removed": [dict(start=a, end=b) for a, b in removed], "decisions": [], "structure": {}},
            "transcript": Transcript([Segment(1, 2, text)] if text else []), "asr_findings": [],
            "silence": [], "audio_track": 0}


class ComposeTests(unittest.TestCase):
    def test_numeric_order_with_mtimes_alternatives_and_generated_files(self):
        import os

        with TemporaryDirectory() as directory:
            root = Path(directory)
            for name, modified in (("raw_10.mp4", 500), ("raw_1.mkv", 900), ("raw_2_take_02.mov", 700),
                                   ("raw_2_take_01.webm", 800), ("master.mp4", 1500)):
                path = root / name
                path.touch()
                os.utime(path, (modified, modified))
            rows = candidates([], root, None, {})
            self.assertEqual([(row["group"], row["take"]) for row in rows], [(1, 0), (2, 1), (2, 2), (10, 0)])
            with self.assertRaisesRegex(ClipError, "Nombre ambiguo"):
                (root / "raw_1_extra.mp4").touch()
                candidates([], root, None, {})

    @patch("clipper.compose.project.run")
    @patch("clipper.compose.project.probe_duration", return_value=12)
    @patch("clipper.compose.project.probe_streams", return_value=[{"codec_type": "video", "width": 12, "height": 12, "index": 0}])
    def test_duplicate_and_manifest_order(self, *_):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            for name in ("raw_01.mp4", "raw_1.mkv"):
                (root / name).touch()
            with self.assertRaisesRegex(ClipError, "duplicado"):
                inventory(candidates([], root, None, {}), root / "project")
            rows = candidates([], None, root / "config.json", {"sources": [
                {"path": "raw_1.mkv", "group": 10}, {"path": "raw_01.mp4", "group": 1}]})
            self.assertEqual([source.group for source in inventory(rows, root / "project")], [10, 1])

    def test_takes_preserve_sequence_and_allow_manual_override(self):
        sources = [sample(3, 1), sample(3, 2), sample(1)]
        details = {s.id: analysis("Una explicación completa y verificada." if s.take == 1 else "") for s in sources}
        chosen, ratings = choose_takes(sources, details, {})
        self.assertEqual([s.id for s in chosen], [sources[0].id, sources[2].id])
        self.assertEqual(len(ratings[0]["alternatives"]), 2)
        chosen, ratings = choose_takes(sources, details, {3: 2})
        self.assertEqual(chosen[0].take, 2)
        self.assertEqual(ratings[0]["origin"], "human")
        with self.assertRaises(ClipError):
            choose_takes(sources, details, {3: 4})

    def test_protected_intervals_and_multisource_mapping(self):
        first, second = sample(1, protected=(Interval(20, 25),)), sample(2)
        details = {first.id: analysis("Preservar evidencia.", [(8, 10), (19, 26)]),
                   second.id: analysis("Segundo origen.", [(5, 9)])}
        details[second.id]["transcript"] = Transcript([Segment(1, 2, "Segundo origen.", [Word(1, 1.5, "Segundo")])])
        spans = assemble([first, second], details, {"fps": 25}, {}, set())
        self.assertEqual([row["source_start"] for row in spans], [0, 10, 0, 9])
        self.assertEqual(source_to_master(spans, first.id, 23), [21])
        self.assertEqual(source_to_master(spans, first.id, 9), [])
        self.assertEqual([(row["source_id"], row["start"], row["end"]) for row in master_to_sources(spans, 44, 48)],
                         [(first.id, 46, 48), (second.id, 0, 2)])
        transcript, references = master_transcript(spans, details, "es")
        self.assertEqual(transcript.segments[-1].words[0].start, 47)
        self.assertEqual(references[-1]["source_id"], second.id)
        self.assertEqual(effects_for(spans, "off", {}), [])
        self.assertTrue(effects_for(spans, "educational", {"noise_reduction_db": 3})[0]["settings"]["edge_fade_seconds"])
        with self.assertRaises(ClipError):
            effects_for(spans, "subtle", {"ffmpeg": "invalid"})

    @patch("clipper.compose.direction.OllamaClient")
    def test_director_budget_failure_and_invalid_references(self, factory):
        source = sample(1)
        details = {source.id: analysis("Explica este tema.")}
        self.assertEqual(direct([source], details, {}, 0, Checkpoints(None))["state"], "SKIPPED")
        factory.assert_not_called()
        client = factory.return_value
        client.host = "http://127.0.0.1"
        client.text_models = {"content_director": "local"}
        client.installed_name.side_effect = InferenceError(InferenceErrorKind.CONNECTION, "offline")
        self.assertEqual(direct([source], details, {}, 1, Checkpoints(None))["coverage"], 0)
        client.installed_name.side_effect = None
        client.installed_name.return_value = "local"
        client.cache_identity.return_value = None
        client.generate.return_value = {"chapters": [{"group": 1, "role": "explanation"}], "issues": [
            {"group": 1, "kind": "incomplete", "essential": True, "evidence": ["invented"]}]}
        result = direct([source], details, {}, 1, Checkpoints(None))
        self.assertEqual(result["blocks"][0]["state"], "INVALID_RESPONSE")
        self.assertFalse(result["issues"])
        client.generate.return_value["issues"][0]["evidence"] = [source.id]
        self.assertTrue(direct([source], details, {}, 1, Checkpoints(None))["issues"][0]["essential"])

    def test_diagnostic_redaction(self):
        protected = {"sources": [{"id": sample(1).id, "path": "/personal/file.mp4"}],
                     "opening": "secret@example.com", "error": "token:private", "unknown": "Sensitive Name"}
        payload = json.dumps(safe_record(protected))
        for value in ("private", "secret", "personal", "Sensitive Name"):
            self.assertNotIn(value, payload)
        self.assertIn(sample(1).id, payload)

    @patch("clipper.compose.workflow._build", side_effect=KeyboardInterrupt)
    def test_cancel_publishes_journal_but_no_version(self, _):
        with TemporaryDirectory() as directory:
            root = Path(directory) / "project"
            with self.assertRaises(KeyboardInterrupt):
                build(root, Namespace())
            self.assertFalse((root / "versions").exists())
            journal, = (root / "runs").glob("*/run.json")
            self.assertEqual(json.loads(journal.read_text())["status"], "CANCELLED")

    def test_prepare_produces_editable_manifest_without_recordings(self):
        with TemporaryDirectory() as directory:
            output = Path(directory) / "recording-plan.json"
            self.assertEqual(compose_main(["prepare", "--topic", "Gmail", "--objective", "Automatizar alertas",
                                           "--audience", "Pymes", "--demo", "Mostrar el correo", "--output", str(output)]), 0)
            plan = json.loads(output.read_text())
            self.assertEqual(plan["sources"][0]["path"], "raw_001.mkv")
            self.assertEqual(plan["expected_chapters"][-1]["role"], "conclusion")
