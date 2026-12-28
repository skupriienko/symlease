# Changelog

All notable changes to `symlease` follow Keep a Changelog and Semantic Versioning.

## [0.1.0] - 2026-12-28

### Added

- Initial public open-source release of `symlease` (`Apache-2.0`).
- Python `ast` and Rust item (`fn`, `struct`, `trait`, `enum`) symbol signature vs body hash separator and delta classifier (`symlease.signatures`).
- Cahill Serializable Snapshot Isolation `rw-antidependency` 3-color DFS cycle detector (`symlease.ssi`).
- Zero-daemon SQLite-WAL lease coordinator (`PRAGMA journal_mode=WAL`) supporting `BODY_ONLY_PARALLEL` execution, TTL crash recovery, post-edit attestation, and `@@CONFLICT` directives (`symlease.ledger`).
- `#![forbid(unsafe_code)]` Pure Safe Rust JSON-over-stdio worker (`rust/`, `symlease-worker`) with 1:1 Python fallback parity.
- CLI (`symlease`), 6-tool Stdio MCP server (`symlease-mcp`), Agent Skill (`SKILL.md`), `quipu`-grade RFC specification, runnable examples, and 5-tier + zero-leakage test pyramid.
