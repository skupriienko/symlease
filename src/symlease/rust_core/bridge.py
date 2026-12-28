"""Subprocess JSON-over-stdio bridge to symlease-worker with 1:1 Python fallback."""

from __future__ import annotations

import json
import subprocess  # nosec B404
from collections.abc import Sequence
from typing import Any

from .fallback import detect_rw_cycles_py, fnv1a_hex_py
from .worker import find_worker_binary


def call_worker(payload: dict[str, Any], *, timeout: float = 5.0) -> dict[str, Any] | None:
    """Send a single JSON-over-stdio request to symlease-worker with shell=False."""
    binary = find_worker_binary()
    if binary is None:
        return None
    try:
        proc = subprocess.run(  # nosec B603
            [str(binary)],
            input=json.dumps(payload, separators=(",", ":")) + "\n",
            text=True,
            encoding="utf-8",
            capture_output=True,
            timeout=timeout,
            shell=False,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if proc.returncode != 0:
        return None
    lines = proc.stdout.strip().splitlines()
    if not lines:
        return None
    try:
        parsed = json.loads(lines[0])
    except json.JSONDecodeError:
        return None
    if not isinstance(parsed, dict) or not parsed.get("ok"):
        return None
    return parsed


def worker_ping() -> dict[str, Any] | None:
    """Ping the Pure Safe Rust worker if compiled."""
    return call_worker({"op": "ping"})


def hash_sig_fnv1a(text: str, *, use_rust: bool = True) -> str:
    """Compute FNV-1a 64-bit signature hash via Rust worker or Python fallback."""
    if use_rust:
        res = call_worker({"op": "hash_sig", "text": text})
        if res is not None and isinstance(res.get("fnv1a"), str):
            return str(res["fnv1a"])
    return fnv1a_hex_py(text)


def detect_rw_cycles(
    edges: Sequence[tuple[str, str]],
    *,
    use_rust: bool = True,
) -> tuple[list[list[str]], str]:
    """Detect Cahill rw-antidependency cycles via Rust worker or Python fallback."""
    if use_rust:
        res = call_worker({"op": "detect_rw_cycles", "edges": [[a, b] for a, b in edges]})
        if res is not None and isinstance(res.get("cycles"), list):
            cycles = [[str(node) for node in cyc] for cyc in res["cycles"]]
            return cycles, "rust"
    return detect_rw_cycles_py(edges), "python"
