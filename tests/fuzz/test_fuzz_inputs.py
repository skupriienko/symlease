"""Deterministic 300-seed fuzz harness for symlease graph solver and Rust extractor."""

from __future__ import annotations

import random

from symlease import extract_rust_symbol_signatures
from symlease.rust_core import detect_rw_cycles_py


def test_fuzz_300_random_graphs_and_rust_snippets() -> None:
    rng = random.Random(333001)
    agents = ["a0", "a1", "a2", "a3", "a4", "a5"]
    for _ in range(300):
        edges = [(rng.choice(agents), rng.choice(agents)) for _ in range(rng.randint(0, 12))]
        cycles = detect_rw_cycles_py(edges)
        for cyc in cycles:
            assert len(cyc) >= 2
            assert cyc[0] == cyc[-1]
        snippet = f"pub fn f_{rng.randint(0, 9)}(x: i32) -> i32 {{ x + {rng.randint(1, 99)} }}"
        sigs = extract_rust_symbol_signatures(snippet, module_name="fuzz")
        assert len(sigs) == 1
