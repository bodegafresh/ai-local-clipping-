import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from clipper.schema import (ClipCandidate, Transcript, Segment, ClipSettings, sanitize_social_copy,
    sanitize_candidate, filter_low_quality_candidates, clip_metadata, build_output, write_clip_text)
from clipper.cli import build_parser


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
