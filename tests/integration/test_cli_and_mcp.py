"""Integration tests for symlease CLI and 6-tool Stdio JSON-RPC 2.0 MCP server."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from symlease.cli import main as cli_main
from symlease.mcp_server import MCP_TOOLS, call_tool, handle_jsonrpc


def test_cli_signatures_acquire_verify_and_doctor(tmp_path: Path, capsys: Any) -> None:
    assert cli_main(["doctor", "--json"]) == 0
    doc = json.loads(capsys.readouterr().out)
    assert doc["ok"] is True
    assert doc["parity_ok"] is True

    f_before = tmp_path / "before.py"
    f_after = tmp_path / "after.py"
    f_before.write_text("def f(x: int) -> int:\n    return x\n", encoding="utf-8")
    f_after.write_text("def f(x: int) -> int:\n    return x * 1\n", encoding="utf-8")
    db = tmp_path / "ledger.sqlite"

    assert cli_main(["signatures", str(f_before), "--module-name", "m", "--json"]) == 0
    sig_out = json.loads(capsys.readouterr().out)
    assert sig_out["count"] == 1

    assert (
        cli_main(["acquire", "--db", str(db), "--agent", "a1", "--write-body-symbols", "m:f", "--json"])
        == 0
    )
    _ = json.loads(capsys.readouterr().out)

    assert (
        cli_main(
            [
                "verify-edit",
                "--db",
                str(db),
                "--agent",
                "a1",
                "--before",
                str(f_before),
                "--after",
                str(f_after),
                "--module-name",
                "m",
                "--json",
            ]
        )
        == 0
    )
    ver_out = json.loads(capsys.readouterr().out)
    assert ver_out["valid"] is True


def test_mcp_jsonrpc_and_all_six_tools(tmp_path: Path) -> None:
    assert len(MCP_TOOLS) == 6
    init_resp = handle_jsonrpc({"jsonrpc": "2.0", "id": 1, "method": "initialize"})
    assert init_resp["result"]["serverInfo"]["name"] == "symlease-mcp"

    list_resp = handle_jsonrpc({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
    assert {t["name"] for t in list_resp["result"]["tools"]} == {t["name"] for t in MCP_TOOLS}

    db = str(tmp_path / "mcp.sqlite")
    acq = call_tool("symlease_acquire", {"db_path": db, "agent_id": "ag1", "write_body_symbols": ["m:g"]})
    assert acq["granted"] is True
    cyc = call_tool("symlease_detect_cycles", {"edges": [["a", "b", "s1"], ["b", "a", "s2"]]})
    assert cyc["has_cycle"] is True
    assert call_tool("symlease_lineage", {})["provenance"]["symlease"]["name"] == "symlease"
    assert call_tool("symlease_doctor", {})["parity_ok"] is True
