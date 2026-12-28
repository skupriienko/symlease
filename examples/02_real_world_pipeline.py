#!/usr/bin/env python3
"""Real-world multi-agent Cahill SSI cycle prevention example."""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

ROOT_SRC = Path(__file__).resolve().parents[1] / "src"
if str(ROOT_SRC) not in sys.path:
    sys.path.insert(0, str(ROOT_SRC))

from symlease import SymLeaseLedger  # noqa: E402


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="sl-ex-") as td:
        ledger = SymLeaseLedger(Path(td) / "leases.sqlite")
        ledger.acquire("t1", read_symbols=["core:alpha"])
        ledger.acquire("t2", read_symbols=["core:beta"])
        step1 = ledger.acquire("t2", write_sig_symbols=["core:alpha"], allow_deferred_ssi=True)
        step2 = ledger.acquire("t1", write_sig_symbols=["core:beta"], allow_deferred_ssi=True)
        print(json.dumps({"step1": step1, "step2": step2}, indent=2, sort_keys=True))
        ok = (
            step1["granted"]
            and not step2["granted"]
            and step2["conflict_kind"] == "SSI_DANGEROUS_CYCLE"
        )
        return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
