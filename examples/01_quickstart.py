#!/usr/bin/env python3
"""Quickstart example for symlease."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT_SRC = Path(__file__).resolve().parents[1] / "src"
if str(ROOT_SRC) not in sys.path:
    sys.path.insert(0, str(ROOT_SRC))

from symlease import SymLeaseLedger, classify_source_delta  # noqa: E402


def main() -> int:
    before = "def price(qty: int, unit: int) -> int:\n    return qty * unit\n"
    after = "def price(qty: int, unit: int) -> int:\n    total = qty * unit\n    return max(0, total)\n"
    ledger = SymLeaseLedger(":memory:")
    a = ledger.acquire("agent-a", write_body_symbols=["billing:price"])
    b = ledger.acquire("agent-b", read_symbols=["billing:price"])
    v = ledger.verify_edit("agent-a", before, after, module_name="billing")
    print(
        json.dumps(
            {
                "agent_a": a["status"],
                "agent_b_mode": b["concurrency_mode"],
                "verify_valid": v["valid"],
                "delta": classify_source_delta(before, after, module_name="billing"),
            },
            indent=2,
            sort_keys=True,
        )
    )
    return 0 if a["granted"] and b["granted"] and v["valid"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
