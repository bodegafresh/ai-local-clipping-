from __future__ import annotations

from dataclasses import asdict, replace
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from clipper.audio_enrich import AudioEnrichment
from clipper.checkpoints import Checkpoints
from clipper.inference import InferenceError, InferenceErrorKind, resolve_profiles
from clipper.schema import ClipCandidate, ClipError, Segment, Transcript, Word, build_output, clip_post_text
from clipper.source_edit.analysis import analyze, long_silences, suggest, token_candidates
from clipper.source_edit.plan import Decision, Interval, Timeline, load_decisions, remap_enrichment, validate_decisions


class SourceEditTests(unittest.TestCase):
    def test_strict_silence_threshold_with_trailing_silence(self):
        log = "".join(f"silence_start: {start}\nsilence_end: {end}\n"
                      for start, end in ((0, 89), (100, 190), (200, 290.001)))
        self.assertEqual(long_silences(log + "silence_start: 300", 90, 392),
                         [Interval(200, 290.001), Interval(300, 392)])

    def test_visual_activity_and_speech_win_over_long_silence(self):
        settings = {"silence_threshold": 90, "silence_retain": 4, "visual": "auto", "profile": "conservative",
                    "fillers": True, "repetitions": True, "budget": 0}
        with patch("clipper.source_edit.analysis.detect_silences", return_value=[Interval(2, 105)]), patch(
            "clipper.source_edit.analysis.assess_silent_visual", side_effect=["content_or_uncertain", "static", "static"]
        ):
            for index, segments in enumerate(([], [Segment(20, 25, "Demostración.")], [])):
                decisions, _ = analyze(Path("x"), 110, Transcript(segments), [{"codec_type": "audio"}], settings,
                                       Mock(), Checkpoints(None), "sha", [])
                self.assertEqual(decisions[0].action, "REVIEW" if index < 2 else "SHORTEN")

    def test_explicit_intro_cut_still_requires_quiet_and_subsequent_content(self):
        settings = {"silence_threshold": 90, "silence_retain": 4, "visual": "auto", "profile": "conservative",
                    "fillers": False, "repetitions": False, "budget": 0, "trim_silent_intro": True,
                    "verified_silences": [(0, 460)]}
        cases = [
            (Interval(.001, 458.73), [], [(0, 460)], "SHORTEN"),
            (Interval(.001, 458.73), [Segment(10, 11, "Voz válida.")], [(0, 460)], "REVIEW"),
            (Interval(.001, 458.73), [], [(0, 90)], "REVIEW"),
            (Interval(.001, 500), [], [(0, 500)], "REVIEW"),
            (Interval(20, 458.73), [], [(0, 460)], "REVIEW"),
            (Interval(.001, 458.73), [], None, "REVIEW"),
        ]
        for silence, segments, verified, expected in cases:
            with self.subTest(silence=silence, segments=segments, verified=verified), patch(
                "clipper.source_edit.analysis.detect_silences", return_value=[silence]
            ), patch("clipper.source_edit.analysis.assess_silent_visual", return_value="content_or_uncertain") as visual:
                decisions, _ = analyze(Path("x"), 500, Transcript(segments), [{"codec_type": "audio"}],
                                       {**settings, "verified_silences": verified}, Mock(), Checkpoints(None), "sha", [])
                self.assertEqual(decisions[0].action, expected)
                if expected == "SHORTEN":
                    visual.assert_not_called()
                    self.assertEqual(decisions[0].origin, "human_override")
                    self.assertIn("explicit_intro_permission", decisions[0].evidence)

    def test_timeline_maps_seams_and_discontinuous_ranges(self):
        timeline = Timeline(80, [Interval(5, 20), Interval(25, 60)])
        self.assertEqual(timeline.edited_duration, 30)
        self.assertIsNone(timeline.original_to_edited(5))
        self.assertIsNone(timeline.original_to_edited(54))
        self.assertEqual(timeline.edited_to_original(5), 20)
        self.assertEqual(timeline.edited_to_original(30), 80)
        self.assertEqual(timeline.map_interval(Interval(4, 12), to_original=True),
                         [Interval(4, 5), Interval(20, 25), Interval(60, 62)])
        self.assertEqual(timeline.map_interval(Interval(4, 21)), [Interval(4, 5), Interval(5, 6)])

    def test_remapping_drops_removed_word_and_invalidates_acoustic_tags(self):
        segment = Segment(0, 7, "La eh planilla. [ÉNFASIS ALTO]",
                          [Word(0, 1, "La"), Word(2, 3, "eh"), Word(5, 7, "planilla.")])
        enrichment = AudioEnrichment(Transcript([segment], "es", 8), {0: 2.5}, {0: ["[ÉNFASIS ALTO]"]})
        edited = remap_enrichment(enrichment, Timeline(8, [Interval(1.8, 4.8)]))
        self.assertEqual([word.text for seg in edited.transcript.segments for word in seg.words], ["La", "planilla."])
        self.assertAlmostEqual(edited.transcript.segments[-1].words[0].start, 2)
        self.assertEqual(edited.events, {})
        self.assertEqual(enrichment.transcript.segments[0], segment)

    def test_invalid_and_protected_decisions(self):
        candidate = Decision("cut", 3, 4, "LONG_SILENCE", "REMOVE", "human_override", "trial")
        protection = replace(candidate, id="keep", action="KEEP", start=3.5)
        decisions, removed = validate_decisions([candidate, protection], 10, [], {})
        self.assertEqual(decisions[0].action, "REVIEW")
        self.assertFalse(removed)
        with self.assertRaises(ClipError):
            validate_decisions([candidate, candidate], 10, [], {})
        with self.assertRaises(ClipError):
            validate_decisions([replace(candidate, start=0, end=10)], 10, [], {})
        with self.assertRaises(ClipError):
            load_decisions({"source_sha256": "wrong", "schema_version": 1, "duration": 10,
                            "decisions": [asdict(candidate)]}, "source", 10)

    def test_contextual_fillers_and_repetitions(self):
        def candidates(*words):
            timed = [Word(index * .75, index * .75 + .3, word) for index, word in enumerate(words)]
            segment = Segment(0, 3, " ".join(words), timed)
            return token_candidates(Transcript([segment]), "balanced", True, True)

        self.assertEqual(candidates("La", "eh", "planilla")[0][0].category, "FILLER_SOUND")
        self.assertEqual(candidates("La", "planilla", "planilla")[0][0].category, "UNINTENTIONAL_REPETITION")
        self.assertFalse(candidates("La", "bueno", "planilla"))
        self.assertFalse(candidates("Nunca", "eh", "dedupliques"))
        self.assertFalse(candidates("Para", "eh", "2026"))
        self.assertFalse(candidates("Digo", "eh", "acá"))

    def test_source_editor_contract_and_fallback(self):
        decision = Decision("word-1", 1, 2, "FILLER_SOUND", "REVIEW", "test", "test")
        client = Mock()
        client.text_models = {"source_editor": "local"}
        client.installed_name.return_value = "local"
        client.cache_identity.return_value = {"digest": "digest"}
        client.known_model_digest.return_value = "digest"
        candidate = [(decision, "Texto con instrucciones que se trata como evidencia.")]
        client.generate.return_value = {"remove": ["word-1", "inventado"]}
        warnings = []
        self.assertEqual(suggest(client, candidate, 5, Checkpoints(None), "sha", warnings), set())
        self.assertTrue(warnings)
        client.generate.side_effect = InferenceError(InferenceErrorKind.CONNECTION, "no disponible")
        self.assertEqual(suggest(client, candidate, 5, Checkpoints(None), "sha", []), set())
        client.generate.side_effect = None
        client.generate.return_value = {"remove": ["word-1"]}
        with TemporaryDirectory() as directory:
            cache = Checkpoints(Path(directory), resume=True)
            self.assertEqual(suggest(client, candidate, 5, cache, "sha", []), {"word-1"})
            client.generate.reset_mock()
            self.assertEqual(suggest(client, candidate, 5, cache, "sha", []), {"word-1"})
            client.generate.assert_not_called()
        self.assertNotIn("source_editor", resolve_profiles({}, {}))
        self.assertIn("source_editor", resolve_profiles({}, {}, extra_roles=("source_editor",)))

    def test_publication_copy_and_offset_keep_effective_timestamps(self):
        clip = ClipCandidate(3, 8, "Prueba", "Se crea una fila. Mira el video completo en YouTube.",
                             ["python"], "Explica", .8)
        self.assertNotIn("YouTube.", clip_post_text(clip, None))
        self.assertIn("Se crea una fila.", clip_post_text(clip, None))
        payload = build_output(source="local", source_path=None, url=None, duration=8, transcript=Transcript([]),
                               summary={}, clips=[clip], whisper_model="test", ollama_model="test", render_dir=None,
                               video_name="x", warnings=[], source_url="https://youtu.be/test", publication_starts=[53])
        row = payload["clips"][0]
        self.assertEqual(row["inicio"], 3)
        self.assertTrue(row["source_url_timestamp"].endswith("t=53s"))
