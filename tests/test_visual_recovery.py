from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import numpy as np

from clipper.framing import find_speaker_crop
from clipper.inference import InferenceError, InferenceErrorKind
from clipper.ollama import OllamaClient
from clipper.schema import ClipCandidate, ClipSettings, Segment, Transcript
from clipper.vision import DiagramLayout, detect_layout_cv, refine_candidates


class VisualRecoveryTests(unittest.TestCase):
    def test_missing_haar_api_even_when_xml_exists(self):
        with patch("clipper.framing.cv2.CascadeClassifier", None, create=True), patch(
            "clipper.framing._cascade_path", return_value=Path("haarcascade_frontalface_default.xml")
        ):
            self.assertIsNone(find_speaker_crop(Path("video.mp4"), 0, 16))
            image = np.zeros((32, 32, 3), dtype=np.uint8)
            with TemporaryDirectory() as directory, patch("clipper.vision.run"), patch(
                "clipper.vision.cv2.imread", return_value=image
            ):
                layout = detect_layout_cv(Path("video.mp4"), 0, 16, Path(directory), 1)
            self.assertEqual(layout, DiagramLayout(False, None))

    def refine(self, replies):
        warnings = []
        candidates = [
            ClipCandidate(start, start + 16, "Clip", "", [], "", 0.8, score_total=80)
            for start in (0, 20, 40)
        ]
        transcript = Transcript([Segment(0, 56, "Un caso de prueba")], "es", 56)
        with TemporaryDirectory() as directory:
            root = Path(directory)
            frame = root / "frame.jpg"
            frame.write_bytes(b"mock")
            with patch("clipper.vision.extract_keyframes_batch", return_value={
                index: [frame] * 4 for index in range(1, 4)
            }), patch("clipper.ollama.OllamaClient.chat_with_images", side_effect=replies) as chat:
                result = refine_candidates(
                    OllamaClient(), "vl", root / "video.mp4", candidates, transcript, "educar",
                    ClipSettings(3, 15, 20), root, warnings=warnings,
                )
        return result, warnings, [len(call.args[2]) for call in chat.call_args_list]

    def test_repeated_truncation_skips_remaining_clips(self):
        length = InferenceError(InferenceErrorKind.TRUNCATED, "Respuesta por longitud")
        result, warnings, calls = self.refine([length, length])
        self.assertEqual(calls, [4, 2])
        self.assertEqual([clip.start for clip in result], [0, 20, 40])
        self.assertTrue(any("RESULTADO_DEGRADADO" in warning for warning in warnings))

    def test_successful_retry_keeps_compact_mode_for_remaining_clips(self):
        length = InferenceError(InferenceErrorKind.TRUNCATED, "Respuesta por longitud")
        replies = [{"start_ajustado": start, "end_ajustado": start + 16, "score_visual": 85}
                   for start in (0, 20, 40)]
        result, warnings, calls = self.refine([length, *replies])
        self.assertEqual(calls, [4, 2, 2, 2])
        self.assertTrue(all(clip.score_total == 82 for clip in result))
        self.assertTrue(any("menos fotogramas" in warning for warning in warnings))
