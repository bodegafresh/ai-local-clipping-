"""Measure a fresh compose and a resumed compose with the same manifest."""

from __future__ import annotations

import argparse
from pathlib import Path
from time import monotonic

from clipper.checkpoints import atomic_json
from clipper.cli import main
from clipper.compose.workflow import compare
from clipper.schema import ClipError
from clipper.source_edit.diagnostics import environment
from clipper.source_edit.session import read_json


def benchmark(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--project", type=Path, required=True, help="Directorio nuevo para el benchmark")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--budget", type=float, default=0)
    parser.add_argument("--whisper-model")
    args = parser.parse_args(argv)
    if args.project.exists() or args.output.exists():
        parser.error("Usa rutas nuevas para el proyecto y el informe.")
    command = ["compose", "build", "--project", str(args.project), "--manifest", str(args.manifest),
               "--offline", "--budget", str(args.budget), "--resume"]
    if args.whisper_model:
        command += ["--whisper-model", args.whisper_model]
    cases = []
    for name in ("fresh", "resumed"):
        started = monotonic()
        status = main(command)
        if status:
            raise ClipError(f"El benchmark falló durante {name} con código {status}.")
        result = compare(args.project)[-1]
        folder = args.project / "versions" / result["version"]
        validation = read_json(folder / "validation.json")
        record = read_json(folder / "version.json")
        cases.append({"phase": name, "wall_seconds": monotonic()-started, **result,
                      "reused_version": validation.get("reused_version"), "reused_spans": validation.get("reused_spans"),
                      "master_sha256": record["hashes"]["master.mp4"]})
    atomic_json(args.output, {"environment": environment(), "source_editor_budget_seconds": args.budget,
                             "same_master": cases[0]["master_sha256"] == cases[1]["master_sha256"], "cases": cases})
    return 0


if __name__ == "__main__":
    raise SystemExit(benchmark())
