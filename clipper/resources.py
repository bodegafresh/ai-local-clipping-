from __future__ import annotations

import os
from pathlib import Path
from time import perf_counter
from typing import TYPE_CHECKING

from .inference import InferenceError
from .telemetry import model_label

if TYPE_CHECKING:
    from .ollama import OllamaClient


def _counter(path: Path) -> int | None:
    try:
        value = int(path.read_text().strip(), 10)
        return value if value >= 0 else None
    except (OSError, ValueError):
        return None


def snapshot_resources(client: OllamaClient, phase: str) -> dict:
    """A bounded point-in-time sample. Keep raw server data and host paths out."""
    started = perf_counter()
    models = None
    status = "ok"
    try:
        rows = client.runtime_snapshot("/api/ps", timeout=2).get("models")
        if isinstance(rows, list):
            models = []
            for row in rows:
                if not isinstance(row, dict):
                    continue
                name = row.get("name") or row.get("model")
                size = row.get("size")
                vram = row.get("size_vram")
                context = row.get("context_length")
                models.append({
                    "model": model_label(name) if isinstance(name, str) else None,
                    "size_bytes": size if type(size) is int and size >= 0 else None,
                    "size_vram_bytes": vram if type(vram) is int and vram >= 0 else None,
                    "context_length": context if type(context) is int and context > 0 else None,
                })
        else:
            status = "invalid_schema"
    except InferenceError as exc:
        status = exc.kind.value

    cards = []
    for device in sorted(Path("/sys/class/drm").glob("card[0-9]*/device")):
        total = _counter(device / "mem_info_vram_total")
        if total is not None:
            cards.append({"card": device.parent.name, "vram_total_bytes": total,
                          "vram_used_bytes": _counter(device / "mem_info_vram_used"),
                          "gpu_busy_percent": _counter(device / "gpu_busy_percent")})
    memory = {}
    try:
        for line in Path("/proc/meminfo").read_text().splitlines():
            name, _, value = line.partition(":")
            if name in ("MemTotal", "MemAvailable"):
                memory[name] = int(value.split()[0]) * 1024
    except (OSError, ValueError, IndexError):
        pass
    try:
        load = os.getloadavg()[0]
    except (OSError, AttributeError):
        load = None
    return {"phase": phase, "probe_seconds": round(perf_counter() - started, 6),
            "ollama_status": status, "ollama_models": models, "local_gpu": cards,
            "local_ram_total_bytes": memory.get("MemTotal"), "local_ram_available_bytes": memory.get("MemAvailable"),
            "local_load_average_1m": load}
