from __future__ import annotations

import unittest

from clipper.asr_validation import intersect_silences, validate_asr
from clipper.schema import Segment, Transcript, Word


class AsrValidationTests(unittest.TestCase):
    def test_long_silence_disproves_hallucination_but_keeps_intended_repetition(self):
        text = "Suscríbete al canal. Suscríbete al canal."
        earlier = Segment(28, 34, text, asr={"no_speech_prob": .95, "avg_logprob": -1.4, "compression_ratio": 2.7})
        later = Segment(459, 463, text)
        raw = Transcript([earlier, later], "es", 480)
        transcript, findings = validate_asr(raw, [(0.001, 458.730479)])
        self.assertEqual(transcript.segments, [later])
        self.assertEqual(raw.segments, [earlier, later])
        self.assertEqual(findings[0]["action"], "discard")
        self.assertIn("high_no_speech_probability", findings[0]["evidence"])
        self.assertIn("low_log_probability", findings[0]["evidence"])
        self.assertIn("high_compression_ratio", findings[0]["evidence"])

    def test_word_aligned_boundary_preserves_real_speech(self):
        raw = Transcript([Segment(456, 461, "Eco Comenzamos",
                                 [Word(456, 457, "Eco", .15), Word(459, 461, "Comenzamos", .99)])])
        transcript, findings = validate_asr(raw, [(0, 458.7)])
        self.assertEqual(transcript.segments[0].text, "Comenzamos")
        self.assertEqual(transcript.segments[0].start, 459)
        self.assertEqual(findings[0]["action"], "trim")
        self.assertIn("low_word_probability", findings[0]["evidence"])

    def test_track_intersection_never_cuts_signal_on_another_track(self):
        self.assertEqual(intersect_silences([[(0, 480)], [(5, 8), (12, 28)]]), [(5, 8), (12, 28)])

    def test_faster_whisper_receives_pcm_and_supported_silence_options(self):
        import sys
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from types import SimpleNamespace
        from unittest.mock import patch
        import wave

        from clipper.transcribe import transcribe_audio

        class Model:
            def __init__(self, *_args, **_kwargs):
                pass

            def transcribe(self, audio, *, condition_on_previous_text=True,
                           hallucination_silence_threshold=None, **options):
                self_case.assertEqual((len(audio), str(audio.dtype)), (16000, "float32"))
                self_case.assertFalse(condition_on_previous_text)
                self_case.assertEqual(hallucination_silence_threshold, 2.0)
                self_case.assertTrue(options["vad_filter"])
                span = SimpleNamespace(start=.1, end=.8, text="Prueba", words=[],
                                       no_speech_prob=.02, avg_logprob=-.1, compression_ratio=1.)
                return [span], SimpleNamespace(language="es")

        self_case = self
        with TemporaryDirectory() as folder:
            path = Path(folder) / "prepared.wav"
            with wave.open(str(path), "wb") as wav:
                wav.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
                wav.writeframes(b"\x00\x00" * 16000)
            with patch.dict(sys.modules, {"faster_whisper": SimpleNamespace(WhisperModel=Model)}):
                transcript = transcribe_audio(path, Path(folder), model_name="tiny", language="es",
                                              device="cpu", backend="faster")
        self.assertEqual(transcript.segments[0].asr["no_speech_prob"], .02)
