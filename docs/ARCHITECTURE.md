# `symlease` Architecture

## Overview

`symlease` is a zero-copy, zero-daemon symbol lease coordinator designed to prevent write-skew, signature breaks, and write-write collisions when multiple AI coding agents edit a shared working tree concurrently. Instead of cloning repositories into `N` heavy `git worktree` sandboxes or locking entire source files, `symlease` separates each declaration's public interface fingerprint (`sig_sha256`) from its private implementation body (`body_sha256`) and enforces Cahill Serializable Snapshot Isolation (`rw-antidependency` cycle blocking) over a local SQLite-WAL ledger.

The runtime has zero third-party Python dependencies (`dependencies = []` in `pyproject.toml`, Python 3.10+) and ships an optional Pure Safe Rust (`#![forbid(unsafe_code)]`, zero crates.io dependencies) worker (`symlease-worker`) for iterative 3-color DFS cycle detection and 64-bit FNV-1a signature hashing with an exact 1:1 pure-Python fallback (`symlease.rust_core.fallback`).

## Dual-Plane System Architecture

```text
  Agent A (write_body: billing:price)        Agent B (read: billing:price, write_sig: billing:tax)
                 |                                                    |
                 v                                                    v
  +-----------------------------------------------------------------------------------+
  |                  Public Surface: CLI (symlease) | Python SDK | MCP                |
  |        (symlease-mcp: 6 tools, Stdio JSON-RPC 2.0, protocolVersion 2024-11-05)    |
  +-----------------------------------------+-----------------------------------------+
                                            |
                                            v
  +-----------------------------------------------------------------------------------+
  |                      SymLeaseLedger (Zero-Daemon SQLite-WAL)                      |
  |    PRAGMA journal_mode=WAL, busy_timeout=5000  |  tables: leases, rw_edges        |
  |    _prune_expired() TTL crash recovery  |  @@ALLOW / @@PASS / @@CONFLICT          |
  +--------------------+----------------------------------------+---------------------+
                       |                                        |
                       v                                        v
  +----------------------------------+    +-------------------------------------------+
  |      signatures.py / AST         |    |        ssi.py + rust_core/                |
  |  extract_symbol_signatures()     |    |  analyze_rw_antidependency_graph()        |
  |  classify_source_delta()         |    |  detect_rw_cycles()                       |
  |  Python ast + Rust fn/struct/    |    |  [symlease-worker Rust 3-color DFS]       |
  |  trait/enum parsing              |    |  [1:1 fallback: rust_core.fallback]       |
  +----------------------------------+    +-------------------------------------------+
```

## Module & Symbol Responsibilities

| Module / Component | Key Symbols | Responsibility |
| :--- | :--- | :--- |
| `symlease.signatures` | `extract_symbol_signatures()`, `classify_source_delta()` | Parses Python `ast` declarations (`def`, `async def`, `class`, methods, annotated globals) and Rust items (`fn`, `struct`, `trait`, `enum`), emitting independent `sig_sha256` and `body_sha256` digests. |
| `symlease.ssi` | `analyze_rw_antidependency_graph()`, `detect_rw_cycles()` | Models directed `reader --rw--> sig_writer` antidependency edges and detects closed cycles (`T1 --rw--> T2 --rw--> T1`) representing Cahill SSI write-skew anomalies. |
| `symlease.ledger` | `SymLeaseLedger`, `acquire()`, `verify_edit()`, `release()`, `status()` | SQLite-WAL coordinator enforcing `WAW_SYMBOL_COLLISION`, `RAW_SIGNATURE_BREAK`, `SSI_DANGEROUS_CYCLE`, and `LEASE_ESCALATION_REQUIRED` directives with TTL expiration. |
| `symlease.rust_core` | `rust_core.fallback`, `symlease-worker` | Bridges JSON-over-stdio calls to the `#![forbid(unsafe_code)]` zero-crate Rust worker executing iterative 3-color DFS cycle detection and 64-bit FNV-1a hashing. |
| `symlease.cli` | `main()` (`doctor`, `signatures`, `delta`, `acquire`, `verify-edit`, `cycles`, `status`, `release`) | Provides 8 deterministic CLI commands with `--json` output for orchestrators and CI pipelines. |
| `symlease.mcp_server` | `symlease-mcp` | Exposes 6 bounded tools (`symlease_signatures`, `symlease_acquire`, `symlease_verify_edit`, `symlease_detect_cycles`, `symlease_lineage`, `symlease_doctor`) over stdio JSON-RPC 2.0. |

## Lease Compatibility Matrix & Concurrency Modes

| Held Lease \ Requested Lease | `read` | `write_body` | `write_sig` |
| :--- | :--- | :--- | :--- |
| **`read`** | `DISJOINT_SERIALIZABLE` (allow) | `BODY_ONLY_PARALLEL` (allow) | Record `reader --rw--> writer`; reject if closed cycle (`SSI_DANGEROUS_CYCLE`) |
| **`write_body`** | `BODY_ONLY_PARALLEL` (allow) | `WAW_SYMBOL_COLLISION` (reject) | `WAW_SYMBOL_COLLISION` (reject) |
| **`write_sig`** | `RAW_SIGNATURE_BREAK` or `rw` edge (deferred SSI) | `WAW_SYMBOL_COLLISION` (reject) | `WAW_SYMBOL_COLLISION` (reject) |

## Conformance Profiles (A–D)

1. **Profile A (AST Signature & Delta Engine):** Python `ast` and Rust declaration hashing (`sig_sha256` vs `body_sha256`) and `classify_source_delta()` partitioning edits into unchanged, body-only, signature, added, and removed.
2. **Profile B (Cahill SSI Cycle Solver):** Iterative 3-color DFS cycle detection over directed `rw-antidependency` graphs returning deterministic cycle witnesses.
3. **Profile C (SQLite-WAL Lease Coordinator):** Full `SymLeaseLedger` lifecycle with `PRAGMA journal_mode=WAL`, `busy_timeout=5000`, `ttl_sec` crash recovery via `_prune_expired()`, and `@@ALLOW` / `@@PASS` / `@@CONFLICT` directives.
4. **Profile D (Polyglot Worker & Tooling):** Pure Safe Rust `symlease-worker` parity, all 8 CLI subcommands, and the 6-tool stdio MCP server (`2024-11-05`).

## Post-Edit Contract Attestation Flow

```text
  Before source (mod.py) + After source (mod.py)
                      |
                      v
         classify_source_delta()
                      |
       +--------------+--------------+
       v                             v
  [body_only change]          [signature / added / removed]
       |                             |
       v                             v
  Allowed under               Requires write_sig lease;
  write_body lease            else @@CONFLICT reason=LEASE_ESCALATION_REQUIRED
```

## AIAG-VDA FMEA Table

| Failure Mode | Potential Effect | Severity | Cause | Occurrence | Detection | Mitigation |
| :--- | :--- | :---: | :--- | :---: | :--- | :--- |
| Two agents modify same symbol concurrently | Lost update / corrupted file | 9 | Uncoordinated writes in shared tree | 4 | `acquire()` conflict check | Reject second writer with `WAW_SYMBOL_COLLISION` before disk write |
| Write-skew across two interdependent symbols | Semantic breakage despite disjoint files | 9 | `T1` reads `alpha`/writes `beta`, `T2` reads `beta`/writes `alpha` | 3 | Iterative 3-color DFS (`detect_rw_cycles`) | Reject cycle-closing request with `SSI_DANGEROUS_CYCLE` |
| Body-only agent silently alters public signature | Downstream caller `TypeError` / ABI mismatch | 8 | Agent exceeds `write_body` scope | 3 | `verify_edit()` AST delta | Emit `@@CONFLICT reason=LEASE_ESCALATION_REQUIRED` |
| Crashed agent leaves orphaned lease | Deadlock blocking other workers | 7 | Process killed before `release()` | 3 | `expires_at` check in `_prune_expired()` | Automatic TTL pruning clears expired leases and incident `rw_edges` |
| SQLite lock contention under burst acquires | Transient `database is locked` error | 5 | Simultaneous writers on one ledger file | 3 | SQLite busy handler | Enable `PRAGMA journal_mode=WAL` and `busy_timeout=5000` |
| Rust worker binary missing on host | Subprocess launch failure | 4 | Package installed without Cargo toolchain | 4 | Worker probe in `rust_core` | Transparent 1:1 pure-Python fallback (`rust_core.fallback`) |

## Operational Boundaries & Non-Goals

- **No OS/Port/DB Side-Effect Isolation:** `symlease` governs static AST symbol contracts only; pair it with containers or isolated fixtures when concurrent agents mutate live network ports, databases, or external files.
- **No Unstructured Prose / Binary Leasing:** Files without parseable Python or Rust AST declarations lack symbol boundaries; use file-level Bernstein partitioning (`concurrency-gate`) for Markdown, configs, or media.
- **Single-Host Coordinator:** SQLite-WAL coordinates agents sharing one local filesystem. For multi-machine clusters requiring Raft linearizability, use `etcd`, `Apache ZooKeeper`, or `HashiCorp Consul`.

## Verification Strategy

- `tests/` enforces a 5-tier pyramid: `unit`, `integration`, `property` (Hypothesis), 300-seed `fuzz`, and `mutation` killers.
- `tests/test_zero_leakage_and_examples.py` validates runnable scripts (`examples/01_quickstart.py`, `examples/02_real_world_pipeline.py`, `examples/03_edge_cases_and_benchmark.py`) and zero PII leakage.
- `symlease doctor --json` verifies Python runtime, optional Pure Safe Rust worker availability, and 1:1 cycle witness parity.

## SQLite-WAL Schema & TTL Recovery

- `leases`: tracks `(symbol, agent_id, mode, sig_sha256, expires_at)` under `PRAGMA journal_mode=WAL` and `busy_timeout=5000`.
- `rw_edges`: tracks directed `(reader_agent, writer_agent, symbol, expires_at)` antidependency edges for Cahill SSI cycle checks.
- `_prune_expired()` executes opportunistically before every `acquire()` and `status()` call, removing expired leases and any incident `rw_edges` from crashed workers.

## Rust Worker Parity Contract

- The `symlease-worker` crate compiles with `#![forbid(unsafe_code)]` and zero crates.io dependencies.
- Both `symlease-worker` and `symlease.rust_core.fallback` implement iterative 3-color DFS cycle detection and 64-bit FNV-1a signature hashing.
- Cycle witnesses are returned in deterministic sorted order so parity tests assert exact equality between Rust and Python execution paths.
- Communication uses line-delimited JSON over stdio (`shell=False`) with no temporary files or network sockets.
