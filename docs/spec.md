# SymLease Concise Specification (`symlease` v0.1.0)

1. **Signature vs Body Separation**: Every extracted AST symbol (`module:QualName`) carries independent 16-hex `sig_sha256` (declaration header, args, annotations, returns, decorators, class bases) and `body_sha256` (implementation body).
2. **Concurrency Matrix**:
   - `read` + `write_body` on the same symbol by distinct agents -> `GRANTED` (`BODY_ONLY_PARALLEL`).
   - `write_*` + `write_*` on the same symbol by distinct agents -> `CONFLICT` (`WAW_SYMBOL_COLLISION`).
   - `write_sig` against active `read` -> `RAW_SIGNATURE_BREAK` (default) or Cahill `rw-antidependency` edge (`reader -> writer`) under `allow_deferred_ssi=True`, aborting closed cycles with `SSI_DANGEROUS_CYCLE`.
3. **Edit Attestation**: `verify_edit()` checks concrete before/after AST deltas against held leases and emits `@@PASS` or `@@CONFLICT reason=LEASE_ESCALATION_REQUIRED`.
4. **Rust/Python Parity**: `symlease-worker` (`#![forbid(unsafe_code)]`) and `symlease.rust_core.fallback` return identical sorted cycle witnesses and FNV-1a fingerprints.

See [SPECIFICATION.md](SPECIFICATION.md) for the full BCP 14 / RFC 2119 specification.
