# Architecture and Design Rationale (`symlease`)

## Layer 1: The Physical Contradiction

Parallel coding agents face an expensive operational trade-off. Isolating every worker inside a separate `git worktree` duplicates gigabytes of virtual environments, Cargo build targets, and caches while deferring contract conflicts until merge time. Running multiple agents inside one shared tree without coordination causes silent `Read-After-Write` signature breaks and multi-agent write-skew bugs.

The engineering contradiction requires concurrent agents to share one zero-copy workspace safely while allowing maximum true parallelism on overlapping modules.

## Layer 2: AST Symbol Leasing + Cahill SSI vs Alternatives

`symlease` resolves the contradiction by lifting Parnas information hiding and Cahill Serializable Snapshot Isolation from database rows onto AST symbol declarations:

- **Body-only edits** preserve `sig_sha256` and execute concurrently with active readers (`BODY_ONLY_PARALLEL`).
- **Signature mutations** participate in directed `reader --rw--> writer` dependency tracking so closed `T1 --rw--> T2 --rw--> T1` write-skew cycles abort deterministically before writes hit disk.

| Alternative | Why Rejected |
| :--- | :--- |
| `N` `git worktree` clones | Duplicates gigabytes of `.venv` / `target/` and detects contract skew only post-hoc. |
| Coarse file-level locks | Blocks callers from reading or editing disjoint functions inside shared utility files. |
| Central Redis/Postgres lock server | Requires running and monitoring external background daemons for local agent swarms. |

## Layer 3: Pure-Stdlib Python + `#![forbid(unsafe_code)]` Rust Architecture

1. **Pure-Stdlib Python Core (`src/symlease/`)**: Zero third-party dependencies (`dependencies = []`). Owns `signatures.py` (Python `ast` + Rust item extractor), `ssi.py` (Cahill `rw` graph orchestrator), `ledger.py` (SQLite-WAL lease coordinator), `cli.py`, and `mcp_server.py`.
2. **Pure Safe Rust Worker (`rust/`, `#![forbid(unsafe_code)]`)**: Zero external crates. Compiles into `symlease-worker`, running iterative 3-color DFS cycle detection (`detect_rw_cycles`) and 64-bit FNV-1a signature hashing over JSON-over-stdio.
3. **1:1 Pure-Python Fallback (`src/symlease/rust_core/fallback.py`)**: Activates automatically when `symlease-worker` is unavailable, producing identical sorted cycle witnesses.

## Layer 4: Concurrency Boundaries & Failure Modes

- **Crashed Agents**: SQLite-WAL `expires_at` TTL pruning prevents orphaned locks from blocking subsequent waves.
- **Silent Lease Escalation**: `verify_edit()` audits actual before/after AST diffs so an agent holding `write_body` cannot sneak a public parameter or return-type change past readers.
- **Resource Hygiene**: `SymLeaseLedger` supports `with SymLeaseLedger(...) as ledger:` context management and explicit `close()` with zero `ResourceWarning` under `pytest -W error`.

## Layer 5: Verification & Parity Evidence

Every release validates five test tiers (`unit`, `integration`, Hypothesis `property`, 300-seed `fuzz`, `mutation` killers), Cargo unit tests, `ruff`, `mypy --strict`, runnable `examples/`, and `tests/test_zero_leakage_and_examples.py`.
