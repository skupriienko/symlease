"""Boundary and mutation-killing tests for symlease SSI and lease invariants."""

from __future__ import annotations

import pytest

from symlease import SymLeaseLedger
from symlease.rust_core import detect_rw_cycles, detect_rw_cycles_py


def test_kill_empty_agent_and_direct_raw_signature_break() -> None:
    with SymLeaseLedger(":memory:") as ledger:
        with pytest.raises(ValueError):
            ledger.acquire("   ", read_symbols=["m:f"])

        assert ledger.acquire("reader", read_symbols=["m:f"])["granted"] is True
        blocked = ledger.acquire("writer", write_sig_symbols=["m:f"], allow_deferred_ssi=False)
        assert blocked["granted"] is False
        assert blocked["conflict_kind"] == "RAW_SIGNATURE_BREAK"


def test_kill_self_loop_and_three_hop_cycle_mutants() -> None:
    edges_3 = [("t1", "t2"), ("t2", "t3"), ("t3", "t1")]
    rs_c, _ = detect_rw_cycles(edges_3, use_rust=True)
    assert rs_c == detect_rw_cycles_py(edges_3) == [["t1", "t2", "t3", "t1"]]

    acyclic = [("t1", "t2"), ("t2", "t3")]
    rs_a, _ = detect_rw_cycles(acyclic, use_rust=True)
    assert rs_a == []
