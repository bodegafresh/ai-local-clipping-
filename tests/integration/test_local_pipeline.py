"""Integración opt-in con FFmpeg real y HTTP Ollama simulado en loopback."""
from __future__ import annotations

from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Event, Thread
from time import monotonic, sleep
import unittest

from clipper.checkpoints import file_hash
from validate_local import check_exports


LESSON = (
    "Primero separa el contrato del servicio y la implementación. Después verifica el resultado con un caso "
    "que puedas repetir. Conserva los datos de entrada para comparar el comportamiento de las dos versiones. "
)


@contextmanager
def simulated_ollama():
    state = {"calls": [], "stall": False, "received": Event(), "release": Event()}

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_args):
            pass

        def do_GET(self):
            if self.path == "/api/ps":
                self.reply({"models": []})
            else:
                self.reply({"models": [{"name": "text:latest", "digest": "a" * 64}]})

        def do_POST(self):
            request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            if self.path == "/api/show":
                self.reply({"capabilities": ["completion"]})
                return
            if self.path != "/api/generate":
                self.send_error(404)
                return
            data = json.loads(request["prompt"].split("SEGMENTOS_JSON: ", 1)[1])
            start = data[0]["inicio"]
            state["calls"].append((start, request["options"]["num_predict"]))
            if state["stall"] and start > 0:
                state["received"].set()
                state["release"].wait(timeout=20)
            content = {"resumen": {"general": "Arquitectura", "temas": ["software"],
                                   "tono": "educativo", "audiencia": "devs"},
                       "clips": [{"inicio": start, "fin": start + 8, "score": .9,
                                  "razon": "Explica un paso completo"}]}
            self.reply({"done": True, "done_reason": "stop", "response": json.dumps(content), "eval_count": 110})

        def reply(self, value):
            body = json.dumps(value).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            try:
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError):
                pass

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}", state
        finally:
            state["release"].set()
            server.shutdown()
            thread.join()


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "FFmpeg/FFprobe requeridos")
class PipelineIntegration(unittest.TestCase):
    def run_cli(self, args, log, *, wait_for=None, env=None):
        with log.open("w", encoding="utf-8") as stream, subprocess.Popen(
            [sys.executable, "-m", "clipper", *map(str, args)],
            stdout=stream, stderr=subprocess.STDOUT, env=env, start_new_session=True,
        ) as process:
            try:
                if wait_for is not None:
                    deadline = monotonic() + 25
                    while not wait_for() and process.poll() is None and monotonic() < deadline:
                        sleep(.025)
                    self.assertTrue(wait_for(), log.read_text())
                    os.killpg(process.pid, signal.SIGINT)
                return process.wait(timeout=60)
            finally:
                if process.poll() is None:
                    os.killpg(process.pid, signal.SIGKILL)

    def fixture(self, root, *, vertical):
        source = root / "source.mp4"
        size = "180x320" if vertical else "320x180"
        subprocess.run([
            "ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i", f"color=steelblue:s={size}:r=12",
            "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=16000", "-t", "27",
            "-c:v", "libx264", "-c:a", "aac", str(source),
        ], check=True, capture_output=True, timeout=20)
        transcript = root / "transcript.json"
        transcript.write_text(json.dumps({
            "idioma": "es", "duracion_segundos": 27,
            "segmentos": [{"inicio": start, "fin": start + 10, "texto": LESSON * 3} for start in (0, 15)],
        }), encoding="utf-8")
        return source, transcript

    def flags(self, root, host, source, transcript, style):
        return [source, "--transcript", transcript, "--style", style,
                "--source-url", "https://www.youtube.com/watch?v=fixture", "--ollama-host", host,
                "--ollama-model", "text", "--no-vision", "--no-editorial", "--no-polish-subtitles",
                "--chunk-chars", "1000", "--chunk-overlap-seconds", "0", "--min-duration", "8",
                "--max-duration", "10", "--clips", "2", "--enhance-video", "off", "--framing", "fit",
                "--diagram-zoom", "off", "--no-clean-audio", "--no-vocal-boost", "--no-isolate-vocals",
                "--audio-mode", "studio", "--render-workers", "1", "--resource-report",
                "--resume", "--cache-dir", root / "cache", "-o", root / "clips.json"]

    def test_tiktok_series_and_cover(self):
        with TemporaryDirectory() as directory, simulated_ollama() as (host, _):
            root = Path(directory)
            source, transcript = self.fixture(root, vertical=False)
            render = root / "render"
            args = self.flags(root, host, source, transcript, "educar")
            args += ["--render-dir", render, "--series", "Python local", "--episode", "4",
                     "--code-layout", "--cover", "--accent", "FE2090",
                     "--hook-variant", "pregunta", "--clips", "1"]
            log = root / "run.log"
            self.assertEqual(self.run_cli(args, log), 0, log.read_text())
            rows = json.loads((root / "clips.json").read_bytes())["clips"]
            self.assertEqual(len(rows), 1)
            row = rows[0]
            self.assertEqual(row["crecimiento"]["episodio"], 4)
            self.assertEqual(row["trazabilidad"]["features"]["series"], "Python local")
            self.assertIn("Python local", (render / "clip_01.txt").read_text())
            self.assertIn("9020FE", (render / "clip_01.ass").read_text())
            self.assertTrue((render / "clip_01.jpg").read_bytes().startswith(b"\xff\xd8"))
            self.assertTrue((render / "clip_01.preview.jpg").is_file())
            meta = json.loads((render / "clip_01.json").read_bytes())
            self.assertEqual(row["crecimiento"], meta["crecimiento"])

    def test_ctrl_c_during_selection_and_render_then_resume(self):
        with TemporaryDirectory() as directory, simulated_ollama() as (host, fake):
            root = Path(directory)
            source, transcript = self.fixture(root, vertical=False)
            output = root / "clips.json"
            report = root / "clips.run.json"
            log = root / "run.log"
            render = root / "render"
            args = self.flags(root, host, source, transcript, "educar")
            fake["stall"] = True
            self.assertEqual(self.run_cli(args, log, wait_for=fake["received"].is_set), 130)
            self.assertFalse(output.exists())
            self.assertEqual(json.loads(report.read_bytes())["status"], "cancelled")
            fake["stall"] = False
            fake["release"].set()
            fake["calls"].clear()
            self.assertEqual(self.run_cli(args, log), 0, log.read_text())
            self.assertEqual([start for start, _ in fake["calls"]], [15])
            self.assertEqual(check_exports(output, None, 2), 2)
            self.assertFalse(render.exists())
            expected = json.loads(output.read_bytes())["clips"]

            # Let real FFmpeg finish clip one. Interrupt a simulated partial write
            # by the second FFmpeg child before any staged media can be published.
            marker = root / "partial"
            wrapper = root / "ffmpeg"
            real_ffmpeg = shutil.which("ffmpeg")
            wrapper.write_text(
                f"#!{sys.executable}\nimport os, sys, time\nfrom pathlib import Path\n"
                f"if sys.argv[-1].endswith('/clip_02.mp4') and not Path({str(marker)!r}).exists():\n"
                f"    Path(sys.argv[-1]).write_bytes(b'partial')\n"
                f"    Path({str(marker)!r}).touch()\n    time.sleep(60)\n"
                f"os.execv({real_ffmpeg!r}, [{real_ffmpeg!r}, *sys.argv[1:]])\n",
                encoding="utf-8",
            )
            wrapper.chmod(0o700)
            env = {**os.environ, "PATH": str(root) + os.pathsep + os.environ["PATH"]}
            output.unlink()
            args += ["--render-dir", render]
            fake["calls"].clear()
            self.assertEqual(self.run_cli(args, log, wait_for=marker.exists, env=env), 130, log.read_text())
            self.assertFalse(output.exists())
            self.assertTrue((render / "clip_01.mp4").is_file())
            self.assertFalse((render / "clip_02.mp4").exists())
            before = file_hash(render / "clip_01.mp4")
            self.assertEqual(self.run_cli(args, log, env=env), 0, log.read_text())
            self.assertEqual(fake["calls"], [])
            stages = json.loads(report.read_bytes())["clips"]
            self.assertEqual([clip["status"] for clip in stages], ["reused", "complete"])
            self.assertEqual(file_hash(render / "clip_01.mp4"), before)
            self.assertEqual(check_exports(output, render, 2), 2)
            actual = json.loads(output.read_bytes())["clips"]
            self.assertEqual([clip["publicacion"] for clip in expected], [clip["publicacion"] for clip in actual])

    def test_vertical_gaming_and_resource_report(self):
        with TemporaryDirectory() as directory, simulated_ollama() as (host, fake):
            root = Path(directory)
            source, transcript = self.fixture(root, vertical=True)
            render = root / "render"
            args = self.flags(root, host, source, transcript, "gaming") + ["--render-dir", render]
            log = root / "run.log"
            self.assertEqual(self.run_cli(args, log), 0, log.read_text())
            self.assertEqual(check_exports(root / "clips.json", render, 2), 2)
            from clipper.social.importer import ingest_clips
            from clipper.social.repository import Repository
            report = json.loads((root / "clips.json").read_text())
            self.assertEqual(len(report["trazabilidad"]["source_hash"]), 64)
            self.assertTrue(all(len(item["trazabilidad"]["render_hash"]) == 64 for item in report["clips"]))
            social = Repository(root / "social.sqlite3")
            social.migrate()
            with social.connect() as db:
                first = ingest_clips(db, root / "clips.json")
                self.assertEqual(first, ingest_clips(db, root / "clips.json"))
                self.assertEqual(len(first["clips"]), 2)
                self.assertTrue(first["clips"][0]["version_id"].startswith("version_"))
            report = json.loads((root / "clips.run.json").read_bytes())
            self.assertEqual(report["resources"]["render_workers_used"], 1)
            self.assertEqual(report["resources"]["snapshots"][-1]["phase"], "after_render")
            self.assertTrue(all(1 <= cap <= 4096 for _, cap in fake["calls"]))
