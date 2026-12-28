"""symlease: AST-Symbol Signature Hashing & Cahill SSI SQLite-WAL Concurrency Coordinator."""

from __future__ import annotations

from .ledger import SymLeaseLedger
from .signatures import (
    SymbolSignature,
    classify_source_delta,
    extract_rust_symbol_signatures,
    extract_symbol_signatures,
)
from .ssi import analyze_rw_antidependency_graph

__version__ = "0.1.0"

PROTOCOL_PROVENANCE: dict[str, dict[str, str]] = {
    "symlease": {
        "name": "symlease",
        "version": __version__,
        "heritage": "Cahill et al. SIGMOD 2008 Serializable Snapshot Isolation & Bernstein 1966",
        "role": (
            "Zero-copy AST symbol-signature lease coordinator lifting Cahill SSI "
            "rw-antidependency cycle detection and Bernstein disjointness to AST contracts"
        ),
    },
    "signatures": {
        "module": "symlease.signatures",
        "role": "Python ast and Rust item signature vs body SHA-256 separator and delta classifier",
    },
    "ssi": {
        "module": "symlease.ssi",
        "role": "Iterative 3-color DFS Cahill rw-antidependency cycle solver",
    },
    "ledger": {
        "module": "symlease.ledger",
        "role": "Zero-daemon SQLite-WAL lease coordinator with TTL expiry and edit attestation",
    },
}

__all__ = [
    "PROTOCOL_PROVENANCE",
    "SymLeaseLedger",
    "SymbolSignature",
    "__version__",
    "analyze_rw_antidependency_graph",
    "classify_source_delta",
    "extract_rust_symbol_signatures",
    "extract_symbol_signatures",
]
