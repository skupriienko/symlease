#!/usr/bin/env python3
"""Edge cases & Rust-vs-Python parity benchmark for symlease."""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

ROOT_SRC = Path(__file__).resolve().parents[1] / "src"
if str(ROOT_SRC) not in sys.path:
    sys.path.insert(0, str(ROOT_SRC))

from symlease.rust_core import detect_rw_cycles, detect_rw_cycles_py, worker_ping  # noqa: E402


def main() -> int:
    edges = [(f"agent_{i}", f"agent_{i + 1}") for i in range(40)] + [("agent_40", "agent_0")]
    t0 = time.perf_counter()
    py_c = detect_rw_cycles_py(edges)
    t1 = time.perf_counter()
    rs_c, backend = detect_rw_cycles(edges, use_rust=True)
    t2 = time.perf_counter()
    parity = py_c == rs_c and len(rs_c) == 1
    print(
        json.dumps(
            {
                "rust_available": worker_ping() is not None,
                "backend": backend,
                "cycle_len": len(rs_c[0]) if rs_c else 0,
                "parity_ok": parity,
                "py_ms": round((t1 - t0) * 1000, 3),
                "rs_ms": round((t2 - t1) * 1000, 3),
            },
            indent=2,
            sort_keys=True,
        )
    )
    return 0 if parity else 1


if __name__ == "__main__":
    raise SystemExit(main())
