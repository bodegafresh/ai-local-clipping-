import unittest

from clipper.growth import evaluate, prepare, prioritize
from clipper.media import build_video_filter
from clipper.schema import ClipCandidate, Segment, Transcript, Word
from clipper.social.analytics import derive, summarize


class GrowthTests(unittest.TestCase):
    def setUp(self):
        self.transcript = Transcript([
            Segment(0, 3, "Bueno, entonces vamos a ver."),
            Segment(7, 10, "Acá está."),
            Segment(10, 13, "¿Cómo evitar este error de Python?"),
            Segment(16, 20, "El log muestra el resultado."),
        ])
        self.clips = [ClipCandidate(start, start + 10, "Python", "Texto", [], "", .8)
                      for start in (0, 10)]

    def test_standalone_demo_beats_filler(self):
        selected = prioritize(self.clips, self.transcript, 1)
        self.assertEqual(selected, self.clips[1:])
        self.assertTrue(evaluate(self.clips[0], self.transcript)["revisar"])
        note = evaluate(selected[0], self.transcript)
        self.assertFalse(note["revisar"])
        self.assertEqual(note["fin_apertura"], 13)
        self.assertNotIn("resultado", note["apertura_transcrita"])

    def test_silence_does_not_borrow_later_words(self):
        text = Transcript([Segment(0, 10, "¿Cómo funciona?", [Word(6, 7, "¿Cómo"), Word(7, 8, "funciona?")])])
        note = evaluate(self.clips[0], text)
        self.assertEqual(note["apertura_transcrita"], "")
        self.assertTrue(note["revisar"])

    def test_technical_question_beats_reaction(self):
        text = Transcript([Segment(0, 3, "Nooo, ¿por qué falló ahora?"),
                           Segment(10, 12, "Bueno, vamos a ver."),
                           Segment(13, 17, "¿Qué computadora se necesita para esto?")])
        selected = prioritize(self.clips, text, 1)
        self.assertEqual(selected, self.clips[1:])
        _, notes = prepare(selected, text, None, 1, "pregunta")
        self.assertEqual(notes[0]["aperturas_sugeridas"]["pregunta"], "¿Qué computadora se necesita para esto?")

    def test_series_keeps_original_audio_and_episode_order(self):
        clips, notes = prepare(self.clips, self.transcript, "Python", 8, "extracto")
        self.assertEqual([n["episodio"] for n in notes], [8, 9])
        self.assertIn("Sígueme", clips[1].descripcion_redes)
        self.assertEqual(clips[1].hook_visual_pantalla, "El log muestra el resultado.")
        self.assertEqual(self.clips[1].hook_visual_pantalla, "")
        self.assertEqual(len(notes[1]["aperturas_sugeridas"]), 2)

    def test_missing_attribution_is_not_zero(self):
        def conversion(views, followers):
            return derive({"views": views, "attributed_followers": followers}, 10)["followers_per_1000_views"]

        rates = [conversion(1500, 3), conversion(200, 0), conversion(0, 1), conversion(80, None)]
        self.assertEqual(rates, [2, 0, None, None])
        self.assertEqual(summarize(rates)["n"], 2)

    def test_microzoom_toggle_preserves_progress(self):
        opts = dict(vertical=True, framing="fit", crop=None, enhance="off", subtitles=None,
                    burn_subtitles=False, viral_fx=True, duration=20, emphasis=[5], pauses=[])
        plain = build_video_filter(**opts, microzoom=False)
        self.assertNotEqual(plain, build_video_filter(**opts))
        self.assertIn("drawbox", plain)
