from contextlib import redirect_stdout, redirect_stderr
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from clipper.cli import main
from clipper.inference import InferenceMetrics, InferenceProfile
from clipper.schema import ClipError
from clipper.telemetry import RunTelemetry, inference_scope


class TelemetryTests(unittest.TestCase):
    def test_inference_units_metrics_and_privacy(self):
        telemetry = RunTelemetry("test")
        data = {"total_duration": 3_000_000_000, "eval_duration": 2_000_000_000, "eval_count": 30,
                "done_reason": "stop", "thinking": "SECRET"}
        kwargs = dict(role="selector", endpoint="https://user:secret@private/path?q=secret",
                      model="user:secret@private", model_digest="not a digest SECRET",
                      response_format="schema", profile=InferenceProfile(seed=42), thinking=False,
                      elapsed_seconds=4, status="ok", http_status=200)
        with inference_scope("block", "2.1"):
            telemetry.inference(InferenceMetrics.build(envelope=data, **kwargs))
            telemetry.inference(InferenceMetrics.build(envelope={"eval_count": 0}, **kwargs))
        one, two = telemetry.report("complete", exit_code=0)["requests"]
        self.assertEqual(one["unit"], {"kind": "block", "id": "2.1"})
        self.assertEqual((one["attempt"], two["attempt"]), (1, 2))
        self.assertEqual(one["ollama"]["tokens_per_second"], 15)
        self.assertEqual(one["ollama"]["total_seconds"], 3)
        self.assertIsNone(two["ollama"]["generation_seconds"])
        self.assertIsNone(two["ollama"]["tokens_per_second"])
        self.assertNotIn("secret", json.dumps(one).lower())
        self.assertEqual(one["options"]["seed"], 42)

    def test_cli_writes_atomic_report_on_success_degraded_error_and_sigint(self):
        cases = (("complete", 0), ("degraded", 0), ("failed", 1), ("cancelled", 130))
        for status, code in cases:
            with self.subTest(status=status), TemporaryDirectory() as directory:
                output = Path(directory) / "clips.json"

                def run(args, workdir, timer, checkpoints, warnings):
                    started = timer.start("ollama_texto")
                    timer.telemetry.event("candidate_rejected", "ranking", reason="low_word_count")
                    if status == "failed":
                        raise ClipError("transcripción privada https://user:password@host/?token=SECRET")
                    if status == "cancelled":
                        raise KeyboardInterrupt
                    if status == "degraded":
                        warnings.append("RESULTADO_DEGRADADO: datos de ejemplo SECRET")
                        timer.telemetry.event("fallback", "editorial", reason="editorial")
                    timer.mark("ollama_texto", started)
                    return 0

                with patch("clipper.cli._run", side_effect=run), redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
                    self.assertEqual(main(["unused.mp4", "--no-cache", "-o", str(output)]), code)
                path = output.with_suffix(".run.json")
                report = json.loads(path.read_text())
                self.assertEqual((report["status"], report["exit_code"]), (status, code))
                self.assertEqual(report["counters"]["by_reason"]["candidate_rejected"]["low_word_count"], 1)
                self.assertEqual(report["stages"][0]["status"], status if code else "complete")
                self.assertEqual(report["stages"][-1]["stage"], "total")
                self.assertNotIn("SECRET", path.read_text())
                self.assertNotIn("password", path.read_text())
