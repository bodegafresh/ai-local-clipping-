"""Measure B10 profiles and warm reuse with a user-supplied local fixture."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import subprocess
import sys
from time import perf_counter

from clipper.checkpoints import atomic_json, file_hash
from clipper.media import probe_duration
from clipper.source_edit.session import Session

PROFILES = ("conservative", "balanced", "aggressive")


def match_cuts(detected: list[dict], expected: list[dict]) -> dict:
    """Greedy one-to-one matches, with at least 50% intersection over union."""
    matches = []
    for index, cut in enumerate(detected):
        for other, label in enumerate(expected):
            overlap = max(0, min(cut["end"], label["end"]) - max(cut["start"], label["start"]))
            union = max(cut["end"], label["end"]) - min(cut["start"], label["start"])
            if union and overlap / union >= 0.5:
                matches.append((overlap / union, index, other))
    used_cuts, used_labels = set(), set()
    for _, index, other in sorted(matches, reverse=True):
        if index not in used_cuts and other not in used_labels:
            used_cuts.add(index)
            used_labels.add(other)
    true_positives = len(used_cuts)
    return {"matched": true_positives, "false_positive": len(detected) - true_positives,
            "false_negative": len(expected) - true_positives,
            "precision": true_positives / len(detected) if detected else None}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("video", type=Path)
    parser.add_argument("--transcript", type=Path, required=True, help="Transcripción JSON de referencia")
    parser.add_argument("--out", type=Path, required=True, help="Directorio nuevo de resultados")
    parser.add_argument("--profile", choices=PROFILES, action="append")
    parser.add_argument("--model", action="append", help="Modelo SOURCE_EDITOR local, repetible")
    parser.add_argument("--budget", type=float, action="append", help="Presupuesto en segundos, repetible")
    parser.add_argument("--labels", type=Path, help="JSON con intervalos esperados en la línea temporal original")
    parser.add_argument("--clip", action="store_true", help="Medir también la producción de clips originales y editados")
    args = parser.parse_args(argv)
    root = args.out.resolve()
    root.mkdir(parents=True, exist_ok=False)
    original = args.video.resolve()
    source_digest = file_hash(original)
    expected = json.loads(args.labels.read_text()) if args.labels else None
    measurements = {"schema_version": 1, "source_sha256": source_digest, "original_duration": probe_duration(original),
                    "python": ".".join(map(str, sys.version_info[:3])), "cases": []}
    profiles = args.profile or PROFILES
    variants = [(profile, model, budget) for profile in profiles
                for model in (args.model or [None]) for budget in (args.budget or [0])]

    def run_case(folder, label, flags, *, mode="only"):
        output = folder / f"{label}.json"
        command = [sys.executable, "-m", "clipper", str(original), "--offline", "-o", str(output),
                   "--source-edit-session", str(folder / "session"), "--cache-dir", str(folder / "cache"),
                   "--source-edit", mode, "--resource-report", *flags]
        started = perf_counter()
        with (folder / f"{label}.log").open("w", encoding="utf-8") as log:
            result = subprocess.run(command, stdout=log, stderr=subprocess.STDOUT)
        suffix = ".source-edit.run.json" if mode == "only" else ".run.json"
        report = output.with_suffix(suffix)
        detail = json.loads(report.read_text()) if report.is_file() else {}
        requests = [item for item in detail.get("requests", []) if item.get("role") == "source_editor"]
        generated = [item["ollama"]["generated_tokens"] for item in requests if item.get("ollama")
                     and item["ollama"]["generated_tokens"] is not None]
        return {"wall_seconds": perf_counter() - started, "exit_code": result.returncode,
                "source_editor_requests": len(requests), "source_editor_generate_tokens": sum(generated) if generated else None,
                "cache_hits": detail.get("counters", {}).get("by_reason", {}).get("cache", {}).get("hit"),
                "resources": detail.get("resources")}

    success = True
    for number, (profile, model, budget) in enumerate(variants, 1):
        folder = root / f"{number:02d}-{profile}"
        folder.mkdir()
        settings = ["--transcript", str(args.transcript.resolve()), "--source-edit-profile", profile,
                    "--source-edit-budget", str(budget)]
        if model:
            settings += ["--source-edit-model", model]
        first = run_case(folder, "first", settings)
        case = {"profile": profile, "model": model, "budget": budget, "first": first}
        if first["exit_code"] == 0:
            case["warm"] = run_case(folder, "warm", [*settings, "--resume"])
            session = Session.open(folder / "session")
            edited = session.select(None)
            report = json.loads(edited.video.with_name("edit_report.json").read_text())
            plan = json.loads(edited.video.with_name("edit_plan.json").read_text())
            case.update({"edit": report, "validation": json.loads(edited.video.with_name("validation.json").read_text()),
                         "version_reused": len(session.version_dirs()) == 1,
                         "labeled": match_cuts(plan["removed"], expected) if expected is not None else None})
            if args.clip:
                for source in ("original", "edited"):
                    case[f"clip_{source}"] = run_case(
                        folder, f"clip-{source}",
                        ["--clip-source", source, "--resume", "--clips", "1",
                         "--render-dir", str(folder / f"clips-{source}")], mode="off",
                    )
        success &= all(result["exit_code"] == 0 for result in case.values()
                       if isinstance(result, dict) and "exit_code" in result)
        measurements["cases"].append(case)
        atomic_json(root / "benchmark.json", measurements)
    print(root / "benchmark.json")
    return 0 if success else 1


if __name__ == "__main__":
    raise SystemExit(main())
