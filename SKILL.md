---
name: symlease
description: Coordinate zero-copy concurrent agent code edits by separating AST symbol signature hashes from body hashes and enforcing Cahill Serializable Snapshot Isolation rw-antidependency cycle detection in a zero-daemon SQLite-WAL ledger via CLI, Python SDK, or 6-tool Stdio MCP server.
license: Apache-2.0
---

# SymLease Agent Skill (`symlease`)

Use `symlease` to run parallel coding agents on one shared repository without cloning worktrees, while catching signature breaks and multi-agent read-skew cycles before edits touch disk.

## Prerequisites & Setup

Install Python `3.10+`, then install and verify `symlease`:

```bash
pip install "git+https://github.com/skupriienko/symlease.git"
symlease doctor --json
```

Optional MCP server setup (Claude Desktop, Cursor, Windsurf, Gemini CLI): run `symlease-mcp` (protocol `2024-11-05`, exposes 6 tools: `symlease_signatures`, `symlease_acquire`, `symlease_verify_edit`, `symlease_detect_cycles`, `symlease_lineage`, `symlease_doctor`).

## When to Use

- Dispatching parallel coding agents on overlapping modules where body refactors preserve public AST signatures (`BODY_ONLY_PARALLEL`).
- Checking before/after Python or Rust source edits to verify zero unintended signature changes.
- Blocking multi-agent `rw-antidependency` write-skew cycles (`T1 --rw--> T2 --rw--> T1`) before writing files.

## When Not to Use

- Isolating runtime side effects such as network ports, databases, or OS environment changes.
- Locking binary assets or plain prose documents without AST symbol declarations.

## Task Routing & Ordered Workflow

### Contract Analysis & Leasing

| Task | Tool / API | Action |
| :--- | :--- | :--- |
| **Hash Signatures** | `symlease signatures` / `symlease_signatures` | Compute independent `sig_sha256` and `body_sha256` per AST symbol |
| **Acquire Lease** | `symlease acquire` / `symlease_acquire` | Request `read`, `write_body`, or `write_sig` enforcing Cahill SSI |
| **Attest Edit** | `symlease verify-edit` / `symlease_verify_edit` | Confirm concrete before/after AST delta respects held leases |

### Cycle Inspection & Release

| Task | Tool / API | Action |
| :--- | :--- | :--- |
| **Inspect Cycles** | `symlease cycles` / `symlease_detect_cycles` | Audit active `rw-antidependency` graph via Rust 3-color DFS |
| **Release Lease** | `symlease release` / `symlease_acquire(release)` | Free active leases and incident `rw` edges after commit |

## Critical Rules for AI Agents

1. **Acquire Before Writing**: Request `write_body` for internal refactors or `write_sig` for API changes prior to modifying files.

2. **Never Escalate Silently**: If `verify_edit()` returns `LEASE_ESCALATION_REQUIRED`, abort the edit or acquire a `write_sig` lease first.

3. **Halt on `@@CONFLICT`**: Respect `WAW_SYMBOL_COLLISION`, `RAW_SIGNATURE_BREAK`, and `SSI_DANGEROUS_CYCLE` verdicts fail-closed.

4. **Release on Completion**: Call `release(agent_id)` after verification passes so waiting agents proceed without waiting for TTL expiry.
