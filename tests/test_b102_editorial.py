from __future__ import annotations

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch
from zipfile import ZipFile

from clipper.asr_validation import validate_asr
from clipper.checkpoints import Checkpoints, atomic_json
from clipper.inference import InferenceError, InferenceErrorKind
from clipper.schema import ClipError, Segment, Transcript
from clipper.source_edit.analysis import analyze, assess_silent_visual
from clipper.source_edit.diagnostics import export_bundle, replay_bundle
from clipper.source_edit.editorial import contextual_event, preferences, structural_analysis
from clipper.source_edit.plan import Interval


class B102EditorialTests(unittest.TestCase):
    def test_structural_blocks_show_partial_coverage_and_failures(self):
        transcript = Transcript([Segment(i*2, i*2+1, "Explicación de un mock técnico.") for i in range(26)])
        client = Mock(text_models={"source_editor":"local"})
        client.installed_name.return_value = "local"
        client.cache_identity.return_value = None

        def response(prompt, **options):
            rows = json.loads(prompt)["classify"]
            if rows[0]["id"] == 12:
                return {"segments": []}
            if rows[0]["id"] == 24:
                raise InferenceError(InferenceErrorKind.TIMEOUT, "timeout")
            return {"segments": [{"id": row["id"], "category":"EDUCATIONAL_EXPLANATION"} for row in rows]}

        client.generate.side_effect = response
        result = structural_analysis(transcript, client, Checkpoints(None), "a", 60, capture=True)
        self.assertEqual(result["state"], "PARTIAL_ANALYSIS")
        self.assertEqual(result["coverage"], 12/26)
        self.assertEqual([row["state"] for row in result["blocks"]], ["COMPLETED", "RESPONSE_INVALID", "TIMEOUT"])
        self.assertEqual(result["blocks"][2]["events"], ["REQUEST_SENT"])
        self.assertIn("prompt", result["blocks"][0]["capture"])
        self.assertEqual(structural_analysis(transcript, client, Checkpoints(None), "a", 0)["state"], "SKIPPED")
        client.installed_name.return_value = None
        self.assertEqual(structural_analysis(transcript, client, Checkpoints(None), "a", 60)["state"], "MODEL_UNAVAILABLE")

    def test_derived_incidents(self):
        data = json.loads((Path(__file__).parent / "fixtures/source_edit/b10_2_incidents.json").read_text())
        first = data["case_01"]
        transcript, _ = validate_asr(Transcript([Segment(*first["hallucination"], "Texto espurio"),
                                                 Segment(*first["voice"], "Explicación válida")]),
                                     [tuple(first["silence"])])
        self.assertEqual(transcript.segments[0].start, 460)
        second = data["case_02"]
        transcript, findings = validate_asr(Transcript.from_dict(second), [tuple(second["silence"])])
        self.assertEqual(findings[0]["reason"], "sparse_coarse_timing_in_confirmed_silence")
        self.assertIn("HTTP 503", transcript.segments[-1].text)
        settings = {"profile":"balanced", "budget":0, "visual":"auto", "structural":True,
                    "verified_silences":[second["silence"]], "silence_threshold":90, "silence_retain":4,
                    "fillers":False, "repetitions":False}
        client = Mock(text_models={"source_editor":"local"})
        with patch("clipper.source_edit.analysis.assess_silent_visual", return_value="incidental_timer"):
            decisions, _ = analyze(Path("media"), second["duration"], transcript, [], settings,
                                   client, Checkpoints(None), "abc", [])
        self.assertEqual((decisions[0].category, decisions[0].action), ("POMODORO_BREAK", "SHORTEN"))
        self.assertIn("paired_break_cues", decisions[0].evidence)

    def test_wait_requires_temporal_and_contextual_signals(self):
        self.assertEqual(contextual_event("Mientras esperamos que compile", "Listo, ya terminó", 15, set(), 10),
                         ("COMPILATION_WAIT", "paired_wait_cues"))
        self.assertEqual(contextual_event("Voy a esperar la respuesta de Codex", "Ahí respondió", 15, set(), 10),
                         ("AI_AGENT_WAIT", "paired_wait_cues"))
        self.assertIsNone(contextual_event("Veamos el código", "Explico el resultado", 12, set(), 10))
        self.assertIsNone(contextual_event("Espero las pruebas", "Ya terminó", 2, set(), 10))

    def test_crashed_visual_decoder_is_not_reported_as_content_change(self):
        with patch("clipper.source_edit.analysis.visually_static", side_effect=ClipError("decoder incompatible")):
            value = assess_silent_visual(Path("none"), Interval(0, 20), Checkpoints(None), "sha")
        self.assertEqual(value, "analysis_failed:decoder incompatible")

    def test_preference_cannot_override_educational_protection(self):
        with self.assertRaises(ClipError):
            preferences({"schema_version":1, "profiles":{"balanced":{
                "categories":{"ERROR_ANALYSIS":"SHORTEN"}}}}, "balanced")

    def test_safe_export_from_failed_run_replays_without_transcript(self):
        with TemporaryDirectory() as temp:
            root = Path(temp) / "session"
            run_id = "a" * 32
            journal = root / "runs" / run_id
            atomic_json(journal / "run.json", {"status":"failed", "run_id":run_id,
                                              "warnings":["Authorization: Bearer private123456"]})
            atomic_json(journal / "edit_plan.json", {
                "duration":20, "decisions":[{"id":"private@example.com", "start":4, "end":7, "action":"SHORTEN",
                                            "category":"TECHNICAL_WAIT", "reason":"private@example.com"}],
                "removed":[{"start":4,"end":7}], "speech_guards":[], "validated_tokens":{},
            })
            atomic_json(journal / "analysis" / "transcript.json", {"text":"private@example.com"})
            target = Path(temp) / "diagnostic.zip"
            export_bundle(root, target, run_id=run_id)
            with ZipFile(target) as archive:
                self.assertNotIn("analysis/transcript.json", archive.namelist())
                self.assertNotIn(b"private", archive.read("run.json"))
                self.assertNotIn(b"private", archive.read("edit_plan.json"))
            self.assertTrue(replay_bundle(target)["matches_export"])
            full = Path(temp) / "standard.zip"
            export_bundle(root, full, run_id=run_id, level="standard")
            with ZipFile(full) as archive:
                self.assertNotIn(b"private@example.com", archive.read("analysis/transcript.json"))
