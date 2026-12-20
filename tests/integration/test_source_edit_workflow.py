from __future__ import annotations

import json
from pathlib import Path
import shutil
import socket
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from clipper.checkpoints import file_hash
from clipper.cli import main
from clipper.source_edit.session import Session
from clipper.social.importer import ingest_clips
from clipper.social.repository import Repository

FIRST = ("El correo del banco crea una fila en la planilla. "
         "Así puedes revisar todos los gastos al final del mes.")
SECOND = ("Si llega un correo duplicado la planilla conserva una sola fila. "
          "La prueba comprueba que los montos se mantienen correctos.")


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "FFmpeg requerido")
class SourceEditWorkflow(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.source = self.root / "source.mp4"
        self.speech = self.root / "speech.json"
        self.session = self.root / "session"
        self.clips = self.root / "clips.json"
        self.cache = self.root / "cache"
        self.flags = ["--source-edit-session", str(self.session), "--offline", "--source-edit-budget", "0",
                      "--cache-dir", str(self.cache), "--resume", "-o", str(self.clips),
                      "--ollama-host", "http://127.0.0.1:1"]
        original_connect = socket.socket.connect

        def loopback_only(sock, address):
            if isinstance(address, tuple) and address[0] not in {"127.0.0.1", "::1"}:
                raise AssertionError(f"Intento de conexión fuera de loopback: {address[0]}")
            return original_connect(sock, address)

        guard = patch.object(socket.socket, "connect", new=loopback_only)
        guard.start()
        self.addCleanup(guard.stop)

    def fixture(self, *, no_audio=False, moving=False, vertical=False):
        size = "180x320" if vertical else "320x180"
        video = f"testsrc2=s={size}:r=12" if moving else f"color=navy:s={size}:r=12"
        duration = 6 if no_audio else 112
        command = ["ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i", video]
        if not no_audio:
            command += ["-f", "lavfi", "-i", "sine=frequency=440:sample_rate=24000",
                        "-af", "volume=0:enable='between(t,8,103)'", "-c:a", "aac"]
        subprocess.run([*command, "-t", str(duration), "-c:v", "libx264", "-threads", "2",
                        "-preset", "ultrafast", "-pix_fmt", "yuv420p", str(self.source)],
                       check=True, capture_output=True, timeout=30)
        self.speech.write_text(json.dumps({"language": "es", "duration": duration, "segments": [
            {"start": 0, "end": 7, "text": FIRST}, {"start": 104, "end": 111, "text": SECOND},
        ]}), encoding="utf-8")

    def run_source(self, *flags):
        return main([str(self.source), *self.flags, *map(str, flags)])

    def test_plan_only_reuse_review_comparison_and_metadata_without_media_reprocessing(self):
        self.fixture()
        fingerprint = file_hash(self.source)
        common = ("--transcript", self.speech)
        self.assertEqual(self.run_source("--source-edit", "plan", *common), 0)
        self.assertFalse(self.clips.exists())
        self.assertFalse((self.session / "versions").exists())
        self.assertEqual(self.run_source("--source-edit", "only", *common), 0)
        version = self.session / "versions" / "v001"
        report = json.loads((version / "edit_report.json").read_text())
        self.assertEqual(report["cuts"], 1)
        self.assertAlmostEqual(report["removed_seconds"], 91, delta=.15)
        self.assertFalse(self.clips.exists())
        self.assertEqual(fingerprint, file_hash(self.source))
        with patch("clipper.cli.transcribe_audio", side_effect=AssertionError("Whisper repetido")), patch(
            "clipper.source_edit.session.analyze", side_effect=AssertionError("SOURCE_EDITOR repetido")
        ):
            self.assertEqual(self.run_source("--source-edit", "review", "--source-edit-version", "v001"), 0)
            self.assertEqual(self.run_source("--source-edit", "review", "--source-edit-action", "approve",
                                             "--source-edit-version", "v001"), 0)
            self.assertEqual(self.run_source("--source-edit", "review", "--source-edit-action", "reject",
                                             "--source-edit-version", "v001"), 0)
        self.assertEqual(Session.open(self.session).review_status("v001"), "REJECTED")
        with patch("clipper.cli.transcribe_audio", side_effect=AssertionError("Whisper repetido")):
            self.assertEqual(self.run_source("--source-edit", "only", "--source-edit-profile", "balanced"), 0)
        self.assertEqual(len(Session.open(self.session).compare()), 3)
        playback = ("--style", "educar", "--clips", "1", "--min-duration", "5", "--max-duration", "30",
                    "--min-clip-words", "5", "--no-vision", "--no-editorial", "--no-polish-subtitles",
                    "--no-vertical", "--enhance-video", "off", "--viral-fx", "off")
        render_dir = self.root / "render"
        with patch("clipper.cli.transcribe_audio", side_effect=AssertionError("Whisper repetido")), patch(
            "clipper.source_edit.session.analyze", side_effect=AssertionError("SOURCE_EDITOR repetido")
        ):
            self.assertEqual(self.run_source(*playback, "--clip-source", "original"), 0)
            self.assertEqual(self.run_source(*playback, "--clip-source", "edited", "--source-edit-version", "v002",
                                             "--render-dir", render_dir), 0)
        payload = json.loads(self.clips.read_text())
        clip = payload["clips"][0]
        self.assertIsNone(clip["source_url_timestamp"])
        self.assertEqual(clip["trazabilidad"]["source_version"], "v002")
        self.assertGreaterEqual(len(clip["trazabilidad"]["original_intervals"]), 2)
        db = Repository(self.root / "social.sqlite3")
        db.migrate()
        with db.connect() as conn:
            ingest_clips(conn, self.clips)
            features = json.loads(conn.execute("SELECT features FROM clip_versions").fetchone()[0])
        self.assertEqual(features["source_kind"], "edited")
        self.assertEqual(features["source_edit_profile"], "balanced")
        rendered = Path(clip["archivo"])
        rendered_hash = file_hash(rendered)
        with patch("clipper.cli.transcribe_audio", side_effect=AssertionError("Whisper repetido")), patch(
            "clipper.cli.select_clips", side_effect=AssertionError("Selección repetida")
        ):
            self.assertEqual(self.run_source("--source-edit", "review", "--source-edit-action", "register-publication",
                                             "--source-edit-version", "v002", "--source-url", "https://youtu.be/edited",
                                             "--source-edit-refresh", self.clips), 0)
        payload = json.loads(self.clips.read_text())
        self.assertIn("https://youtu.be/edited?t=", payload["clips"][0]["source_url_timestamp"])
        self.assertEqual(file_hash(rendered), rendered_hash)
        selected = self.session / "versions" / "v002"
        original_edit_hash = file_hash(selected / "edited.mp4")
        corrected = json.loads((selected / "edit_plan.json").read_text())
        corrected["decisions"][0]["action"] = "KEEP"
        revised = self.root / "corrected.json"
        revised.write_text(json.dumps(corrected), encoding="utf-8")
        self.assertEqual(self.run_source("--source-edit", "only", "--source-edit-plan-in", revised), 0)
        new_report = json.loads((self.session / "versions/v003/edit_report.json").read_text())
        self.assertEqual(new_report["cuts"], 0)
        self.assertEqual(file_hash(selected / "edited.mp4"), original_edit_hash)

    def test_automatic_and_strict_render_failure(self):
        self.fixture()
        args = ("--source-edit", "on", "--transcript", self.speech, "--style", "educar", "--clips", "1",
                "--min-duration", "5", "--max-duration", "30", "--min-clip-words", "5",
                "--no-vision", "--no-editorial", "--no-vertical", "--enhance-video", "off",
                "--no-polish-subtitles", "--viral-fx", "off")
        from clipper.schema import ClipError

        with patch("clipper.source_edit.session.render_edited", side_effect=KeyboardInterrupt):
            self.assertEqual(self.run_source(*args), 130)
            self.assertFalse(Session.open(self.session).version_dirs())
        with patch("clipper.source_edit.session.render_edited", side_effect=ClipError("FFmpeg de prueba")):
            self.assertEqual(self.run_source(*args), 1)
            self.assertFalse(self.clips.exists())
            self.assertFalse(Session.open(self.session).version_dirs())
            self.assertEqual(self.run_source(*args, "--source-edit-fallback", "original"), 0)
            self.assertEqual(json.loads(self.clips.read_text())["clips"][0]["trazabilidad"]["source_version"], "original")
        self.assertEqual(self.run_source(*args), 0)
        final = json.loads(self.clips.read_text())["clips"][0]
        self.assertEqual(final["trazabilidad"]["source_version"], "v001")
        self.assertTrue(Path(final["archivo"]).is_file())
        self.assertTrue(Path(final["subtitulos"]).is_file())

    def test_moving_presentation_is_kept_and_audio_less_vertical_can_finish(self):
        self.fixture(moving=True)
        self.assertEqual(self.run_source("--source-edit", "only", "--transcript", self.speech), 0)
        report = json.loads((self.session / "versions/v001/edit_report.json").read_text())
        self.assertEqual(report["cuts"], 0)
        self.source.unlink()
        self.session = self.root / "vertical"
        self.flags[1] = str(self.session)
        self.fixture(no_audio=True, vertical=True)
        self.assertEqual(self.run_source("--source-edit", "only"), 0)
        data = json.loads((self.session / "versions/v001/validation.json").read_text())
        self.assertEqual(data["audio_tracks"], 0)
        self.assertEqual(data["video_dimensions"], [180, 320])

    def test_acoustic_filler_and_restoring_a_moved_artifact(self):
        duration = 6
        expression = "0.2*sin(2*PI*440*t)*(between(t,0.4,1.1)+between(t,2,2.35)+between(t,3,4.4))"
        subprocess.run([
            "ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i", "color=navy:s=320x180:r=25",
            "-f", "lavfi", "-i", f"aevalsrc='{expression}':s=24000", "-t", str(duration),
            "-c:v", "libx264", "-threads", "2", "-c:a", "aac", str(self.source),
        ], check=True, capture_output=True, timeout=30)
        self.speech.write_text(json.dumps({
            "language": "es", "duration": duration,
            "segments": [{"start": .4, "end": 4.4, "text": "La eh planilla.",
                          "words": [{"start": .4, "end": 1.1, "text": "La"},
                                    {"start": 2, "end": 2.35, "text": "eh"},
                                    {"start": 3, "end": 4.4, "text": "planilla."}]}],
        }), encoding="utf-8")
        self.assertEqual(self.run_source("--source-edit", "only", "--transcript", self.speech), 0)
        version = self.session / "versions/v001"
        plan = json.loads((version / "edit_plan.json").read_text())
        self.assertEqual(plan["decisions"][0]["category"], "FILLER_SOUND")
        self.assertEqual(plan["decisions"][0]["action"], "REMOVE")
        self.assertNotIn(" eh ", (version / "edited_transcript.json").read_text())
        moved = self.root / "moving.mp4"
        expected = file_hash(version / "edited.mp4")
        (version / "edited.mp4").rename(moved)
        self.assertEqual(self.run_source("--source-edit", "review", "--source-edit-action", "restore-artifact",
                                         "--source-edit-version", "v001", "--source-edit-artifact", moved), 0)
        self.assertEqual(file_hash(version / "edited.mp4"), expected)

    def test_remote_acquisition_persists_file_and_can_be_resolved_offline(self):
        self.fixture(no_audio=True)
        url = "https://www.tiktok.com/@example/video/123"
        flags = [flag for flag in self.flags if flag != "--offline"]

        def local_fixture(_url, directory):
            return Path(shutil.copyfile(self.source, directory / "download.mp4"))

        with patch("clipper.source_edit.session.download_video", side_effect=local_fixture) as download:
            self.assertEqual(main([url, *flags, "--source-edit", "only"]), 0)
            download.assert_called_once()
        session = Session.open(self.session)
        self.assertEqual(session.source["acquisition_url"], url)
        self.assertIsNone(session.publication("v001"))
        self.source.unlink()
        with patch("clipper.source_edit.session.download_video") as download:
            self.assertEqual(main([url, *self.flags, "--source-edit", "only"]), 0)
            download.assert_not_called()
        self.assertEqual(len(session.version_dirs()), 1)

    def test_vfr_and_multiple_audio_tracks_survive_a_no_cut_edit(self):
        subprocess.run([
            "ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=320x180:r=25",
            "-f", "lavfi", "-i", "sine=f=220", "-f", "lavfi", "-i", "sine=f=330",
            "-t", "6", "-map", "0:v:0", "-map", "1:a:0", "-map", "2:a:0",
            "-vf", "select='lt(t,3)+not(mod(n,5))'", "-fps_mode", "vfr", "-threads", "2",
            "-c:v", "libx264", "-c:a", "aac", str(self.source),
        ], check=True, capture_output=True, timeout=30)
        self.speech.write_text(json.dumps({
            "duration": 6, "segments": [{"start": 0.1, "end": 5.5, "text": FIRST}],
        }), encoding="utf-8")
        self.assertEqual(self.run_source("--source-edit", "only", "--transcript", self.speech), 0)
        version = self.session / "versions/v001"
        validation = json.loads((version / "validation.json").read_text())
        self.assertEqual(validation["audio_tracks"], 2)
        from clipper.source_edit.analysis import probe_streams

        original = probe_streams(self.source)[0]
        edited = probe_streams(version / "edited.mp4")[0]
        self.assertEqual(edited["nb_frames"], original["nb_frames"])
        self.assertEqual(edited["avg_frame_rate"], original["avg_frame_rate"])
        self.assertNotEqual(edited["avg_frame_rate"], edited["r_frame_rate"])

    def test_long_silent_intro_with_asr_hallucination_and_real_signal_afterwards(self):
        subprocess.run([
            "ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=navy:s=160x90:r=60",
            "-f", "lavfi", "-i", "sine=f=440:r=48000", "-af", "volume=0:enable='lt(t,458.73)'",
            "-t", "466", "-c:v", "libx264", "-threads", "2", "-preset", "ultrafast", "-c:a", "libopus",
            str(self.source),
        ], check=True, capture_output=True, timeout=90)
        original_hash = file_hash(self.source)
        self.speech.write_text(json.dumps({"duration": 466, "segments": [
            {"start": 15, "end": 28, "text": "Suscríbete al canal. Suscríbete al canal."},
            {"start": 460, "end": 464, "text": FIRST},
        ]}), encoding="utf-8")
        self.assertEqual(self.run_source("--source-edit", "only", "--transcript", self.speech,
                                         "--source-edit-validation", "full"), 0)
        version = self.session / "versions/v001"
        evidence = json.loads((self.session / "analysis/asr_validation.json").read_text())
        self.assertEqual([item["action"] for item in evidence["findings"]], ["discard"])
        self.assertGreater(evidence["track_silences"][0][0][1], 458.7)
        self.assertLess(evidence["track_silences"][0][0][1], 458.8)
        self.assertIn("Suscríbete", (self.session / "analysis/transcript.raw.json").read_text())
        self.assertNotIn("Suscríbete", (version / "edited_transcript.json").read_text())
        self.assertEqual(json.loads((version / "edit_report.json").read_text())["cuts"], 1)
        report = json.loads((version / "validation.json").read_text())
        self.assertEqual(report["software_decode"], "passed")
        self.assertTrue(report["dts_by_stream"])
        self.assertFalse(list(version.glob("*.srt")))
        self.assertTrue((version / "review" / "transcript.srt").is_file())
        self.assertFalse(self.clips.exists())
        self.assertEqual(file_hash(self.source), original_hash)

    def test_exact_no_cut_copy_of_mkv_keeps_opus_and_uses_second_track_for_asr(self):
        self.source = self.root / "obs.mkv"
        subprocess.run([
            "ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=navy:s=160x90:r=25",
            "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo",
            "-f", "lavfi", "-i", "sine=f=440:r=48000",
            "-map", "0:v", "-map", "1:a", "-map", "2:a", "-t", "7", "-c:v", "libx264",
            "-threads", "2", "-c:a", "libopus", str(self.source),
        ], check=True, capture_output=True, timeout=30)
        self.speech.write_text(json.dumps({"segments": [{"start": 1, "end": 6, "text": FIRST}]}), encoding="utf-8")
        self.assertEqual(self.run_source("--source-edit", "only", "--transcript", self.speech), 0)
        version = Session.open(self.session).select(None)
        self.assertEqual(version.video.name, "edited.mkv")
        self.assertEqual(file_hash(version.video), file_hash(self.source))
        self.assertEqual(version.manifest["processing_status"], "NO_CHANGES")
        analysis = json.loads((self.session / "analysis/asr_validation.json").read_text())
        self.assertEqual(analysis["selected_audio_track"], 1)
        self.assertEqual(analysis["findings"], [])

    def test_multiple_silences_with_confirmed_incidental_pip(self):
        subprocess.run([
            "ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=navy:s=320x180:r=12",
            "-f", "lavfi", "-i", "testsrc2=s=80x36:r=12",
            "-f", "lavfi", "-i", "sine=f=440:r=48000",
            "-filter_complex", "[0:v][1:v]overlay=W-w:H-h[v];[2:a]volume=0:enable='between(t,3,7)+between(t,10,15)'[a]",
            "-map", "[v]", "-map", "[a]", "-t", "18", "-c:v", "libx264",
            "-threads", "2", "-c:a", "aac", str(self.source),
        ], check=True, capture_output=True, timeout=30)
        self.speech.write_text(json.dumps({"segments": [
            {"start": .2, "end": 2, "text": FIRST}, {"start": 7.5, "end": 9, "text": SECOND},
            {"start": 15.5, "end": 17.5, "text": FIRST},
        ]}), encoding="utf-8")
        from clipper.vision import DiagramLayout

        # Only the face classification is controlled. The motion, masks and A/V paths use real media.
        pip = DiagramLayout(True, None, "bottom-right")
        with patch("clipper.vision.detect_layout_cv", return_value=pip):
            self.assertEqual(self.run_source("--source-edit", "only", "--transcript", self.speech,
                                             "--source-edit-silence-threshold", "2",
                                             "--source-edit-silence-retain", "1",
                                             "--source-edit-validation", "full"), 0)
        version = self.session / "versions/v001"
        plan = json.loads((version / "edit_plan.json").read_text())
        self.assertEqual(len(plan["removed"]), 2)
        self.assertTrue(all("incidental_webcam" in item["evidence"] for item in plan["decisions"]))
        validation = json.loads((version / "validation.json").read_text())
        self.assertEqual(len(validation["visual_samples"]), 3)

    def test_trim_silent_intro_explicitly_when_desktop_changes(self):
        subprocess.run([
            "ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=160x90:r=12",
            "-f", "lavfi", "-i", "sine=f=440:r=48000",
            "-af", "volume=0:enable='lt(t,8)'", "-t", "14",
            "-c:v", "libx264", "-threads", "2", "-c:a", "aac", str(self.source),
        ], check=True, capture_output=True, timeout=30)
        fingerprint = file_hash(self.source)
        self.speech.write_text(json.dumps({"segments": [{"start": 8.4, "end": 13, "text": FIRST}]}), encoding="utf-8")
        flags = ("--source-edit", "only", "--source-edit-silence-threshold", "4",
                 "--source-edit-silence-retain", "2")
        self.assertEqual(self.run_source(*flags, "--transcript", self.speech), 0)
        before = self.session / "versions/v001"
        self.assertEqual(file_hash(before / "edited.mp4"), fingerprint)
        self.assertEqual(self.run_source(*flags, "--source-edit-trim-silent-intro"), 0)
        version = self.session / "versions/v002"
        report = json.loads((version / "edit_report.json").read_text())
        self.assertEqual(report["cuts"], 1)
        self.assertAlmostEqual(report["edited_duration"], 8, delta=.2)
        plan = json.loads((version / "edit_plan.json").read_text())
        self.assertIn("explicit_intro_permission", plan["decisions"][0]["evidence"])
        self.assertEqual(file_hash(self.source), fingerprint)
        self.assertEqual(file_hash(before / "edited.mp4"), fingerprint)
        self.assertFalse(self.clips.exists())

    def test_b102_profile_comparison_and_diagnostic_frames(self):
        subprocess.run([
            "ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=navy:s=160x90:r=12",
            "-f", "lavfi", "-i", "sine=f=440:r=48000",
            "-af", "volume=0:enable='between(t,5,39)+between(t,44,52)'", "-t", "57",
            "-c:v", "libx264", "-threads", "2", "-c:a", "aac", str(self.source),
        ], check=True, capture_output=True, timeout=30)
        self.speech.write_text(json.dumps({"segments": [
            {"start": 1, "end": 4.8, "text": "Se terminó el tiempo, volvemos en unos minutos."},
            {"start": 39.2, "end": 41, "text": "Acabó el descanso. Continuamos."},
            {"start": 42, "end": 43.8, "text": "Voy a esperar la respuesta de Codex."},
            {"start": 52.2, "end": 56, "text": "Ahí respondió. Analicemos el error HTTP 503."},
        ]}), encoding="utf-8")
        for profile in ("conservative", "balanced", "aggressive"):
            self.assertEqual(self.run_source("--source-edit", "only", "--source-edit-profile", profile,
                                             "--transcript", self.speech), 0)
        for number, expected in ((1, 0), (2, 1), (3, 2)):
            path = self.session / f"versions/v{number:03}"
            report = json.loads((path / "edit_report.json").read_text())
            self.assertEqual(report["cuts"], expected)
            self.assertIn("HTTP 503", (path / "edited_transcript.json").read_text())
        from clipper.source_edit.diagnostics import export_bundle, replay_bundle
        target = self.root / "evidence.zip"
        report = export_bundle(self.session, target, level="standard", version_id="v003", frames=1)
        self.assertEqual(len(report["media"]), 3)
        self.assertTrue(replay_bundle(target)["matches_export"])

    def test_b102_human_review_publishes_new_version_without_model(self):
        subprocess.run([
            "ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=160x90:r=12",
            "-f", "lavfi", "-i", "sine=f=440:r=48000",
            "-af", "volume=0:enable='between(t,3,13)'", "-t", "18",
            "-c:v", "libx264", "-threads", "2", "-c:a", "aac", str(self.source),
        ], check=True, capture_output=True, timeout=30)
        self.speech.write_text(json.dumps({"segments": [
            {"start": .2, "end": 2.5, "text": "Esperemos a que compile el proyecto."},
            {"start": 13.5, "end": 16, "text": "Ya terminó. Explicamos el resultado."},
        ]}), encoding="utf-8")
        flags = ("--source-edit", "only", "--source-edit-silence-threshold", "4",
                 "--source-edit-silence-retain", "2")
        self.assertEqual(self.run_source(*flags, "--transcript", self.speech), 0)
        base = self.session / "versions/v001"
        plan = json.loads((base / "edit_plan.json").read_text())
        self.assertIn("Exportar decisiones JSON", (base / "edit_report.html").read_text())
        before = file_hash(base / "edited.mp4")
        self.assertEqual(plan["decisions"][0]["action"], "REVIEW")
        from clipper.checkpoints import fingerprint
        from clipper.source_edit.diagnostics import export_bundle, replay_bundle

        decision = {**plan["decisions"][0], "action": "SHORTEN", "start": plan["decisions"][0]["start"] + .25}
        payload = {"schema_version": plan["schema_version"], "source_sha256": plan["source_sha256"],
                   "duration": plan["duration"], "review_base_version": "v001",
                   "review_plan_sha256": fingerprint(plan), "confirm_visual_review": True, "decisions": [decision]}
        review = self.root / "review.json"
        review.write_text(json.dumps(payload), encoding="utf-8")
        with patch("clipper.source_edit.session.analyze", side_effect=AssertionError("new inference")):
            self.assertEqual(self.run_source(*flags, "--source-edit-plan-in", review), 0)
        result = json.loads((self.session / "versions/v002/edit_plan.json").read_text())
        self.assertEqual(result["removed"][0]["start"], decision["start"])
        self.assertEqual(file_hash(base / "edited.mp4"), before)
        bundle = self.root / "safe.zip"
        export_bundle(self.session, bundle, version_id="v002")
        self.assertTrue(replay_bundle(bundle)["matches_export"])

    def test_offline_rejects_unavailable_remote_without_downloading(self):
        with patch("clipper.source_edit.session.download_video") as download:
            self.assertEqual(main(["https://youtu.be/example", *self.flags, "--source-edit", "only"]), 1)
            download.assert_not_called()
