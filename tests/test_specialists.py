from dataclasses import replace
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from time import monotonic
import unittest
from unittest.mock import Mock

from clipper.checkpoints import Checkpoints, fingerprint
from clipper.editorial import EditorialCopy, apply_editorial
from clipper.inference import InferenceError, InferenceErrorKind, RequestBudget
from clipper.schema import ClipCandidate, ClipSettings, Segment, Transcript, ass_from_transcript, publication_fields
from clipper.selection import SelectionResult, reconcile_visual
from clipper.vision import VisualAssessment


SOURCE = (
    "Te muestro cómo organizo mis gastos con una hoja de cálculo. Cuando reviso el registro diariamente "
    "encuentro suscripciones que puedo cancelar y separo lo necesario del resto."
)


def candidate(start=0, end=18):
    return ClipCandidate(start, end, "Clip destacado", "", [], "", 0.9)


class EditorialTests(unittest.TestCase):
    def test_grounded_voice_hooks_hashtags_and_links(self):
        raw = {
            "title": "Organiza tus gastos",
            "description": "Te muestro cómo reviso mis suscripciones https://example.com",
            "hook": "Organiza tus gastos sin perder tiempo",
            "cta": "Cuéntame cuál suscripción revisarías hoy",
            "hashtags": ["gastos", "suscripciones", "gastos"],
            "evidence": "cómo organizo mis gastos",
        }
        copy = EditorialCopy.from_response(raw, SOURCE, "educar")
        clip = copy.apply(candidate(), "educar")
        published = publication_fields(clip, "https://www.youtube.com/watch?v=example")
        self.assertEqual(clip.title, "Organiza tus gastos")
        self.assertLessEqual(len(clip.hook_visual_pantalla.split()), 5)
        self.assertIn("suscripción revisarías", clip.descripcion_redes)
        self.assertIn(len(clip.hashtags), (4, 5))
        self.assertNotIn("http", published["descripcion_sin_link"])
        self.assertIn("youtube.com", published["primer_comentario_link"])

        with self.assertRaises(ValueError):
            EditorialCopy.from_response({**raw, "description": "Te garantizo un ahorro del 50%"}, SOURCE, "educar")
        with self.assertRaises(ValueError):
            EditorialCopy.from_response({**raw, "evidence": "Mis ahorros subieron mucho"}, SOURCE, "educar")
        with self.assertRaises(ValueError):
            EditorialCopy.from_response({**raw, "title": "Te digo «duplica tu dinero»"}, SOURCE, "educar")

    def test_rejects_non_latin_editorial_text_even_with_grounded_evidence(self):
        raw = {
            "title": "Automatiza tus clips con FFmpeg",
            "description": "Te muestro cómo preparo los clips en Python.",
            "hook": "Automatiza tus clips",
            "cta": "Cuéntame qué automatizarías",
            "hashtags": ["ffmpeg", "automatización"],
            "evidence": "cómo organizo mis gastos",
        }
        self.assertEqual(EditorialCopy.from_response(raw, SOURCE, "educar").title, raw["title"])
        for field in ("title", "description", "hook", "cta", "hashtags"):
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, "alfabeto latino"):
                value = "Automatiza 告别手动剪辑" if field != "hashtags" else ["ffmpeg", "剪辑"]
                EditorialCopy.from_response({**raw, field: value}, SOURCE, "educar")

    def test_resume_rejects_cached_chinese_and_uses_safe_ass_banner(self):
        foreign_title = "告别手动剪辑 让智能技术自动完成视频分割"
        client = Mock()
        client.telemetry = None
        client.text_models = {"editorial": "separate"}
        client.installed_name.return_value = "separate"
        client.cache_identity.return_value = {"digest": "existing"}
        raw = {
            "title": foreign_title,
            "description": "Te muestro cómo organizo mis gastos.",
            "hook": foreign_title,
            "cta": "Cuéntame qué registro usarías",
            "hashtags": ["gastos"],
            "evidence": "cómo organizo mis gastos",
        }
        client.generate.return_value = raw
        warnings = []
        transcript = Transcript([Segment(0, 18, SOURCE)], "es", 18)
        with TemporaryDirectory() as directory:
            cache = Checkpoints(Path(directory), resume=True)
            key = {"version": 1, "model": {"digest": "existing"}, "style": "educar",
                   "extract": fingerprint(SOURCE), "range": (0, 18)}
            cache.put("editorial", key, raw)
            clip, = apply_editorial(client, [candidate()], transcript, "educar", cache=cache,
                                    budget=RequestBudget(monotonic() + 5), enabled=True, warnings=warnings)
        client.generate.assert_called_once()
        self.assertTrue(any("checkpoint editorial incompatible" in warning for warning in warnings))
        self.assertTrue(any("alfabeto latino" in warning for warning in warnings))
        ass = ass_from_transcript(transcript, 0, 18, title=clip.titulo_corto, hook=clip.hook_visual_pantalla)
        banner, = [line for line in ass.splitlines() if line.startswith("Dialogue: 1")]
        visible = re.sub(r"\{[^}]*\}", "", banner.split(",", 9)[-1]).replace(r"\N", " ")
        self.assertEqual(visible.casefold(), clip.hook_visual_pantalla.casefold())
        self.assertNotIn("剪辑", banner)
        self.assertNotIn("剪辑", publication_fields(clip, None)["descripcion_sin_link"])

    def test_fallback_skips_non_latin_transcript_sentences(self):
        mixed = "告别手动剪辑。 Ejecuta FFmpeg con Python 3.15."
        copy = EditorialCopy.fallback(mixed, "educar")
        self.assertEqual(copy.title, "Ejecuta FFmpeg con Python 3.15.")
        self.assertEqual(EditorialCopy.fallback("告别手动剪辑", "educar").title, "Mira este fragmento")

    def test_fallback_covers_education_productivity_finance_and_gaming(self):
        cases = [
            ("educar", "Abre la terminal y ejecuta el comando para comprobar qué servicio está activo."),
            ("educar", "Organizo mis tareas al comenzar el día y bloqueo tiempo para terminar el informe."),
            ("educar", SOURCE),
            ("gaming", "Mira cómo esquivo al jefe y reservo la última poción para la segunda fase."),
        ]
        for style, source in cases:
            with self.subTest(style=style, source=source):
                clip = EditorialCopy.fallback(source, style).apply(candidate(), style)
                self.assertIn(len(clip.hashtags), (4, 5))
                self.assertTrue(2 <= len(clip.hook_visual_pantalla.split()) <= 5)
                self.assertIn("Cuéntame", clip.descripcion_redes)
                self.assertIn(clip.hook_visual_pantalla, clip.descripcion_redes)
                self.assertNotIn("Clip destacado", clip.descripcion_redes)

    def test_explicit_disabled_or_inference_error_keeps_local_copy(self):
        client = Mock()
        client.text_models = {"editorial": "separate"}
        client.installed_name.return_value = "separate"
        client.cache_identity.return_value = None
        client.generate.side_effect = InferenceError(InferenceErrorKind.CONNECTION, "fuera de línea")
        transcript = Transcript([Segment(0, 18, SOURCE)], "es", 18)
        warnings = []
        with TemporaryDirectory() as directory:
            cache = Checkpoints(Path(directory), resume=True)
            result = apply_editorial(client, [candidate()], transcript, "educar", cache=cache,
                                     budget=RequestBudget(monotonic() + 5), enabled=False, warnings=warnings)
            client.generate.assert_not_called()
            self.assertFalse(warnings)
            self.assertIn("Cuéntame", result[0].descripcion_redes)
            result = apply_editorial(client, [candidate()], transcript, "educar", cache=cache,
                                     budget=RequestBudget(monotonic() + 5), enabled=True, warnings=warnings)
            self.assertIn("RESULTADO_DEGRADADO", warnings[0])
            self.assertIn("Cuéntame", result[0].descripcion_redes)


class VisionTests(unittest.TestCase):
    def test_invalid_box_and_range_are_discarded_without_losing_text(self):
        original = replace(candidate(), evidencia_acustica_visual="Pausa al comienzo")
        assessment = VisualAssessment.from_response({
            "start_ajustado": -2, "end_ajustado": 40, "score_visual": 90,
            "contiene_diagrama_o_texto": True,
            "region_diagrama": {"x_pct": 0.8, "y_pct": 0.1, "w_pct": 0.9, "h_pct": 0.4},
            "razon": "Texto visible",
        }, original, 40, ClipSettings(2, 10, 20))
        clip = assessment.apply(original)
        self.assertEqual((clip.start, clip.end), (0, 18))
        self.assertIsNone(clip.diagram_roi)
        self.assertIn("Pausa al comienzo Texto visible", clip.evidencia_acustica_visual)

    def test_invalid_adjustment_refills_from_ranking(self):
        original = candidate(0, 18)
        backup = candidate(30, 48)
        transcript = Transcript([Segment(0, 18, SOURCE), Segment(30, 48, SOURCE)], "es", 50)
        selection = SelectionResult({}, [original], [], True, 0, [backup])
        result = reconcile_visual([replace(original, start=70, end=85)], selection, transcript,
                                  ClipSettings(2, 10, 20), style="educar", min_words=None)
        self.assertEqual([item.start for item in result], [0, 30])
