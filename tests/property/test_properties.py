"""Property-based Hypothesis tests for symlease AST invariance and Rust/Python parity."""

from __future__ import annotations

from hypothesis import given, settings
from hypothesis import strategies as st

from symlease import classify_source_delta
from symlease.rust_core import detect_rw_cycles, detect_rw_cycles_py, fnv1a_hex_py, hash_sig_fnv1a


@settings(max_examples=40)
@given(val_a=st.integers(min_value=0, max_value=1000), val_b=st.integers(min_value=1001, max_value=2000))
def test_body_only_constant_change_preserves_signature(val_a: int, val_b: int) -> None:
    before = f"def f(x: int) -> int:\n    return x + {val_a}\n"
    after = f"def f(x: int) -> int:\n    return x + {val_b}\n"
    delta = classify_source_delta(before, after, module_name="prop")
    assert delta["signature_safe"] is True
    assert delta["body_only_modified"] == ["prop:f"]


@settings(max_examples=30)
@given(
    edges=st.lists(
        st.tuples(
            st.sampled_from(["t1", "t2", "t3", "t4"]),
            st.sampled_from(["t1", "t2", "t3", "t4"]),
        ),
        min_size=0,
        max_size=10,
    )
)
def test_rust_python_cycle_parity(edges: list[tuple[str, str]]) -> None:
    py_c = detect_rw_cycles_py(edges)
    rs_c, _backend = detect_rw_cycles(edges, use_rust=True)
    assert py_c == rs_c


@settings(max_examples=25)
@given(sig=st.text(alphabet=st.characters(min_codepoint=32, max_codepoint=126), min_size=1, max_size=60))
def test_fnv1a_parity(sig: str) -> None:
    assert hash_sig_fnv1a(sig, use_rust=True) == fnv1a_hex_py(sig)
