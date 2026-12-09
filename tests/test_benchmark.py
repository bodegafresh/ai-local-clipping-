from contextlib import redirect_stderr
import csv
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from benchmarks.run_benchmark import _distribution, _range_metrics, _roi_iou, build_parser, run_benchmark


class BenchmarkOllama:
    name = "qwen2.5:7b"
    digest = "f" * 64
    literal = "Para detectar cobros duplicados"

    def __init__(self):
        self.loaded = set()
        self.generations = []

    def request(self, endpoint, payload, deadline, limit):
        if endpoint == "/api/version":
            return {"version": "0.40.3"}
        if endpoint == "/api/tags":
            return {"models": [{"name": self.name, "digest": self.digest}]}
        if endpoint == "/api/show":
            return {"capabilities": ["completion"], "model_info": {"qwen2.context_length": 32768}}
        if endpoint == "/api/ps":
            return {"models": [{"name": model, "digest": self.digest, "size_vram": 1000, "context_length": 8192}
                               for model in self.loaded]}
        model = payload["model"]
        self.loaded.add(model)
        self.generations.append(payload)
        properties = payload["format"]["properties"]
        if "evidence" in properties:
            result = {"title": "Detecta cobros duplicados", "description": "Compara fecha, comercio y monto.",
                      "hook": "Revisa tus cobros", "cta": "Cuéntame qué revisarías en la boleta",
                      "hashtags": ["gastos", "presupuesto", "finanzas", "ahorro"], "evidence": self.literal}
        elif "lineas" in properties:
            line_count = len(payload["prompt"].split("LÍNEAS NUMERADAS:\n", 1)[1].splitlines())
            result = {"lineas": [self.literal] * line_count}
        else:
            result = {
                "resumen": {"general": "Ejemplos", "temas": ["gastos"], "tono": "tutorial", "audiencia": "general"},
                "estilo_aplicado": "educar",
                "clips": [{"inicio": start, "fin": end, "score": 0.93, "razon": "Una acción concreta y completa",
                           "evidencia": self.literal}
                          for start, end in ((18, 42), (57, 81))],
            }
        return {"done": True, "done_reason": "stop", "response": json.dumps(result), "eval_count": 100,
                "prompt_eval_count": 250, "eval_duration": 2_000_000_000}


class BenchmarkTests(unittest.TestCase):
    def test_production_specialists_with_simulated_ollama_and_private_review(self):
        ollama = BenchmarkOllama()
        with TemporaryDirectory() as directory:
            args = build_parser().parse_args([
                "--output-dir", directory, "--roles", "selector,editorial",
                "--models", f"{ollama.name},missing:latest", "--chunk-chars", "6000", "--review-pack",
            ])
            with redirect_stderr(io.StringIO()):
                out = run_benchmark(args, transport_factory=lambda host: ollama)
            report = json.loads((out / "benchmark.json").read_text())
            rows = report["trials"]
            self.assertEqual([row["status"] for row in rows].count("complete"), 7)
            self.assertEqual([row["reason"] for row in rows].count("model_not_installed"), 2)
            cold, = [row for row in rows if row["phase"] == "cold" and row["status"] == "complete"]
            self.assertFalse(cold["ollama_before"]["resident"])
            self.assertEqual(cold["ollama_after"]["size_vram_bytes"], 1000)
            self.assertEqual(cold["deterministic_metrics"]["range_matches_iou_50"], 2)
            self.assertEqual(cold["generation_tps_median"], 50)
            self.assertEqual(cold["prompt_tokens"], 250)
            self.assertEqual(cold["model_digest"], ollama.digest)
            warm = [row for row in rows if row["phase"] == "warm"]
            self.assertEqual(len(warm), 6)
            self.assertTrue(all(row["ollama_before"]["resident"] for row in warm))
            self.assertTrue(all(row["deterministic_metrics"]["editorial_evidence_present"]
                                for row in warm if row["role"] == "editorial"))
            self.assertTrue(all(call["options"]["seed"] == 42 for call in ollama.generations))
            self.assertTrue(all(call["options"]["num_ctx"] == 8192 for call in ollama.generations))
            self.assertIn("contract_success_rate", report["summary"][0])
            for filename in ("benchmark.json", "benchmark.csv"):
                self.assertNotIn(ollama.literal, (out / filename).read_text())
                self.assertNotIn(directory, (out / filename).read_text())
            with (out / "benchmark.csv").open() as stream:
                self.assertEqual(len(list(csv.DictReader(stream))), len(rows))
            blinded = (out / "blind-review.json").read_text()
            key = (out / "blind-review-key.json").read_text()
            self.assertIn(ollama.literal, blinded)
            self.assertNotIn(ollama.name, blinded)
            self.assertIn(ollama.name, key)
            self.assertNotIn(ollama.literal, key)

    def test_truncated_editorial_trials_report_fallback_and_exclude_warmup(self):
        class TruncatingOllama(BenchmarkOllama):
            def request(self, endpoint, payload, deadline, limit):
                data = super().request(endpoint, payload, deadline, limit)
                if endpoint == "/api/generate":
                    data["done_reason"] = "length"
                if endpoint == "/api/ps":
                    data["models"] = []
                return data

        fake = TruncatingOllama()
        with TemporaryDirectory() as directory:
            args = build_parser().parse_args([
                "--output-dir", directory, "--roles", "editorial", "--models", fake.name,
            ])
            with redirect_stderr(io.StringIO()):
                out = run_benchmark(args, transport_factory=lambda host: fake)
            report = json.loads((out / "benchmark.json").read_text())
            self.assertEqual(len(report["trials"]), 4)
            self.assertEqual([row["phase"] for row in report["trials"]], ["cold"] + ["warm_not_resident"] * 3)
            self.assertTrue(all(row["status"] == "degraded" for row in report["trials"]))
            self.assertTrue(all(row["fallback_count"] == 1 for row in report["trials"]))
            self.assertEqual(report["summary"][1]["truncation_rate"], 1.0)

    def test_interval_matching_roi_and_small_samples(self):
        metrics = _range_metrics([(0, 10), (0, 9), (10, 20)], [(0, 10), (10, 20)])
        self.assertEqual(metrics["range_matches_iou_50"], 2)
        self.assertAlmostEqual(metrics["range_precision_iou_50"], 2 / 3)
        self.assertIsNone(_roi_iou((0, 0, 1, 1), None))
        self.assertEqual(_roi_iou((0, 0, 1, 1), (0, 0, .5, .5)), .25)
        self.assertIsNone(_distribution([])["median"])
        self.assertNotIn("p95_linear", _distribution([1, 2, 8]))
        self.assertIn("p95_linear", _distribution(list(range(20))))
