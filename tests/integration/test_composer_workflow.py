from __future__ import annotations

from contextlib import redirect_stderr, redirect_stdout
import io
import json
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from clipper.checkpoints import file_hash
from clipper.cli import main
from clipper.schema import Segment, Transcript


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "FFmpeg and FFprobe required")
class ComposerWorkflow(unittest.TestCase):
    def setUp(self):
        self.scratch = TemporaryDirectory()
        self.addCleanup(self.scratch.cleanup)
        self.root = Path(self.scratch.name)
        self.project = self.root / "project"

    def video(self, name, visual, duration, *, mute=0, opus=False, alternate_track=False, vfr=False):
        path = self.root / name
        command = ["ffmpeg", "-nostdin", "-y", "-v", "error", "-f", "lavfi", "-i", visual,
                   "-f", "lavfi", "-i", "sine=f=440:r=44100"]
        if alternate_track:
            command += ["-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo", "-map", "0:v", "-map", "2:a", "-map", "1:a"]
        if mute:
            command += ["-af", f"volume=0:enable='lt(t,{mute})'"]
        if vfr:
            command += ["-vf", "select='not(mod(n,2))+not(mod(n,3))'", "-fps_mode", "vfr"]
        subprocess.run([*command, "-t", str(duration), "-c:v", "libx264", "-threads", "2", "-preset", "ultrafast",
                        "-c:a", "libopus" if opus else "aac", str(path)], check=True, capture_output=True, timeout=30)
        return path

    def transcript(self, name, start, end, sentence):
        (self.root / name).write_text(json.dumps({"language": "es", "segments": [
            {"start": start, "end": end, "text": sentence}]}), encoding="utf-8")

    def invoke(self, *args, expected=0):
        stream = io.StringIO()
        with redirect_stdout(stream), redirect_stderr(stream):
            code = main(["compose", *map(str, args)])
        self.assertEqual(code, expected, stream.getvalue())
        return stream.getvalue()

    def read(self, version, kind):
        return json.loads((self.project / "versions" / version / f"{kind}.json").read_text())

    def test_mixed_sources_review_reuse_and_clips(self):
        first = self.video("raw_1.mkv", "color=navy:s=160x90:r=12", 7, opus=True, alternate_track=True)
        second = self.video("raw_2_take_01.mp4", "color=purple:s=96x160:r=23", 7, vfr=True)
        other = self.video("raw_2_take_02.mp4", "color=orange:s=96x160:r=15", 7)
        self.transcript("one.json", .4, 6.5, "La clave es simplificar el correo y convertir cada notificación en una fila completa para revisar los datos con un filtro sin hacer el trabajo a mano.")
        self.transcript("two.json", .4, 6.5, "El resultado demuestra que los datos quedan ordenados correctamente, y la clave es comprobar la cantidad de filas antes de repetir el procesamiento con otro correo.")
        self.transcript("other.json", .4, 3.5, "Fragmento incompleto sin terminar")
        manifest = self.root / "project.json"
        manifest.write_text(json.dumps({"clip_ranges": [[9, 16]], "sources": [
            {"path": first.name, "group": 1, "transcript": "one.json", "audio_track": 1},
            {"path": second.name, "group": 2, "take": 1, "transcript": "two.json"},
            {"path": other.name, "group": 2, "take": 2, "transcript": "other.json"}]}))
        originals = {path: file_hash(path) for path in (first, second, other)}
        self.invoke("build", "--project", self.project, "--manifest", manifest, "--budget", 0, "--offline",
                    "--width", 160, "--height", 90, "--fps", 12, "--resume")
        plan = self.read("v001", "assembly")
        self.assertEqual(plan["choices"], {"1": 0, "2": 1})
        self.assertEqual(plan["spans"][0]["audio_track"], 1)
        self.assertEqual(self.read("v001", "effects"), [])
        validation = self.read("v001", "validation")
        self.assertEqual(validation["status"], "VALIDATED")
        self.assertEqual(len(validation["fidelity_samples"]), 2)
        denied = self.invoke("clips", "--project", self.project, "--version", "v001", expected=1)
        self.assertIn("Aprueba el maestro", denied)
        self.invoke("review", "--project", self.project, "--version", "v001", "--action", "approve")
        self.invoke("clips", "--project", self.project, "--version", "v001", "--", "--clips", 1, "--no-editorial",
                    "--no-vision", "--no-polish-subtitles", "--selection-budget", 0.01, "--no-vertical", "--no-subtitles",
                    "--viral-fx", "off", "--enhance-video", "off", "--no-hook")
        clips = json.loads((self.project / "clips" / "v001" / "clips.json").read_text())
        origins = clips["clips"][0]["trazabilidad"]["original_intervals"]
        self.assertEqual([row["source_id"] for row in origins], plan["selected_sources"])
        correction = self.root / "correction.json"
        correction.write_text(json.dumps({"base_version": "v001", "base_plan_sha256": file_hash(
            self.project / "versions" / "v001" / "assembly.json"), "takes": {"2": 2}}))
        run = self.invoke("build", "--project", self.project, "--corrections", correction, "--resume")
        self.assertIn("Checkpoint de transcripción reutilizado", run)
        self.assertEqual(self.read("v002", "assembly")["choices"], {"1": 0, "2": 2})
        self.assertGreaterEqual(self.read("v002", "validation")["reused_spans"], 1)
        self.invoke("build", "--project", self.project, "--resume")
        self.assertEqual(self.read("v003", "validation")["reused_version"], "v002")
        self.invoke("build", "--project", self.project, "--effects", "subtle", "--resume")
        self.assertTrue(self.read("v004", "effects"))
        output = self.root / "diagnostic.zip"
        self.invoke("diagnostics", "--project", self.project, "--version", "v004", "--output", output)
        with ZipFile(output) as bundle:
            self.assertFalse(any(name.endswith((".mp4", ".srt")) for name in bundle.namelist()))
            self.assertNotIn(b"La clave", bundle.read("source_analysis.json"))
            self.assertNotIn(str(self.root).encode(), bundle.read("assembly.json"))
        self.assertIn('"status": "VALIDATED"', self.invoke("replay", output))
        self.assertEqual({path: file_hash(path) for path in originals}, originals)
        model = self.root / "whisper.pt"
        model.touch()
        rechecked = self.root / "junction.json"
        with patch("clipper.transcribe.transcribe_audio", return_value=Transcript([Segment(.5, 1.5, "Resultado real.")])):
            self.invoke("recheck", "--project", self.project, "--version", "v004", "--at", 7, "--radius", 1,
                        "--whisper-model", model, "--output", rechecked)
        self.assertEqual(len(json.loads(rechecked.read_text())["sources"]), 2)
        self.video(other.name, "color=yellow:s=96x160:r=15", 7)
        self.invoke("build", "--project", self.project, "--resume")
        next_plan = self.read("v005", "assembly")
        self.assertEqual(next_plan["selected_sources"][0], plan["selected_sources"][0])
        self.assertNotEqual(next_plan["selected_sources"][1], self.read("v004", "assembly")["selected_sources"][1])
        self.assertGreaterEqual(self.read("v005", "validation")["reused_spans"], 1)

    def test_silence_cut_and_a_silent_visual_demonstration(self):
        one = self.video("raw_1.mp4", "color=navy:s=160x90:r=12", 48, mute=42)
        two = self.video("raw_2.mkv", "testsrc2=s=160x90:r=12", 48, mute=42, opus=True)
        self.transcript("speech.json", 43, 47, "Terminamos la demostración y observamos el resultado final.")
        speech = self.root / "speech.json"
        rows = json.loads(speech.read_text())
        rows["segments"].insert(0, {"start": 10, "end": 14, "text": "Texto espurio dentro del silencio."})
        speech.write_text(json.dumps(rows))
        manifest = self.root / "sources.json"
        manifest.write_text(json.dumps({"sources": [{"path": path.name, "transcript": "speech.json"}
                                                   for path in (one, two)]}))
        self.invoke("build", "--project", self.project, "--manifest", manifest, "--budget", 0, "--offline",
                    "--plan-only", "--width", 160, "--height", 90)
        plan = self.read("v001", "assembly")
        details = self.read("v001", "source_analysis")
        stable, moving = plan["selected_sources"]
        self.assertTrue(details[stable]["plan"]["removed"])
        self.assertEqual(details[stable]["asr_findings"][0]["action"], "discard")
        self.assertFalse(details[moving]["plan"]["removed"])
        self.assertEqual(sum(row["source_end"] - row["source_start"] for row in plan["spans"] if row["source_id"] == moving),
                         plan["sources"][1]["duration"])
        self.assertFalse((self.project / "versions" / "v001" / "master.mp4").exists())
        correction = self.root / "retain.json"
        cut = next(row for row in details[stable]["plan"]["decisions"] if row["action"] == "SHORTEN")
        correction.write_text(json.dumps({"base_version": "v001", "base_plan_sha256": file_hash(
            self.project / "versions" / "v001" / "assembly.json"), "keep_decisions": {stable: [cut["id"]]}}))
        self.invoke("build", "--project", self.project, "--plan-only", "--corrections", correction, "--resume")
        restored = self.read("v002", "assembly")["spans"]
        self.assertTrue(any(row["source_id"] == stable and row["source_start"] <= cut["start"]
                            and row["source_end"] >= cut["end"] for row in restored))

    def test_corrupt_source_is_not_published(self):
        (self.root / "raw_1.mp4").write_bytes(b"not a video")
        self.invoke("build", "--project", self.project, self.root / "raw_1.mp4", "--budget", 0, expected=1)
        self.assertFalse((self.project / "versions").exists())
        output = self.root / "failure.zip"
        self.invoke("diagnostics", "--project", self.project, "--output", output)
        self.assertIn("MISSING_PLAN", self.invoke("replay", output))
