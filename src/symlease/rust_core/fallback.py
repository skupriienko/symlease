"""Pure-Python 1:1 fallback parity implementations matching symlease-worker."""

from __future__ import annotations

from collections.abc import Sequence


def fnv1a_hex_py(text: str) -> str:
    """Deterministic 64-bit FNV-1a hex fingerprint matching Rust fnv1a_hex()."""
    h = 0xCBF29CE484222325
    for b in text.encode("utf-8"):
        h ^= b
        h = (h * 0x00000100000001B3) & 0xFFFFFFFFFFFFFFFF
    return f"{h:016x}"


def detect_rw_cycles_py(edges: Sequence[tuple[str, str]]) -> list[list[str]]:
    """Deterministic iterative 3-color DFS matching Rust detect_rw_cycles()."""
    adj: dict[str, list[str]] = {}
    nodes: set[str] = set()
    for src, dst in edges:
        nodes.add(src)
        nodes.add(dst)
        adj.setdefault(src, []).append(dst)
    for src in adj:
        adj[src] = sorted(set(adj[src]))

    color: dict[str, int] = dict.fromkeys(sorted(nodes), 0)
    parent: dict[str, str | None] = {}
    cycles: list[list[str]] = []

    for start in sorted(nodes):
        if color[start] != 0:
            continue
        stack: list[tuple[str, int]] = [(start, 0)]
        color[start] = 1
        parent[start] = None
        while stack:
            u, idx = stack[-1]
            neighbors = adj.get(u, [])
            if idx < len(neighbors):
                stack[-1] = (u, idx + 1)
                v = neighbors[idx]
                if color[v] == 0:
                    color[v] = 1
                    parent[v] = u
                    stack.append((v, 0))
                elif color[v] == 1:
                    path = [v]
                    cur: str | None = u
                    while cur is not None and cur != v:
                        path.append(cur)
                        cur = parent.get(cur)
                    path.append(v)
                    path.reverse()
                    if path not in cycles:
                        cycles.append(path)
            else:
                color[u] = 2
                stack.pop()
    return cycles
