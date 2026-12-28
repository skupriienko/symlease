# Architecture: symlease

`symlease` (`v0.1.0`) coordinates zero-copy concurrent edits across parallel coding agents using AST signature vs body hashing (`sig_sha256` vs `body_sha256`), a zero-daemon SQLite-WAL ledger, and a Pure Safe Rust (`#![forbid(unsafe_code)]`) iterative 3-color DFS cycle solver (`symlease-worker`).

## Pipeline

```text
  Agent A (write_body)  /  Agent B (read + write_sig)
        |
        v
  SymLeaseLedger (SQLite-WAL + TTL crash recovery)
        |
        +---> signatures.py (Python AST / Rust item extraction)
        +---> symlease-worker (3-color DFS Cahill rw-cycle detector)
        |
        v
  @@ALLOW / @@PASS  OR  @@CONFLICT (WAW / RAW / SSI_DANGEROUS_CYCLE)
```

## Parity & Safety

- `symlease.rust_core.fallback` produces identical cycle witnesses when `symlease-worker` is absent.
- Detailed specification: [docs/spec.md](spec.md), [docs/SPECIFICATION.md](SPECIFICATION.md), and [docs/ARCHITECTURE_AND_RATIONALE.md](ARCHITECTURE_AND_RATIONALE.md).

# Architecture: symlease

This document defines the dual-plane architecture, data flow, parity contract, operational invariants, and AIAG-VDA Failure Mode and Effects Analysis (FMEA) for `symlease`.

## 1. System Overview

`symlease` separates deterministic control-plane orchestration (zero-runtime-dependency Python `>=3.10`) from optional hot-path data-plane execution (Pure Safe Rust `#![forbid(unsafe_code)]` with exact pure-Python fallback).

## 2. End-to-End Pipeline

```text
  Caller (CLI / Python API / Stdio MCP)
                 |
                 v
  [Stage 1] Input Validation & Canonical Normalization
                 |     - Strict type/schema validation
                 |     - Control-byte & path-traversal guards
                 v
  [Stage 2] Deterministic Core Engine
                 |---> Optional Pure Safe Rust Worker (#![forbid(unsafe_code)])
                 |---> Pure-Python Reference Fallback (1:1 parity)
                 v
  [Stage 3] Structured Output & Verification Receipt
                 |     - Deterministic JSON ordering
                 |     - Reproducible exit codes (0 pass / non-zero fail)
                 v
  Downstream CI/CD Gate, Agent Harness, or Operator
```

## 3. Dual-Plane Parity Contract

1. **Zero mandatory runtime dependencies:** `pyproject.toml` keeps `dependencies = []` on the Python control plane.
2. **Bit-for-bit fallback parity:** Whenever a Rust worker binary is absent or disabled, the pure-Python fallback returns semantically identical results for shared golden fixtures.
3. **Fail-closed safety:** Invalid inputs, malformed payloads, or out-of-range parameters raise explicit typed errors or return non-zero exit codes rather than silently degrading.

## 4. Verification Pyramid

| Tier | Scope | Guarantee |
| :--- | :--- | :--- |
| Unit | Core functions, parsers, validators | Deterministic edge-case correctness |
| Integration | CLI, API, MCP, and fallback paths | End-to-end contract parity |
| Property | Randomized valid/invalid inputs | Idempotence & invariant preservation |
| Security / Fuzz | Malformed / hostile inputs | Zero unhandled crashes or injections |
| Documentation | `README.md` + `docs/*.md` | Reader-first accuracy & zero drift |

## 5. AIAG-VDA Failure Mode & Effects Analysis (FMEA)

| Failure Mode | Potential Effect | Root Cause | Severity | Mitigation | Verification |
| :--- | :--- | :--- | :--- | :--- | :--- |
| Malformed input payload | Incorrect verdict or crash | Missing boundary check | High | Strict schema & type validation | Unit + fuzz tests |
| Rust/Python plane drift | Divergent outputs | Unsynced edit in one plane | High | Shared golden-fixture parity tests | CI parity gate |
| Worker binary missing | Slightly higher latency | Release crate not built | Low | Automatic pure-Python fallback | Fallback test |
| Unbounded input size | Memory/CPU exhaustion | No ceiling on input | High | Explicit size limits & timeouts | Stress/edge test |
| Non-deterministic ordering | Flaky CI receipts | Unsorted dicts/sets | Medium | Canonical sorted-key serialization | Property test |
| Doc/API drift | Operator misuse | Undocumented flag change | Medium | Automated doc quality audit | `audit_doc_quality.py` |

## 6. Operational Constraints

- Local-first, offline-safe execution with no mandatory external SaaS calls.
- Explicit exit codes and JSON output modes for CI/CD integration.
- No `unsafe` Rust blocks and no hidden global mutable state.

## 7. Related Documentation

- [README](../README.md)
- [Competitive Research](COMPETITIVE_RESEARCH.md)
