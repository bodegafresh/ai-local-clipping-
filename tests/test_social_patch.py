import re
import shutil
import subprocess
import unittest
from unittest.mock import Mock, patch
from pathlib import Path
from tempfile import TemporaryDirectory
import cv2
import numpy as np

from clipper.cli import _render_one_clip, build_parser
from clipper.editorial import EditorialCopy
from clipper.framing import find_speaker_crop
from clipper.media import build_video_filter_complex, write_ass
from clipper.ollama import selection_prompt
from clipper.schema import (
    ClipCandidate, ClipSettings, Segment, Transcript, Word, ass_from_transcript, build_output,
    clip_metadata, filter_low_quality_candidates, heuristic_candidates, normalize_selection,
    sanitize_candidate, sanitize_social_copy, snap_clip_to_sentence_boundaries, write_clip_text,
)
from clipper.selection import SelectionResult, TranscriptBlock, _selector_prompt, reconcile_visual
from clipper.vision import DiagramLayout, detect_layout_cv


def candidate(start=60, end=80, score=50):
    return ClipCandidate(start,end,'El creador explica cómo usar Rust','La autora muestra Rust. ¿Qué opinas?', ['rust'], '', .5, score_total=score)


class SocialPatchTests(unittest.TestCase):
    def test_voice(self):
        self.assertEqual(sanitize_social_copy('El creador explica cómo usar Rust'), 'Usar Rust')
        self.assertEqual(sanitize_social_copy('¡Mencioné "No David"! Automatiza tareas'), 'Automatiza tareas')
    def test_cta(self):
        for style in ('auto','educar','vender','humor','noticias','debate','gaming'):
            self.assertNotIn('Qué opinas',sanitize_social_copy('¿Qué opinas?',style=style))
    def test_hook_tags(self):
        c=candidate(); c.hook_visual_pantalla='haaaaah mmmm'; c.hashtags=['#rust#ollama','#rust']
        sanitize_candidate(c)
        self.assertEqual(c.hook_visual_pantalla,'Usar Rust')
        self.assertEqual(len(c.hashtags),4)
        self.assertEqual(len(sanitize_social_copy('uno dos tres cuatro cinco seis',is_hook=True).split()),5)
    def test_publication(self):
        c=candidate(); c.descripcion_redes='Prueba https://example.org y HTTP://example.com'; url='https://youtu.be/abc?t=3s'
        pub=clip_metadata(c,1,url)['publicacion']
        self.assertNotIn('http',pub['descripcion_sin_link'].lower())
        self.assertIn('t=60s',pub['primer_comentario_link'])
        self.assertIsNone(clip_metadata(c,1)['publicacion']['primer_comentario_link'])
        with TemporaryDirectory() as tmp:
            p=Path(tmp)/'clip.txt'; write_clip_text(p,c,url)
            self.assertNotIn('http',p.read_text().split('=== PRIMER COMENTARIO')[0].lower())
        output=build_output(source='x',source_path=None,url=url,duration=100,transcript=Transcript([Segment(60,80,'texto')]),summary={},clips=[c],whisper_model='x',ollama_model='x',render_dir=None,video_name='x',warnings=[],source_url=url)
        self.assertEqual(output['clips'][0]['publicacion'],pub)
    def test_quality(self):
        a,b,c=candidate(0,20,99),candidate(60,80),candidate(90,100)
        t=Transcript([Segment(0,20,'probando audio '+ 'palabra '*30),Segment(60,80,'contenido '*22),Segment(90,100,'[PAUSA 1s] eh ah bueno ya haaaa')])
        self.assertEqual(filter_low_quality_candidates([a,b,c],t),[b])
        self.assertEqual(filter_low_quality_candidates([a,c],t),[a])
        self.assertIn('FALLBACK_CALIDAD',a.reason)
        self.assertEqual(filter_low_quality_candidates([],t),[])
    def test_gaming(self):
        a,b=candidate(60,80),candidate(90,100)
        t=Transcript([Segment(60,80,'[ÉNFASIS ALTO] '+ 'jugada '*8),Segment(90,100,'jugada '*8)])
        self.assertEqual(filter_low_quality_candidates([a,b],t,style='gaming'),[a])
        self.assertEqual(filter_low_quality_candidates([a,b],t,min_words=8),[a,b])
    def test_cli(self):
        self.assertEqual(build_parser().parse_args(['x.mp4','--min-clip-words','12']).min_clip_words,12)

    def test_hook_trims_dangling_words(self):
        for word in ("en", "de", "del", "para", "por", "con", "sin", "a", "y", "o",
                     "el", "la", "los", "las", "un", "una"):
            with self.subTest(word=word):
                hook = f"Convertir archivos de video {word.upper()} clips"
                self.assertEqual(sanitize_social_copy(hook, is_hook=True), "Convertir archivos de video")
        self.assertEqual(sanitize_social_copy("Convertir archivos de la", is_hook=True), "Convertir archivos")
        self.assertEqual(sanitize_social_copy("Convierte en", is_hook=True), "")
        self.assertEqual(sanitize_social_copy("Convierte videos en clips", is_hook=True), "Convierte videos en clips")

    def test_ass_banner_trims_title_fallback_and_words_cut_by_wrapping(self):
        transcript = Transcript([Segment(0, 8, "Te muestro la conversión")])
        for fields, expected in (
            ({"title": "Convertir archivos de video en clips"}, "CONVERTIR ARCHIVOS DE VIDEO"),
            ({"hook": "Automatización transcripción de archivosmultimedia"}, "AUTOMATIZACIÓN TRANSCRIPCIÓN"),
        ):
            with self.subTest(fields=fields):
                ass = ass_from_transcript(transcript, 0, 8, **fields)
                event = next(line for line in ass.splitlines() if ",HookBanner," in line)
                text = re.sub(r"\{[^}]*\}", "", event.rsplit(",,", 1)[1]).replace(r"\N", " ")
                self.assertEqual(text, expected)

    def test_only_real_questions_close_social_copy(self):
        bodies = (
            "Cuéntame en comentarios: Comienza a automatizar... 👇",
            "Empieza por Rust. ¿qué opinas?",
            "Cómo harías esto?",
            "¿?",
        )
        for style in ("auto", "educar", "vender", "humor", "noticias", "debate", "gaming"):
            for closing in bodies:
                with self.subTest(style=style, closing=closing):
                    copy = sanitize_social_copy(
                        f"Automatizo tareas\nTe muestro mi flujo.\n{closing}",
                        style=style, is_description=True,
                    )
                    title, description, question = copy.splitlines()
                    self.assertEqual(title, "Automatizo tareas")
                    self.assertEqual(description, "Te muestro mi flujo.")
                    self.assertRegex(question, r"¿[^¿?]+\?")
                    self.assertNotEqual(question, closing)

        valid = "¿Qué paso te tomaría más tiempo? Te leo 👇"
        self.assertEqual(sanitize_social_copy(valid, is_description=True), valid)

    def test_editorial_filters_finance_tags_using_clip_transcript(self):
        edited = EditorialCopy(
            "Comparo herramientas", "Te muestro el flujo", "Mira este flujo",
            "Comienza a usar esta herramienta", ["#finanzaspersonales", "#dinero", "#rust"], "",
        )
        for source, expected in (
            ("Transcribo con Ollama y un modelo local.", {"ialocal", "rust"}),
            ("Reviso mis Gastos, pagos y tarjetas.", {"finanzaspersonales", "dinero", "rust"}),
            ("Compruebo el apagado del servicio en Rust.", {"programacion", "rust"}),
        ):
            with self.subTest(source=source):
                clip = edited.apply(candidate(), "educar", source=source)
                self.assertIn(len(clip.hashtags), (4, 5))
                self.assertTrue(expected.issubset(clip.hashtags))
                self.assertEqual("finanzaspersonales" in clip.hashtags, "finanzaspersonales" in expected)
                self.assertEqual("dinero" in clip.hashtags, "dinero" in expected)
                self.assertRegex(clip.descripcion_redes.splitlines()[-1], r"¿[^¿?]+\?")
                self.assertNotIn("Comienza", clip.descripcion_redes)


class SentenceBoundaryTests(unittest.TestCase):
    def sentence(self, start, end, last_word):
        onsets = np.arange(start, end, 0.5)
        words = [Word(float(onset), min(end, float(onset) + 0.43), "contenido") for onset in onsets]
        words[-1] = Word(words[-1].start, end, last_word)
        return Segment(start, end, " ".join(word.text for word in words), words)

    def snap(self, transcript, start, end, minimum=25, maximum=55, video_duration=None):
        return snap_clip_to_sentence_boundaries(
            start, end, transcript, min_duration=minimum, max_duration=maximum,
            video_duration=transcript.total_duration() if video_duration is None else video_duration,
        )

    def test_word_start_padding_and_punctuation_close_with_tail(self):
        transcript = Transcript([
            self.sentence(0.5, 5.0, "previo."),
            self.sentence(5.2, 33.4, "resultado."),
            self.sentence(34.1, 42, "siguiente."),
        ])
        start, end = self.snap(transcript, 6.3, 30.9)
        self.assertAlmostEqual(start, 5.05)
        self.assertAlmostEqual(end, 33.75)
        self.assertEqual(self.snap(transcript, start, end), (start, end))
        self.assertFalse(any(word.start < edge < word.end for edge in (start, end) for word in transcript.words()))

    def test_pause_closes_unpunctuated_sentence_and_caps_tail(self):
        transcript = Transcript([
            self.sentence(0.2, 30.05, "resultado"),
            self.sentence(30.50, 40.05, "ahora."),
            self.sentence(40.17, 45, "después."),
        ])
        self.assertAlmostEqual(self.snap(transcript, 1, 28)[1], 30.40)
        self.assertAlmostEqual(self.snap(transcript, 1, 38)[1], 40.17)

    def test_overrun_finishes_sentence_and_is_accepted_after_visual_reconciliation(self):
        transcript = Transcript([self.sentence(0, 57.5, "cierre.")], duration=60)
        start, end = self.snap(transcript, 0, 54.2)
        self.assertEqual((start, end), (0, 57.85))
        clip = candidate(start, end)
        selection = SelectionResult({}, [], [], True, 0, [])
        self.assertEqual(reconcile_visual(
            [clip], selection, transcript, ClipSettings(1, 25, 55), style="educar", min_words=None,
        ), [clip])

    def test_falls_back_to_previous_complete_sentence_or_drops_unsafe_range(self):
        transcript = Transcript([self.sentence(0, 24, "primero."), self.sentence(25, 64, "segundo.")])
        self.assertEqual(self.snap(transcript, 0, 52), (0, 24.35))
        self.assertEqual(self.snap(transcript, 0, 52, video_duration=56), (0, 24.35))
        self.assertEqual(self.snap(transcript, 0, 52, minimum=30), (0, 0))
        self.assertEqual(self.snap(transcript, 12, 60), (24.85, 64))

    def test_short_proposal_and_heuristic_expand_by_whole_sentences(self):
        transcript = Transcript([
            self.sentence(0, 11, "introducción."), self.sentence(11.5, 27.4, "ejemplo."),
            self.sentence(28, 40.3, "cierre."),
        ], duration=42)
        settings = ClipSettings(1, 25, 55)
        _, clips = normalize_selection({"clips": [{"inicio": 0, "fin": 10.6}]}, transcript, settings)
        self.assertEqual([(clip.start, clip.end) for clip in clips], [(0, 27.75)])
        heuristic = heuristic_candidates(transcript, settings)
        self.assertTrue(heuristic)
        for clip in heuristic:
            self.assertEqual(self.snap(transcript, clip.start, clip.end), (clip.start, clip.end))
        segments = tuple(transcript.segments)
        block = TranscriptBlock("1", segments, segments)
        for prompt in (selection_prompt(transcript, settings), _selector_prompt(block, settings, "educar", "es")):
            self.assertIn("entre 32 y 50 segundos", prompt)
            self.assertIn("25–28 segundos", prompt)

    def test_segment_only_transcript_never_splits_a_segment(self):
        transcript = Transcript([
            Segment(1, 13, "Presento el problema"),
            Segment(13.2, 33, "y explico la solución."),
        ], duration=34)
        self.assertEqual(self.snap(transcript, 3, 12, minimum=10), (0.85, 33.35))

    def test_overlapping_word_times_do_not_produce_unsafe_boundaries(self):
        transcript = Transcript([Segment(0, 8, "Una prueba. Otra demostración.", [
            Word(0, 1, "Una"), Word(1.1, 3, "prueba."), Word(2.8, 4.0, "Otra"),
            Word(4.1, 8, "demostración."),
        ])], duration=9)
        self.assertEqual(self.snap(transcript, 0, 2.9, minimum=2, maximum=8), (0, 8.35))


class PresentationFramingTests(unittest.TestCase):
    ROI = (0.04, 0.14, 0.92, 0.68)

    def graph(self, duration=8, subtitles=None):
        return build_video_filter_complex(
            vertical=True, enhance="off", subtitles=subtitles, burn_subtitles=bool(subtitles),
            viral_fx=bool(subtitles), duration=duration, emphasis=[], pauses=[], fps=10,
            diagram_roi=self.ROI, split_webcam=True, webcam_corner="bottom-right",
        )

    def test_split_screen_geometry_and_short_clip(self):
        graph = self.graph()
        self.assertIn("scale=760:420:force_original_aspect_ratio=increase:flags=lanczos", graph)
        self.assertIn("crop=760:420,cas=0.35", graph)
        self.assertIn("overlay=160:145:", graph)
        self.assertIn("drawbox=x=160:y=145:w=760:h=420:color=0x91EBCB@0.85:t=2", graph)
        self.assertIn("x='iw-(trunc(iw*0.30/2)*2)'", graph)
        self.assertIn("y='ih-(trunc(ih*0.26/2)*2)'", graph)
        self.assertIn("scale=1080:860:force_original_aspect_ratio=decrease", graph)
        self.assertIn("pad=1080:1920:0:580:color=0x12171D", graph)
        self.assertIn(
            "[diag]drawbox=w='trunc(iw*0.28/2)*2':h='trunc(ih*0.25/2)*2':"
            "x='iw-(trunc(iw*0.28/2)*2)':y='ih-(trunc(ih*0.25/2)*2)':"
            "color=0x16191D:t=fill[slide];",
            graph,
        )
        self.assertIn("[slide]split=2[full][detail]", graph)
        self.assertIn(":y=0,scale=1080:860", graph)
        self.assertIn("h=580:color=0x0F141B:t=fill", graph)
        self.assertIn("iw/1.65", graph)
        self.assertIn("enable='gte(t,2.200)*lt(t,5.000)'", graph)
        self.assertNotIn("[zoom]", self.graph(duration=5.2))

    @unittest.skipUnless(shutil.which("ffmpeg"), "FFmpeg no está instalado")
    def test_ffmpeg_shows_full_slide_then_pans_right_then_restores_it(self):
        source = (
            "color=red:s=960x540:r=10:d=8,"
            "drawbox=x=320:y=0:w=320:h=540:color=green:t=fill,"
            "drawbox=x=640:y=0:w=320:h=540:color=blue:t=fill,"
            "drawbox=x=0:y=0:w=960:h=28:color=yellow:t=fill,"
            "drawbox=x=692:y=406:w=268:h=134:color=white:t=fill"
        )
        with TemporaryDirectory() as tmp:
            subtitles = Path(tmp) / "clip.ass"
            transcript = Transcript([Segment(0, 8, "Prueba de la presentación central")])
            write_ass(transcript, 0, 8, subtitles, presentation_layout=True, hook="Mira la presentación")
            graph = self.graph(subtitles=subtitles)
            graph += ";[vout]select='eq(n,10)+eq(n,22)+eq(n,49)+eq(n,55)'[samples]"
            output = subprocess.run(
                ["ffmpeg", "-v", "error", "-f", "lavfi", "-i", source,
                 "-filter_complex", graph, "-map", "[samples]", "-fps_mode", "passthrough",
                 "-pix_fmt", "rgb24", "-f", "rawvideo", "-"],
                capture_output=True, check=True, timeout=30,
            )
        frames = np.frombuffer(output.stdout, dtype=np.uint8).reshape(4, 1920, 1080, 3)
        self.assertGreater(frames[0, 900, 420, 1], 100)  # Green in the panorama.
        self.assertGreater(frames[1, 900, 420, 0], 220)  # Left column at the start of the pan.
        self.assertGreater(frames[2, 900, 650, 2], 220)  # Right column at the end of the pan.
        self.assertGreater(frames[3, 900, 420, 1], 100)  # Panorama restored.
        self.assertTrue(np.all(frames[:, 400, 540] > 240))  # Webcam enlarged.
        self.assertTrue(np.all(frames[1:3, 720, 540, :2] > 200))  # Header visible throughout pan.
        self.assertTrue(np.all(frames[[0, 3], 1240, 1000] < 40))  # PiP masked in both panoramas.
        self.assertTrue(np.all(frames[:, 564, 540] > 10))  # Lit canvas between panels.
        self.assertTrue(np.any(frames[0, 1460:1680, :, 1] > 100))  # Captions are below the slide.

    def classify(self, gray, faces=()):
        image = cv2.cvtColor(gray, cv2.COLOR_GRAY2BGR)
        cascade = Mock()
        cascade.detectMultiScale.return_value = faces
        with TemporaryDirectory() as tmp, patch("clipper.vision.run"), \
                patch("clipper.vision.cv2.imread", return_value=image), \
                patch("clipper.vision.load_face_cascade", return_value=cascade):
            result = detect_layout_cv(Path("slide.mp4"), 0, 20, Path(tmp), 1)
        return result, cascade

    def test_three_text_columns_without_outline_boxes(self):
        slide = np.full((540, 960), 24, np.uint8)
        for x, heading in zip((55, 350, 645), ("Composicion", "Retencion", "Publicacion")):
            cv2.putText(slide, heading, (x, 150), cv2.FONT_HERSHEY_SIMPLEX, 0.9, 220, 2)
            for y in range(185, 390, 24):
                cv2.putText(slide, "Automatizar el proceso", (x, y), cv2.FONT_HERSHEY_SIMPLEX, 0.55, 200, 1)
        detected, _ = self.classify(slide)
        self.assertEqual(detected, DiagramLayout(True, self.ROI, "none"))

    def test_small_pip_face_and_corner_border_fallback(self):
        slide = np.full((540, 960), 24, np.uint8)
        detected, cascade = self.classify(slide, [(772, 420, 45, 45)])
        self.assertEqual(detected, DiagramLayout(True, self.ROI, "bottom-right"))
        self.assertEqual(cascade.detectMultiScale.call_args.kwargs["minSize"], (33, 33))
        self.assertEqual(cascade.detectMultiScale.call_args.kwargs["minNeighbors"], 3)
        self.assertFalse(self.classify(slide)[0].has_diagram)
        slide[400:, 672:] = 170
        self.assertEqual(self.classify(slide)[0].webcam_corner, "bottom-right")
        self.assertEqual(self.classify(slide[:, ::-1])[0].webcam_corner, "bottom-left")

    def test_small_inset_pip_contour_without_haar_detection(self):
        slide = np.full((540, 960), 24, np.uint8)
        cv2.rectangle(slide, (790, 420), (925, 500), 170, -1)
        self.assertEqual(self.classify(slide)[0].webcam_corner, "bottom-right")
        self.assertEqual(self.classify(slide[:, ::-1])[0].webcam_corner, "bottom-left")
        self.assertEqual(self.classify(slide[::-1, :])[0].webcam_corner, "none")

    def test_cli_defaults_to_bottom_right_for_diagrams_without_detected_webcam(self):
        transcript = Transcript([Segment(60, 80, "Te muestro los pasos")])
        for flags, native_vertical, expected_split in (
            ([], False, True),
            (["--split-webcam", "off"], False, False),
            (["--no-vertical"], False, False),
            ([], True, False),
        ):
            with self.subTest(flags=flags, native_vertical=native_vertical), TemporaryDirectory() as tmp:
                args = build_parser().parse_args(["video.mp4", *flags])
                directory = Path(tmp)
                with patch("clipper.cli.detect_layout_cv", return_value=DiagramLayout(True, self.ROI)), \
                        patch("clipper.cli.find_speaker_crop") as speaker, patch("clipper.cli.render_clip") as render:
                    _render_one_clip(
                        args, 1, candidate(), Path("video.mp4"), transcript, directory, directory,
                        "off", "auto", "libx264", None, None, 30, None, "auto", native_vertical,
                    )
                speaker.assert_not_called()
                self.assertEqual(render.call_args.kwargs["split_webcam"], expected_split)
                self.assertEqual(render.call_args.kwargs["webcam_corner"], "bottom-right" if expected_split else "none")
                self.assertIsNone(render.call_args.kwargs["crop"])

    def test_corner_face_is_low_confidence_but_central_face_is_not(self):
        capture = Mock()
        capture.isOpened.return_value = True
        capture.get.side_effect = {cv2.CAP_PROP_FRAME_WIDTH: 960, cv2.CAP_PROP_FRAME_HEIGHT: 540}.get
        capture.read.return_value = True, np.zeros((540, 960, 3), np.uint8)
        cascade = Mock()
        with patch("clipper.framing.cv2.VideoCapture", return_value=capture), \
                patch("clipper.framing.load_face_cascade", return_value=cascade):
            cascade.detectMultiScale.return_value = [(770, 350, 140, 140)]
            _, corner = find_speaker_crop(Path("slide.mp4"), 0, 20)
            cascade.detectMultiScale.return_value = [(400, 220, 140, 140)]
            _, center = find_speaker_crop(Path("talk.mp4"), 0, 20)
        self.assertLess(corner, 0.20)
        self.assertGreater(center, 0.25)

    def test_auto_presentation_works_with_fit_and_yields_to_explicit_crop_modes(self):
        transcript = Transcript([Segment(60, 80, "Te muestro los pasos")])
        for framing in ("fit", "auto", "fill", "face"):
            expected = framing in {"fit", "auto"}
            with self.subTest(framing=framing), TemporaryDirectory() as tmp:
                args = build_parser().parse_args([
                    "video.mp4", "--framing", framing, "--diagram-zoom", "auto", "--split-webcam", "auto",
                ])
                directory = Path(tmp)
                layout = DiagramLayout(True, self.ROI, "bottom-right")
                with patch("clipper.cli.detect_layout_cv", return_value=layout) as detect, \
                        patch("clipper.cli.find_speaker_crop", return_value=((0, 0, 300, 540), 0.9)), \
                        patch("clipper.cli.render_clip") as render:
                    _render_one_clip(
                        args, 1, candidate(), Path("video.mp4"), transcript, directory, directory,
                        "off", "auto", "libx264", None, None, 30, None, "auto", False,
                    )
                self.assertEqual(detect.called, expected)
                self.assertEqual(render.call_args.kwargs["split_webcam"], expected)
                self.assertEqual(render.call_args.kwargs["diagram_roi"], self.ROI if expected else None)

    def test_cli_detects_layout_before_trying_face_crop(self):
        clip = candidate()
        transcript = Transcript([Segment(60, 80, "Te muestro los pasos")])
        args = build_parser().parse_args(["video.mp4", "--diagram-zoom", "off"])
        with TemporaryDirectory() as tmp, \
                patch("clipper.cli.detect_layout_cv", return_value=DiagramLayout(True, self.ROI, "bottom-left")), \
                patch("clipper.cli.find_speaker_crop") as speaker, patch("clipper.cli.render_clip") as render:
            directory = Path(tmp)
            _render_one_clip(
                args, 1, clip, Path("video.mp4"), transcript, directory, directory, "off",
                "auto", "libx264", None, None, 30, None, "auto", False,
            )
            ass = (directory / "clip_01.ass").read_text()
        speaker.assert_not_called()
        self.assertIsNone(render.call_args.kwargs["crop"])
        self.assertTrue(render.call_args.kwargs["split_webcam"])
        self.assertIsNone(render.call_args.kwargs["diagram_roi"])
        self.assertEqual(render.call_args.kwargs["webcam_corner"], "bottom-left")
        self.assertIn(",330,1", ass)
        self.assertIn(",25,1", ass)
