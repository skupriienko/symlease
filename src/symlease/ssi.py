"""Cahill Serializable Snapshot Isolation (rw-antidependency) cycle solver."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from .rust_core import detect_rw_cycles
from .signatures import canonical_sha256


def analyze_rw_antidependency_graph(
    edges: Sequence[tuple[str, str, str]],
    *,
    use_rust: bool = True,
) -> dict[str, Any]:
    """Detect Cahill SSI dangerous cycles over (reader, writer, symbol_id) edges."""
    pairs = [(r, w) for r, w, _sym in edges]
    cycles, backend = detect_rw_cycles(pairs, use_rust=use_rust)
    report: dict[str, Any] = {
        "has_cycle": len(cycles) > 0,
        "cycle_count": len(cycles),
        "cycles": cycles,
        "edge_count": len(edges),
        "backend": backend,
    }
    report["receipt_sha256"] = canonical_sha256(report)
    return report
