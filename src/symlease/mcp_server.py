"""6-tool zero-dependency Stdio JSON-RPC 2.0 MCP server for symlease."""

from __future__ import annotations

import json
import sys
from collections.abc import Sequence
from typing import Any

from . import PROTOCOL_PROVENANCE, __version__
from .ledger import SymLeaseLedger
from .rust_core import detect_rw_cycles, detect_rw_cycles_py, find_worker_binary, worker_ping
from .signatures import classify_source_delta, extract_symbol_signatures
from .ssi import analyze_rw_antidependency_graph

MAX_MCP_CHARS = 8000
_SHARED_LEDGER = SymLeaseLedger(":memory:")

MCP_TOOLS: tuple[dict[str, Any], ...] = (
    {
        "name": "symlease_signatures",
        "description": "Extract canonical AST symbol signature and body hashes for Python or Rust source.",
    },
    {
        "name": "symlease_acquire",
        "description": (
            "Acquire AST symbol leases (read, write_body, write_sig) enforcing "
            "WAW exclusion and Cahill SSI."
        ),
    },
    {
        "name": "symlease_verify_edit",
        "description": "Verify that a concrete before/after source edit stayed within held symbol leases.",
    },
    {
        "name": "symlease_detect_cycles",
        "description": "Detect Cahill SSI rw-antidependency cycles over active ledger or explicit edge list.",
    },
    {
        "name": "symlease_lineage",
        "description": (
            "Return protocol provenance, Cahill SSI heritage, and subsystem "
            "architecture metadata."
        ),
    },
    {
        "name": "symlease_doctor",
        "description": "Report Python runtime, Pure Safe Rust worker availability, and parity status.",
    },
)


def _bound_output(payload: Any) -> str:
    text = json.dumps(payload, indent=2, ensure_ascii=True)
    if len(text) <= MAX_MCP_CHARS:
        return text
    return text[: MAX_MCP_CHARS - 20] + "\n... [TRUNCATED]"


def _resolve_ledger(db_path: Any) -> SymLeaseLedger:
    if isinstance(db_path, str) and db_path.strip():
        return SymLeaseLedger(db_path.strip())
    return _SHARED_LEDGER


def call_tool(name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    """Dispatch one symlease MCP tool call deterministically."""
    if name == "symlease_signatures":
        mod = str(arguments.get("module_name") or "module")
        lang = str(arguments.get("language") or "python")
        if arguments.get("before_source") is not None and arguments.get("after_source") is not None:
            return classify_source_delta(
                str(arguments["before_source"]),
                str(arguments["after_source"]),
                module_name=mod,
                language=lang,
            )
        syms = extract_symbol_signatures(str(arguments.get("source") or ""), module_name=mod, language=lang)
        return {"ok": True, "count": len(syms), "symbols": {k: v.to_dict() for k, v in syms.items()}}

    if name == "symlease_acquire":
        ledger = _resolve_ledger(arguments.get("db_path"))
        if str(arguments.get("action") or "acquire").lower() == "release":
            return ledger.release(str(arguments.get("agent_id") or ""))
        return ledger.acquire(
            str(arguments.get("agent_id") or ""),
            read_symbols=[str(s) for s in (arguments.get("read_symbols") or [])],
            write_body_symbols=[str(s) for s in (arguments.get("write_body_symbols") or [])],
            write_sig_symbols=[str(s) for s in (arguments.get("write_sig_symbols") or [])],
            ttl_sec=int(arguments.get("ttl_sec", 300)),
            allow_deferred_ssi=bool(arguments.get("allow_deferred_ssi", False)),
        )

    if name == "symlease_verify_edit":
        ledger = _resolve_ledger(arguments.get("db_path"))
        return ledger.verify_edit(
            str(arguments.get("agent_id") or ""),
            str(arguments.get("before_source") or ""),
            str(arguments.get("after_source") or ""),
            module_name=str(arguments.get("module_name") or "module"),
            language=str(arguments.get("language") or "python"),
        )

    if name == "symlease_detect_cycles":
        raw_edges = arguments.get("edges")
        if isinstance(raw_edges, list):
            triples = [
                (str(item[0]), str(item[1]), str(item[2]) if len(item) > 2 else "sym")
                for item in raw_edges
                if isinstance(item, (list, tuple)) and len(item) >= 2
            ]
            return analyze_rw_antidependency_graph(triples)
        return _resolve_ledger(arguments.get("db_path")).detect_cycles()

    if name == "symlease_lineage":
        return {"version": __version__, "provenance": PROTOCOL_PROVENANCE}

    if name == "symlease_doctor":
        pong = worker_ping()
        sample = [("t1", "t2"), ("t2", "t1")]
        py_c = detect_rw_cycles_py(sample)
        rs_c, backend = detect_rw_cycles(sample, use_rust=True)
        parity = py_c == rs_c and len(rs_c) == 1
        return {
            "ok": parity,
            "version": __version__,
            "rust_worker_available": pong is not None,
            "rust_worker_path": str(find_worker_binary()) if find_worker_binary() else None,
            "cycle_backend": backend,
            "parity_ok": parity,
        }

    raise ValueError(f"Unknown MCP tool: {name!r}")


def handle_jsonrpc(req: dict[str, Any]) -> dict[str, Any]:
    """Handle one JSON-RPC 2.0 MCP message."""
    req_id = req.get("id")
    method = str(req.get("method") or "")
    params = req.get("params") or {}
    if method == "initialize":
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "protocolVersion": "2024-11-05",
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "symlease-mcp", "version": __version__},
            },
        }
    if method == "tools/list":
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "tools": [
                    {
                        "name": t["name"],
                        "description": t["description"],
                        "inputSchema": {"type": "object", "additionalProperties": True},
                    }
                    for t in MCP_TOOLS
                ]
            },
        }
    if method == "tools/call":
        try:
            out = call_tool(str(params.get("name") or ""), dict(params.get("arguments") or {}))
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "isError": False,
                    "structuredContent": out,
                    "content": [{"type": "text", "text": _bound_output(out)}],
                },
            }
        except Exception as exc:  # noqa: BLE001
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "isError": True,
                    "content": [{"type": "text", "text": f"Error: {exc}"}],
                },
            }
    return {
        "jsonrpc": "2.0",
        "id": req_id,
        "error": {"code": -32601, "message": f"Method not found: {method}"},
    }


def main(argv: Sequence[str] | None = None) -> int:
    """Run Stdio JSON-RPC 2.0 MCP server loop."""
    _ = argv
    for line in sys.stdin:
        raw = line.strip()
        if not raw:
            continue
        try:
            req = json.loads(raw)
        except json.JSONDecodeError:
            continue
        if isinstance(req, dict):
            resp = handle_jsonrpc(req)
            sys.stdout.write(json.dumps(resp, ensure_ascii=True) + "\n")
            sys.stdout.flush()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
