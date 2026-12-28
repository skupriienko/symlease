"""Unit tests for symlease AST signatures, Cahill SSI cycles, and SQLite-WAL ledger."""

from __future__ import annotations

from pathlib import Path

from symlease import SymLeaseLedger, classify_source_delta, extract_symbol_signatures


def test_python_and_rust_signature_separation() -> None:
    py_a = "def calc(x: int) -> int:\n    return x + 1\n"
    py_b = "def calc(x: int) -> int:\n    y = x + 2\n    return y - 1\n"
    py_c = "def calc(x: int, z: int = 0) -> int:\n    return x + z\n"

    s_a = extract_symbol_signatures(py_a, module_name="m")
    s_b = extract_symbol_signatures(py_b, module_name="m")
    s_c = extract_symbol_signatures(py_c, module_name="m")
    assert s_a["m:calc"].sig_sha256 == s_b["m:calc"].sig_sha256
    assert s_a["m:calc"].body_sha256 != s_b["m:calc"].body_sha256
    assert s_a["m:calc"].sig_sha256 != s_c["m:calc"].sig_sha256

    rs_before = "pub fn add(a: i32, b: i32) -> i32 { a + b }"
    rs_after = "pub fn add(a: i32, b: i32) -> i32 { let s = a + b; s }"
    rs_delta = classify_source_delta(rs_before, rs_after, module_name="lib", language="rust")
    assert rs_delta["signature_safe"] is True
    assert rs_delta["body_only_modified"] == ["lib:add"]


def test_sqlite_wal_body_parallel_waw_and_cahill_ssi(tmp_path: Path) -> None:
    ledger = SymLeaseLedger(tmp_path / "symlease.sqlite")
    assert ledger.acquire("a1", write_body_symbols=["app:run"])["granted"] is True
    r2 = ledger.acquire("a2", read_symbols=["app:run"])
    assert r2["granted"] is True
    assert r2["concurrency_mode"] == "BODY_ONLY_PARALLEL"

    waw = ledger.acquire("a3", write_body_symbols=["app:run"])
    assert waw["granted"] is False
    assert waw["conflict_kind"] == "WAW_SYMBOL_COLLISION"

    before = "def run(n: int) -> int:\n    return n\n"
    after_ok = "def run(n: int) -> int:\n    return n + 0\n"
    after_sig = "def run(n: int, flag: bool) -> int:\n    return n\n"
    assert ledger.verify_edit("a1", before, after_ok, module_name="app")["valid"] is True
    bad = ledger.verify_edit("a1", before, after_sig, module_name="app")
    assert bad["valid"] is False
    assert bad["violations"][0]["reason"] == "LEASE_ESCALATION_REQUIRED"

    ledger.release("a1")
    ledger.release("a2")
    assert ledger.acquire("t1", read_symbols=["m:x"])["granted"] is True
    assert ledger.acquire("t2", read_symbols=["m:y"])["granted"] is True
    assert ledger.acquire("t2", write_sig_symbols=["m:x"], allow_deferred_ssi=True)["granted"] is True
    cyc = ledger.acquire("t1", write_sig_symbols=["m:y"], allow_deferred_ssi=True)
    assert cyc["granted"] is False
    assert cyc["conflict_kind"] == "SSI_DANGEROUS_CYCLE"
