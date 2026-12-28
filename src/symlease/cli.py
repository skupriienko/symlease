"""Zero-dependency CLI entrypoint for symlease."""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from . import PROTOCOL_PROVENANCE, __version__
from .ledger import SymLeaseLedger
from .rust_core import detect_rw_cycles, detect_rw_cycles_py, find_worker_binary, worker_ping
from .signatures import classify_source_delta, extract_symbol_signatures


def build_parser() -> argparse.ArgumentParser:
    """Build top-level CLI parser for symlease."""
    parser = argparse.ArgumentParser(
        prog="symlease",
        description="AST symbol signature lease coordinator with Cahill SSI cycle detection.",
    )
    parser.add_argument("--version", action="version", version=f"symlease {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    p_sig = sub.add_parser("signatures", help="Extract canonical AST symbol signature hashes.")
    p_sig.add_argument("path")
    p_sig.add_argument("--module-name", default="module")
    p_sig.add_argument("--language", default="python", choices=["python", "rust"])
    p_sig.add_argument("--json", action="store_true")

    p_del = sub.add_parser("delta", help="Classify body-only vs signature AST edits.")
    p_del.add_argument("before")
    p_del.add_argument("after")
    p_del.add_argument("--module-name", default="module")
    p_del.add_argument("--language", default="python", choices=["python", "rust"])
    p_del.add_argument("--json", action="store_true")

    p_acq = sub.add_parser("acquire", help="Acquire AST symbol leases in SQLite-WAL ledger.")
    p_acq.add_argument("--db", required=True)
    p_acq.add_argument("--agent", required=True)
    p_acq.add_argument("--read-symbols", default="")
    p_acq.add_argument("--write-body-symbols", default="")
    p_acq.add_argument("--write-sig-symbols", default="")
    p_acq.add_argument("--allow-deferred-ssi", action="store_true")
    p_acq.add_argument("--json", action="store_true")

    p_ver = sub.add_parser("verify-edit", help="Verify concrete file edit against held leases.")
    p_ver.add_argument("--db", required=True)
    p_ver.add_argument("--agent", required=True)
    p_ver.add_argument("--before", required=True)
    p_ver.add_argument("--after", required=True)
    p_ver.add_argument("--module-name", default="module")
    p_ver.add_argument("--language", default="python", choices=["python", "rust"])
    p_ver.add_argument("--json", action="store_true")

    p_cyc = sub.add_parser("cycles", help="Inspect Cahill SSI rw-antidependency cycles.")
    p_cyc.add_argument("--db", required=True)
    p_cyc.add_argument("--json", action="store_true")

    p_rel = sub.add_parser("release", help="Release all symbol leases for an agent.")
    p_rel.add_argument("--db", required=True)
    p_rel.add_argument("--agent", required=True)
    p_rel.add_argument("--json", action="store_true")

    p_st = sub.add_parser("status", help="Show active leases and rw-antidependency edges.")
    p_st.add_argument("--db", required=True)
    p_st.add_argument("--json", action="store_true")

    p_doc = sub.add_parser("doctor", help="Check Python runtime, Pure Safe Rust worker, and parity.")
    p_doc.add_argument("--json", action="store_true")
    return parser


def _emit(payload: dict[str, Any], *, as_json: bool) -> None:
    if as_json:
        print(json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=True))
    else:
        print(payload.get("directive_frame") or json.dumps(payload, sort_keys=True, ensure_ascii=True))


def main(argv: Sequence[str] | None = None) -> int:
    """Execute symlease CLI subcommand."""
    args = build_parser().parse_args(list(argv) if argv is not None else None)
    as_json = bool(getattr(args, "json", False))

    if args.command == "signatures":
        syms = extract_symbol_signatures(
            Path(args.path).read_text(encoding="utf-8"),
            module_name=args.module_name,
            language=args.language,
        )
        _emit(
            {"ok": True, "count": len(syms), "symbols": {k: v.to_dict() for k, v in syms.items()}},
            as_json=as_json,
        )
        return 0

    if args.command == "delta":
        res = classify_source_delta(
            Path(args.before).read_text(encoding="utf-8"),
            Path(args.after).read_text(encoding="utf-8"),
            module_name=args.module_name,
            language=args.language,
        )
        _emit(res, as_json=as_json)
        return 0

    if args.command == "acquire":
        ledger = SymLeaseLedger(args.db)
        reads = [s.strip() for s in args.read_symbols.split(",") if s.strip()]
        w_body = [s.strip() for s in args.write_body_symbols.split(",") if s.strip()]
        w_sig = [s.strip() for s in args.write_sig_symbols.split(",") if s.strip()]
        res = ledger.acquire(
            args.agent,
            read_symbols=reads,
            write_body_symbols=w_body,
            write_sig_symbols=w_sig,
            allow_deferred_ssi=bool(args.allow_deferred_ssi),
        )
        _emit(res, as_json=as_json)
        return 0 if res["granted"] else 1

    if args.command == "verify-edit":
        ledger = SymLeaseLedger(args.db)
        res = ledger.verify_edit(
            args.agent,
            Path(args.before).read_text(encoding="utf-8"),
            Path(args.after).read_text(encoding="utf-8"),
            module_name=args.module_name,
            language=args.language,
        )
        _emit(res, as_json=as_json)
        return 0 if res["valid"] else 1

    if args.command == "cycles":
        res = SymLeaseLedger(args.db).detect_cycles()
        _emit(res, as_json=as_json)
        return 0 if not res["has_cycle"] else 1

    if args.command == "release":
        res = SymLeaseLedger(args.db).release(args.agent)
        _emit(res, as_json=as_json)
        return 0

    if args.command == "status":
        res = SymLeaseLedger(args.db).status()
        _emit(res, as_json=as_json)
        return 0

    # doctor
    worker_path = find_worker_binary()
    pong = worker_ping()
    sample_edges = [("t1", "t2"), ("t2", "t3"), ("t3", "t1")]
    py_cyc = detect_rw_cycles_py(sample_edges)
    rs_cyc, backend = detect_rw_cycles(sample_edges, use_rust=True)
    parity_ok = py_cyc == rs_cyc and len(rs_cyc) == 1
    report: dict[str, Any] = {
        "ok": parity_ok,
        "version": __version__,
        "python": sys.version.split()[0],
        "rust_worker_available": pong is not None,
        "rust_worker_path": str(worker_path) if worker_path else None,
        "cycle_backend": backend,
        "parity_ok": parity_ok,
        "provenance": PROTOCOL_PROVENANCE,
    }
    _emit(report, as_json=as_json)
    return 0 if parity_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
