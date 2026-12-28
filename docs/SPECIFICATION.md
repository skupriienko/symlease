# SymLease Protocol and Concurrency Specification (`v0.1.0`)

- **Document Status**: Normative Protocol Specification
- **Protocol Version**: `symlease/0.1`
- **Persistence Engine**: SQLite 3 (`PRAGMA journal_mode=WAL`, `PRAGMA busy_timeout=5000`)
- **Symbol Reference Format**: `<module>:<QualName>@<sig_sha256_16hex>`

---

## Table of Contents

1. [Abstract, Normative Language & Conformance Profiles](#1-abstract-normative-language--conformance-profiles)
2. [AST Symbol Signature Canonicalization](#2-ast-symbol-signature-canonicalization)
3. [Lease Compatibility Matrix & Cahill SSI Cycle Rule](#3-lease-compatibility-matrix--cahill-ssi-cycle-rule)
4. [Zero-Daemon SQLite-WAL Schema & TTL Pruning](#4-zero-daemon-sqlite-wal-schema--ttl-pruning)
5. [Post-Edit Attestation (`verify_edit`)](#5-post-edit-attestation-verify_edit)
6. [CLI, Stdio JSON-RPC 2.0 MCP Server & Rust Worker Contract](#6-cli-stdio-json-rpc-20-mcp-server--rust-worker-contract)
7. [Appendix A: Normative Positive & Negative Test Vectors](#7-appendix-a-normative-positive--negative-test-vectors)

---

## 1. Abstract, Normative Language & Conformance Profiles

This specification defines AST symbol signature extraction, body-vs-signature delta classification, Cahill Serializable Snapshot Isolation (`rw-antidependency`) cycle detection, zero-daemon SQLite-WAL lease persistence, and Rust-to-Python parity for **`symlease`**.

The key words "**MUST**", "**MUST NOT**", "**REQUIRED**", "**SHALL**", "**SHALL NOT**", "**SHOULD**", "**RECOMMENDED**", "**MAY**", and "**OPTIONAL**" follow BCP 14 (RFC 2119 and RFC 8174).

### 1.1 Conformance Profiles

- **Profile A (AST Signature & Delta Engine)**: Python `ast` and Rust item extraction (`sig_sha256`, `body_sha256`) and `classify_source_delta()`.
- **Profile B (Cahill SSI Cycle Solver)**: Profile A plus iterative 3-color DFS over directed `rw-antidependency` edges.
- **Profile C (SQLite-WAL Lease Ledger)**: Profile B plus `SymLeaseLedger` (`acquire`, `verify_edit`, `detect_cycles`, `release`, `status`) and deterministic `@@ALLOW`/`@@PASS`/`@@CONFLICT` directives.
- **Profile D (Polyglot Rust Worker & Tooling)**: Profile C plus `#![forbid(unsafe_code)]` `symlease-worker` JSON-over-stdio parity, all 8 CLI subcommands, and the 6-tool Stdio MCP server (`2024-11-05`).

---

## 2. AST Symbol Signature Canonicalization

1. **Python Functions & Methods**: `sig_text` **MUST** include decorators, `def`/`async def`, symbol name, `ast.unparse(node.args)`, and `ast.unparse(node.returns)` when present. `body_sha256` **MUST** hash `ast.dump(stmt, include_attributes=False)` across `node.body` exclusively so line-number shifts never alter body hashes.

2. **Python Classes**: `sig_text` **MUST** include decorators, class name, and base classes; each method emits an independent `<module>:<Class>.<method>` symbol.

3. **Rust Items (`language="rust"`)**: `extract_rust_symbol_signatures()` **MUST** extract `fn`, `struct`, `trait`, and `enum` declarations with visibility, `async`, and normalized signature tail separated from brace-delimited body blocks.

---

## 3. Lease Compatibility Matrix & Cahill SSI Cycle Rule

### 3.1 Disjoint & Body-Parallel Leases

| Existing (Agent A) | Requested (Agent B) | Default | Deferred SSI |
| :--- | :--- | :--- | :--- |
| `read` | `read` | `GRANTED` | `GRANTED` |
| `read` | `write_body` | `BODY_ONLY_PARALLEL` | `BODY_ONLY_PARALLEL` |
| `write_body` | `read` | `BODY_ONLY_PARALLEL` | `BODY_ONLY_PARALLEL` |

### 3.2 Write-Write & Signature-Break Rules

| Existing (Agent A) | Requested (Agent B) | Default | Deferred SSI |
| :--- | :--- | :--- | :--- |
| `write_*` | `write_*` | `WAW_SYMBOL_COLLISION` | `WAW_SYMBOL_COLLISION` |
| `read` | `write_sig` | `RAW_SIGNATURE_BREAK` | Adds `A -> B`; aborts on cycle |
| `write_sig` | `read` | Adds `B -> A`; aborts on cycle | Adds `B -> A`; aborts on cycle |

---

## 4. Zero-Daemon SQLite-WAL Schema & TTL Pruning

Implementations **MUST** enforce `PRAGMA busy_timeout=5000` and (for disk paths) `PRAGMA journal_mode=WAL`, maintaining two tables:

- `leases(agent_id, symbol_id, mode CHECK(mode IN ('read','write_body','write_sig')), acquired_at, expires_at)`
- `rw_edges(reader_agent, writer_agent, symbol_id, created_at)`

Every mutating or inspecting ledger call **MUST** prune `expires_at <= now_ts` and delete orphaned `rw_edges` whose endpoints hold no active lease.

---

## 5. Post-Edit Attestation (`verify_edit`)

- Any symbol in `delta["body_only_modified"]` absent from the agent's held `write_body`/`write_sig` set **MUST** emit `MISSING_BODY_LEASE`.
- Any symbol in `delta["signature_modified"]` or `delta["removed"]` absent from the agent's held `write_sig` set **MUST** emit `LEASE_ESCALATION_REQUIRED`.
- When `violations` is non-empty, `valid` **MUST** be `false` and `directive_frame` **MUST** emit `@@CONFLICT path=<sym> reason=<reason>`.

---

## 6. CLI, Stdio JSON-RPC 2.0 MCP Server & Rust Worker Contract

- **CLI (`symlease`)**: `signatures`, `delta`, `acquire`, `verify-edit`, `cycles`, `release`, `status`, `doctor`.
- **MCP (`symlease-mcp`, protocol `2024-11-05`)**: `symlease_signatures`, `symlease_acquire`, `symlease_verify_edit`, `symlease_detect_cycles`, `symlease_lineage`, `symlease_doctor` (`MAX_MCP_CHARS = 8000`).
- **Rust Worker (`symlease-worker`, `#![forbid(unsafe_code)]`)**: Accepts one JSON object per line on `stdin` (`op` in `ping`, `hash_sig`, `detect_rw_cycles`) and writes one JSON response per line on `stdout`.

---

## 7. Appendix A: Normative Positive & Negative Test Vectors

### 7.1 Positive Vectors

| ID | Scenario | Expected Verdict |
| :--- | :--- | :--- |
| `S-POS-01` | Body-only constant change in `def f(x: int) -> int` | `signature_safe=true`, `body_only_modified=["m:f"]` |
| `S-POS-02` | Agent A `write_body(m:f)` + Agent B `read(m:f)` | `granted=true`, `concurrency_mode="BODY_ONLY_PARALLEL"` |
| `S-POS-03` | Single Cahill `rw` edge `t1 --rw--> t2` | `has_cycle=false`, `granted=true` |

### 7.2 Negative Vectors

| ID | Scenario | Expected Verdict |
| :--- | :--- | :--- |
| `S-NEG-01` | Two agents request `write_body(m:f)` | `granted=false`, `conflict_kind="WAW_SYMBOL_COLLISION"` |
| `S-NEG-02` | Agent holds `write_body(m:f)` and adds parameter | `valid=false`, `reason="LEASE_ESCALATION_REQUIRED"` |
| `S-NEG-03` | `t1 --rw--> t2 --rw--> t1` cycle | `granted=false`, `conflict_kind="SSI_DANGEROUS_CYCLE"` |
