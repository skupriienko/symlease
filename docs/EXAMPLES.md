# SymLease Examples Cookbook

Practical Python, CLI, and Stdio MCP recipes demonstrating every feature of `symlease`.

Runnable scripts referenced below live in [`examples/`](../examples/):
- [`examples/01_quickstart.py`](../examples/01_quickstart.py)
- [`examples/02_real_world_pipeline.py`](../examples/02_real_world_pipeline.py)
- [`examples/03_edge_cases_and_benchmark.py`](../examples/03_edge_cases_and_benchmark.py)

---

## 1. Concurrent Body-Only Refactor + Active Reader

```python
from symlease import SymLeaseLedger

before = "def price(qty: int, unit: int) -> int:\n    return qty * unit\n"
after = "def price(qty: int, unit: int) -> int:\n    return max(0, qty * unit)\n"

with SymLeaseLedger("/tmp/symlease.sqlite") as ledger:
    assert ledger.acquire("agent-a", write_body_symbols=["billing:price"])["granted"] is True
    b = ledger.acquire("agent-b", read_symbols=["billing:price"])
    assert b["concurrency_mode"] == "BODY_ONLY_PARALLEL"
    assert ledger.verify_edit("agent-a", before, after, module_name="billing")["valid"] is True
    ledger.release("agent-a")
    ledger.release("agent-b")
```

## 2. Catching Silent Lease Escalation Before Disk Write

```python
from symlease import SymLeaseLedger

before = "def run(n: int) -> int:\n    return n\n"
broken = "def run(n: int, flag: bool) -> int:\n    return n\n"

with SymLeaseLedger(":memory:") as ledger:
    ledger.acquire("agent-a", write_body_symbols=["app:run"])
    report = ledger.verify_edit("agent-a", before, broken, module_name="app")
    assert report["valid"] is False
    assert report["directive_frame"] == "@@CONFLICT path=app:run reason=LEASE_ESCALATION_REQUIRED"
```

## 3. Blocking a 2-Agent Cahill SSI Write-Skew Cycle

```python
from symlease import SymLeaseLedger

with SymLeaseLedger(":memory:") as ledger:
    ledger.acquire("t1", read_symbols=["core:alpha"])
    ledger.acquire("t2", read_symbols=["core:beta"])
    assert ledger.acquire("t2", write_sig_symbols=["core:alpha"], allow_deferred_ssi=True)["granted"] is True
    blocked = ledger.acquire("t1", write_sig_symbols=["core:beta"], allow_deferred_ssi=True)
    assert blocked["granted"] is False
    assert blocked["conflict_kind"] == "SSI_DANGEROUS_CYCLE"
```

## 4. Hashing Rust Item Signatures (`language="rust"`)

```python
from symlease import classify_source_delta

rs_v1 = "pub fn add(a: i32, b: i32) -> i32 { a + b }"
rs_v2 = "pub fn add(a: i32, b: i32) -> i32 { let total = a + b; total }"
delta = classify_source_delta(rs_v1, rs_v2, module_name="math", language="rust")
assert delta["signature_safe"] is True
assert delta["body_only_modified"] == ["math:add"]
```

## 5. CLI Coordination Workflow

```bash
symlease doctor --json
symlease signatures src/symlease/ssi.py --module-name ssi --json
symlease acquire --db /tmp/sl.sqlite --agent worker-1 --write-body-symbols ssi:analyze_rw_antidependency_graph --json
symlease status --db /tmp/sl.sqlite --json
symlease release --db /tmp/sl.sqlite --agent worker-1 --json
```

## 6. Stdio MCP JSON-RPC 2.0 Call

```python
from symlease.mcp_server import handle_jsonrpc

resp = handle_jsonrpc(
    {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "tools/call",
        "params": {
            "name": "symlease_detect_cycles",
            "arguments": {"edges": [["t1", "t2", "core:a"], ["t2", "t1", "core:b"]]},
        },
    }
)
assert resp["result"]["isError"] is False
assert resp["result"]["structuredContent"]["has_cycle"] is True
```
