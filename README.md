# symlease

[![Version: 0.1.0](https://img.shields.io/badge/version-0.1.0-blue.svg)](CHANGELOG.md)
[![Python 3.10+](https://img.shields.io/badge/python-3.10+-blue.svg)](https://www.python.org/downloads/)
[![License: Apache-2.0](https://img.shields.io/badge/License-Apache--2.0-blue.svg)](LICENSE)
[![Dependencies: Zero](https://img.shields.io/badge/dependencies-0%20(pure%20stdlib)-10b981.svg)](#installation)
[![Rust: #![forbid(unsafe_code)]](https://img.shields.io/badge/rust-%23!%5Bforbid(unsafe_code)%5D-orange.svg)](#technical-architecture--specialist-reference)
[![Code Style: Ruff](https://img.shields.io/badge/code%20style-ruff-000000.svg)](https://github.com/astral-sh/ruff)
[![Types: Mypy Strict](https://img.shields.io/badge/types-mypy%20strict-blue.svg)](https://mypy-lang.org/)

**`symlease`** coordinates zero-copy concurrent edits across parallel coding agents by separating AST symbol signature hashes (`sig_sha256`) from implementation bodies (`body_sha256`), blocking Cahill Serializable Snapshot Isolation (`rw-antidependency`) cycles in a zero-daemon SQLite-WAL ledger backed by zero Python dependencies and a Pure Safe Rust (`#![forbid(unsafe_code)]`) worker.

---

## The Problem

Parallel coding agents face a binary trap: clone entire repositories into `N` heavy `git worktree` sandboxes, or risk silent write-skew and signature breaks inside a shared working tree.

---

## Quickstart

See [Quick Python API](#quick-python-api) and [CLI Usage](#cli-usage) below, plus [Architecture](docs/ARCHITECTURE.md) and [Competitive Research](docs/COMPETITIVE_RESEARCH.md).

---


## Competitive Comparison Matrix

| Capability | `symlease` | `etcd` (`clientv3/concurrency`) | `Apache ZooKeeper` / Curator | `HashiCorp Consul` Sessions | `Redis` / `Redlock` |
| :--- | :--- | :--- | :--- | :--- | :--- |
| AST signature vs body hash (`sig_sha256` / `body_sha256`) | Built-in (`Python` + `Rust`) | None (opaque KV keys) | None (znodes only) | None (opaque KV keys) | None (opaque keys) |
| Cahill SSI `rw-antidependency` cycle detection | Built-in (`3-color DFS`) | None | None | None | None |
| Zero-daemon local SQLite-WAL persistence | Built-in (`PRAGMA journal_mode=WAL`) | Requires Raft cluster | Requires JVM quorum | Requires Consul server | Requires Redis nodes |
| Post-edit AST contract attestation (`verify_edit`) | Built-in (`LEASE_ESCALATION_REQUIRED`) | None | None | None | None |
| Multi-node Raft / quorum consensus | Single-host only | Native Raft CP | Native Zab CP | Native Raft CP | Best-effort clock-based |
| Built-in monotonic fencing tokens | Logical lease + `rw` edge | Native `CreateRevision` | Ephemeral sequential znode | Session `LockDelay` | None (Kleppmann critique) |
| Runtime dependencies | `0` (pure stdlib) | Go Raft server | JVM + Curator | Go Consul agent | Redis C server + client |
| Built-in Stdio MCP (`2024-11-05`) | 6 tools (`symlease-mcp`) | Separate | Separate | Separate | Separate |

See [Competitive Research](docs/COMPETITIVE_RESEARCH.md) for primary sources, academic papers (Gray & Cheriton 1989, Cahill et al. SIGMOD 2008, CoAgent arXiv:2606.15376), and when to choose consensus clusters instead.

## When NOT to Use

- **Runtime side-effect isolation (ports, databases, external files)**: `symlease` governs static source-code symbol contracts; run containers or isolated test fixtures when concurrent agents mutate shared network ports or OS state.

- **Unstructured prose, Markdown, or binary media**: files without parseable AST declarations lack symbol boundaries; use file-level Bernstein partitioning (`concurrency-gate`) for non-code assets.

- **Single-agent sequential scripts**: a single worker executing linear commits does not face multi-agent read-skew or write-write races.

---

## Purpose, Key Advantages & Target Use Cases

Multi-agent coding swarms face a painful binary trap: either clone entire repositories and gigabytes of build caches into `N` `git worktree` sandboxes, or let agents collide on shared files and untangle broken merges afterward. `symlease` eliminates both failure modes with ten concrete engineering advantages:

1. **Zero-Copy Multi-Agent Parallelism Without `git worktree` Bloat**: Cloning `.venv`, `node_modules`, or Rust `target/` directories across four parallel agents consumes gigabytes of disk I/O and minutes of warm-up latency. `symlease` coordinates agents directly inside one shared working tree at symbol granularity with millisecond SQLite-WAL lease checks.

2. **AST Signature vs Body Separation (`BODY_ONLY_PARALLEL`)**: File-level locks freeze every caller whenever one agent refactors a function's internal logic. `symlease` hashes declaration signatures (`sig_sha256`: name, parameters, defaults, type annotations, returns, decorators, class bases) independently from statement bodies (`body_sha256`), letting Agent A refactor `billing:price` while Agent B reads its contract in parallel.

3. **Authentic Cahill Serializable Snapshot Isolation (`rw-antidependency` Cycle Blocking)**: Simple locks miss multi-agent write-skew where Agent T1 reads `alpha` and changes `beta`'s signature while Agent T2 reads `beta` and changes `alpha`'s signature. `symlease` tracks directed `reader --rw--> writer` edges and blocks closed `T1 --rw--> T2 --rw--> T1` cycles deterministically with `SSI_DANGEROUS_CYCLE`.

4. **Fail-Closed Pre-Write `@@CONFLICT` Directives Eliminating Merge Storms**: Instead of discovering incompatible API edits after ten minutes of parallel generation, `SymLeaseLedger.acquire()` rejects write-write collisions (`WAW_SYMBOL_COLLISION`), signature breaks (`RAW_SIGNATURE_BREAK`), and SSI cycles before a single byte hits disk.

5. **Post-Edit Contract Attestation (`verify_edit` -> `LEASE_ESCALATION_REQUIRED`)**: An agent granted a `write_body` lease might accidentally add a required argument or alter a return type. `verify_edit()` compares concrete before/after AST deltas against held leases and emits `@@CONFLICT reason=LEASE_ESCALATION_REQUIRED` when a body-only lease leaks into a public signature break.

6. **Polyglot Python `ast` + Rust Item Signature Extraction**: `extract_symbol_signatures()` parses Python functions, async functions, classes, methods, and annotated globals via stdlib `ast`, plus Rust `fn`, `struct`, `trait`, and `enum` declarations with zero external parser binaries.

7. **Zero-Daemon SQLite-WAL Persistence with Automatic TTL Recovery**: `SymLeaseLedger` runs directly over SQLite (`PRAGMA journal_mode=WAL`, `busy_timeout=5000`) with zero background broker processes to supervise. Automatic `expires_at` pruning clears stale leases and incident `rw` edges if a worker crashes.

8. **Pure Safe Rust (`#![forbid(unsafe_code)]`) 3-Color DFS Cycle Worker + 1:1 Python Fallback**: The `symlease-worker` crate executes iterative 3-color DFS cycle detection and 64-bit FNV-1a signature hashing with zero crates.io dependencies. If the Rust binary is absent, `symlease.rust_core.fallback` produces identical cycle witnesses automatically.

9. **Zero Third-Party Runtime Dependencies (`dependencies = []`)**: Drop `symlease` into any Python 3.10+ orchestrator, CI job, or local agent swarm without installing Redis, Postgres, or external lock daemons.

10. **Unified Python SDK, CLI, 6-Tool Stdio MCP (`2024-11-05`) & Agent Skill**: Teams integrate symbol leasing immediately through `SymLeaseLedger`, the `symlease` CLI, the `symlease-mcp` JSON-RPC 2.0 server, and the portable `SKILL.md` agent skill.

---

## Concurrency & Isolation Comparison

See [Architecture](docs/ARCHITECTURE.md) and [Competitive Research](docs/COMPETITIVE_RESEARCH.md).

### Zero-Copy Parallelism & Isolation

| Capability | **SymLease** | **Worktrees** | **File Locks** | **Git Merge** | **DB Locks** |
| :--- | :---: | :---: | :---: | :---: | :---: |
| **Zero Disk/Cache Clones** | ✅ `0` clones | ❌ `N` clones | ✅ | ✅ | ✅ |
| **Parallel Body + Caller Read** | ✅ `BODY_ONLY` | ✅ isolated | ❌ blocked | ⚠️ post-hoc | ❌ N/A |
| **Catches Write-Skew Cycles** | ✅ Cahill SSI | ❌ at merge | ⚠️ coarse | ❌ silent | ✅ Postgres |

### Pre-Write Guards & AST Attestation

| Capability | **SymLease** | **Worktrees** | **File Locks** | **Git Merge** | **DB Locks** |
| :--- | :---: | :---: | :---: | :---: | :---: |
| **Pre-Write Conflict Block** | ✅ `@@CONFLICT` | ❌ post-hoc | ✅ | ❌ post-hoc | ✅ |
| **Post-Edit AST Verification** | ✅ `verify_edit` | ❌ | ❌ | ❌ | ❌ |
| **Zero Background Daemon** | ✅ SQLite-WAL | ✅ | ✅ | ✅ | ❌ server |

### Crash Recovery, Rust Parity & MCP

| Capability | **SymLease** | **Worktrees** | **File Locks** | **Git Merge** | **DB Locks** |
| :--- | :---: | :---: | :---: | :---: | :---: |
| **Automatic Crash Lease TTL** | ✅ | ❌ orphans | ❌ manual | ❌ N/A | ✅ |
| **Safe Rust + Stdlib Fallback** | ✅ `0` deps | ⚠️ C git | ⚠️ varies | ⚠️ C git | ❌ C/Rust |
| **Built-In Stdio MCP (`2024-11-05`)** | ✅ 6 tools | ❌ | ⚠️ varies | ❌ | ❌ |

> **Legend:** ✅ Built-in / Native · ⚠️ Partial or external caveat · ❌ Not supported

---

## Technical Architecture & Specialist Reference

See [docs/spec.md](docs/spec.md), [docs/SPECIFICATION.md](docs/SPECIFICATION.md), and [docs/ARCHITECTURE_AND_RATIONALE.md](docs/ARCHITECTURE_AND_RATIONALE.md) for the complete specification and 5-layer rationale.

```text
  Agent A (write_body: billing:price)        Agent B (read: billing:price, write_sig: billing:tax)
                 │                                                    │
                 ▼                                                    ▼
        SymLeaseLedger (Zero-Daemon SQLite-WAL: leases + rw_edges + TTL pruning)
                 │                                                    │
                 ▼                                                    ▼
     signatures.py (Python AST / Rust)                symlease-worker (Pure Safe Rust / 1:1 Python)
     [sig_sha256 vs body_sha256 delta]                [Iterative 3-color DFS Cahill rw-cycle solver]
                 │                                                    │
                 └─────────────────────────┬──────────────────────────┘
                                           ▼
        @@ALLOW target=agent-a  /  @@PASS  OR  @@CONFLICT path=core:beta reason=SSI_DANGEROUS_CYCLE
```

---

## Primitives & Lease Modes Summary (What & Why)

Every primitive maps directly to an enforceable concurrency or contract invariant.

### AST Contract Primitives

| Primitive | Syntax / Field | Purpose |
| :--- | :--- | :--- |
| **Versioned Symbol Ref** | `mod:Sym@sig_sha256` | Identifies a Python or Rust item with its declaration fingerprint. |
| **Signature vs Body Hash** | `sig_sha256` / `body_sha256` | Separates public contracts from bodies for parallel refactors. |
| **Source Delta Classifier** | `classify_source_delta()` | Partitions edits into unchanged, body-only, signature, added, removed. |
| **Post-Edit Attestation** | `verify_edit()` -> `@@CONFLICT` | Verifies concrete file edits stay inside held symbol leases. |

### Lease Modes & Cahill SSI Enforcement

| Primitive | Syntax / Field | Purpose |
| :--- | :--- | :--- |
| **Read Lease** | `mode='read'` | Declares reliance on a symbol's signature; allows concurrent `write_body`. |
| **Body-Write Lease** | `mode='write_body'` | Grants exclusive body edits with zero public signature mutation. |
| **Signature-Write Lease** | `mode='write_sig'` | Grants signature changes, triggering `RAW_SIGNATURE_BREAK` or `rw` tracking. |
| **WAW & Cahill Cycle Guard** | `SSI_DANGEROUS_CYCLE` | Rejects overlapping writes and closed `T1 --rw--> T2 --rw--> T1` cycles. |

### Persistence & Polyglot Execution Primitives

| Primitive | Syntax / Field | Purpose |
| :--- | :--- | :--- |
| **SQLite-WAL Ledger** | `SymLeaseLedger` | Lock-free concurrent reads and atomic writes with zero broker daemon. |
| **TTL Crash Recovery** | `ttl_sec` + `_prune_expired()` | Reclaims expired leases and orphan `rw` edges after worker crashes. |
| **Pure Safe Rust Worker** | `symlease-worker` | Zero-crate `#![forbid(unsafe_code)]` iterative 3-color DFS worker. |
| **1:1 Stdlib Fallback** | `rust_core.fallback` | Pure-Python parity module returning bit-identical cycle witnesses. |

---

## Installation

`symlease` requires **Python 3.10+** and has **zero runtime dependencies**.

```bash
# Install directly from GitHub
pip install "git+https://github.com/skupriienko/symlease.git"

# Or clone, install in editable mode, and optionally compile the Pure Safe Rust worker
git clone https://github.com/skupriienko/symlease.git
cd symlease
pip install -e .
cargo build --release --manifest-path rust/Cargo.toml
```

---

## Quick Python API

```python
from symlease import SymLeaseLedger, classify_source_delta, extract_symbol_signatures

before = "def price(qty: int, unit: int) -> int:\n    return qty * unit\n"
after_body = "def price(qty: int, unit: int) -> int:\n    return max(0, qty * unit)\n"
after_sig = "def price(qty: int, unit: int, tax: float) -> float:\n    return qty * unit * tax\n"

# 1. Inspect AST signature invariance on body-only edits
sigs_a = extract_symbol_signatures(before, module_name="billing")
sigs_b = extract_symbol_signatures(after_body, module_name="billing")
assert sigs_a["billing:price"].sig_sha256 == sigs_b["billing:price"].sig_sha256

# 2. Coordinate parallel body-writer + reader in SQLite-WAL ledger
with SymLeaseLedger(":memory:") as ledger:
    assert ledger.acquire("agent-a", write_body_symbols=["billing:price"])["granted"] is True
    b = ledger.acquire("agent-b", read_symbols=["billing:price"])
    assert b["granted"] is True
    assert b["concurrency_mode"] == "BODY_ONLY_PARALLEL"

    # 3. Verify concrete edits against held leases
    assert ledger.verify_edit("agent-a", before, after_body, module_name="billing")["valid"] is True
    bad = ledger.verify_edit("agent-a", before, after_sig, module_name="billing")
    assert bad["valid"] is False
    assert bad["violations"][0]["reason"] == "LEASE_ESCALATION_REQUIRED"

    # 4. Catch Cahill SSI rw-antidependency cycles (t1 --rw--> t2 --rw--> t1)
    ledger.release("agent-a")
    ledger.release("agent-b")
    ledger.acquire("t1", read_symbols=["core:alpha"])
    ledger.acquire("t2", read_symbols=["core:beta"])
    assert ledger.acquire("t2", write_sig_symbols=["core:alpha"], allow_deferred_ssi=True)["granted"] is True
    cyc = ledger.acquire("t1", write_sig_symbols=["core:beta"], allow_deferred_ssi=True)
    assert cyc["granted"] is False
    assert cyc["conflict_kind"] == "SSI_DANGEROUS_CYCLE"
```

---

## CLI Usage

```bash
# Verify Python runtime, Pure Safe Rust worker, and 1:1 cycle parity
symlease doctor --json

# Extract AST symbol signature and body hashes (Python or Rust)
symlease signatures src/symlease/ssi.py --module-name ssi --json

# Classify a before/after source edit (body-only vs signature-breaking)
symlease delta before.py after.py --module-name billing --json

# Acquire, verify, inspect cycles, and release SQLite-WAL leases
symlease acquire --db /tmp/sl.sqlite --agent agent-a --write-body-symbols billing:price --json
symlease verify-edit --db /tmp/sl.sqlite --agent agent-a --before before.py --after after.py --module-name billing --json
symlease cycles --db /tmp/sl.sqlite --json
symlease status --db /tmp/sl.sqlite --json
symlease release --db /tmp/sl.sqlite --agent agent-a --json

# Start the zero-dependency 6-tool Stdio JSON-RPC 2.0 MCP server
symlease-mcp
```

---

## Visual Concurrency Walkthroughs

See [Architecture](docs/ARCHITECTURE.md) and [Competitive Research](docs/COMPETITIVE_RESEARCH.md).

### Example 1: Zero-Copy `BODY_ONLY_PARALLEL` Refactor + Caller Read

```text
[BEFORE: billing.py]   def price(qty: int, unit: int) -> int: return qty * unit
  sig_sha256:  c4a912...  |  body_sha256: 77e01b...

[AGENT A acquires write_body on billing:price]  --> @@ALLOW target=agent-a (DISJOINT_SERIALIZABLE)
[AGENT B acquires read on billing:price]        --> @@ALLOW target=agent-b (BODY_ONLY_PARALLEL)
[AGENT A edits body only -> verify_edit()]      --> @@PASS target=billing  (signature_safe=true)
[AGENT A tries adding tax arg -> verify_edit()] --> @@CONFLICT path=billing:price reason=LEASE_ESCALATION_REQUIRED
```

### Example 2: Blocking a 2-Agent Cahill SSI Write-Skew Cycle (`symlease-worker` Rust DFS)

```text
[STEP 1] t1 acquires read(core:alpha)   |  t2 acquires read(core:beta)
[STEP 2] t2 acquires write_sig(core:alpha, deferred_ssi=true)
         --> records edge t1 --rw--> t2  (acyclic, serializable)  --> @@ALLOW target=t2

[STEP 3] t1 requests write_sig(core:beta, deferred_ssi=true)
         --> candidate graph: t1 --rw--> t2 --rw--> t1
         --> symlease-worker (Rust 3-color DFS): cycle=["t1", "t2", "t1"]
         --> @@CONFLICT path=core:beta reason=SSI_DANGEROUS_CYCLE  (granted=false)
```

---

## MCP Client Configuration

`symlease` ships a pure-stdlib Stdio JSON-RPC 2.0 MCP server (`symlease-mcp`, protocol `2024-11-05`) exposing 6 tools: `symlease_signatures`, `symlease_acquire`, `symlease_verify_edit`, `symlease_detect_cycles`, `symlease_lineage`, and `symlease_doctor`.

Add the server to Claude Desktop, Cursor, Windsurf, Kilo Code, or Gemini CLI:

```json
{
  "mcpServers": {
    "symlease": {
      "command": "symlease-mcp",
      "args": []
    }
  }
}
```

---

## Using with AI Coding Agents (Agent Skill)

This repository includes an Agent Skills specification-compliant skill at [`skills/symlease/SKILL.md`](skills/symlease/SKILL.md) (mirrored at [`SKILL.md`](SKILL.md)).

```bash
# 1. Install via npx skills CLI
npx skills add skupriienko/symlease

# 2. Or copy directly into your agent skill directory
git clone https://github.com/skupriienko/symlease.git /tmp/symlease-repo
cp -r /tmp/symlease-repo/skills/symlease ~/.agents/skills/symlease
```

---

## Cahill SSI & Bernstein Concurrency Heritage

`symlease` lifts classical parallel-computing and database serializability theory onto AST code contracts.

### Serializability & Concurrency Theory

| Theoretical Foundation | Origin | Engineering Meaning | SymLease API |
| :--- | :--- | :--- | :--- |
| **Bernstein Conditions** | Bernstein (1966) | Race-free execution requires disjoint `W&W`, `R&W`, and `W&R` sets | `WAW_SYMBOL_COLLISION`, `RAW_SIGNATURE_BREAK` |
| **Write-Skew Anomalies** | Berenson et al. (1995) | Mutual cross-reads before concurrent writes break serializability | `rw_edges` (`reader -> sig_writer`) |
| **Serializable Snapshot Isolation** | Cahill et al. (SIGMOD 2008) | Single `rw` edge stays valid; closed `rw` cycles require abort | `detect_rw_cycles()`, `SSI_DANGEROUS_CYCLE` |

### Information Hiding & WAL Storage

| Theoretical Foundation | Origin | Engineering Meaning | SymLease API |
| :--- | :--- | :--- | :--- |
| **Information Hiding** | Parnas (1972) | Callers depend on public declaration signatures, not private bodies | `sig_sha256` vs `body_sha256` |
| **Write-Ahead Logging** | SQLite WAL | Lock-free concurrent readers and atomic writes without a daemon | `PRAGMA journal_mode=WAL` + TTL |

---

## Conformance Profiles & Interoperability Vectors

`symlease` defines four incremental conformance profiles in [docs/SPECIFICATION.md](docs/SPECIFICATION.md):

- **Profile A (AST Signature & Delta Engine)**: Python `ast` and Rust item signature vs body hash extraction and `classify_source_delta()`.

- **Profile B (Cahill SSI Cycle Solver)**: Profile A plus iterative 3-color DFS over directed `rw-antidependency` edges (`analyze_rw_antidependency_graph()`).

- **Profile C (SQLite-WAL Lease Coordinator)**: Profile B plus `SymLeaseLedger` (`acquire`, `verify_edit`, `detect_cycles`, `release`, `status`), TTL pruning, and deterministic `@@ALLOW`/`@@PASS`/`@@CONFLICT` directives.

- **Profile D (Polyglot Worker & Tooling)**: Profile C plus `#![forbid(unsafe_code)]` Rust worker parity (`symlease-worker`), all 8 CLI commands, and the 6-tool Stdio JSON-RPC 2.0 MCP server (`2024-11-05`).

The test suite continuously verifies all four profiles across a 5-tier pyramid (`unit`, `integration`, `property` via Hypothesis, 300-seed `fuzz`, `mutation` killers) plus `tests/test_zero_leakage_and_examples.py`.

---

## Documentation & Examples

- **Formal Specification**: [docs/spec.md](docs/spec.md) (concise) and [docs/SPECIFICATION.md](docs/SPECIFICATION.md) (BCP 14 / RFC 2119 specification covering Conformance Profiles A-D, AST canonicalization, lease matrix, SQLite-WAL schema, CLI & MCP schemas, and normative vectors).

- **Architecture & 5-Layer Rationale**: [docs/ARCHITECTURE_AND_RATIONALE.md](docs/ARCHITECTURE_AND_RATIONALE.md).

- **Cookbook & Recipes**: [docs/EXAMPLES.md](docs/EXAMPLES.md) and [examples/README.md](examples/README.md).

- **Runnable Scripts**: [examples/01_quickstart.py](examples/01_quickstart.py), [examples/02_real_world_pipeline.py](examples/02_real_world_pipeline.py), [examples/03_edge_cases_and_benchmark.py](examples/03_edge_cases_and_benchmark.py).

---

## Maintainer

Serhii Kupriienko (@skupriienko) | https://github.com/skupriienko | https://skupriienko.github.io/

## License

Licensed under the Apache License, Version 2.0 ([LICENSE](LICENSE) and [NOTICE](NOTICE)). Copyright 2026 [Serhii Kupriienko](https://github.com/skupriienko).
