"""Zero-daemon SQLite-WAL AST-symbol lease coordinator with Cahill SSI cycle blocking."""

from __future__ import annotations

import contextlib
import sqlite3
import time
from collections.abc import Iterator, Sequence
from pathlib import Path
from typing import Any

from .signatures import canonical_sha256, classify_source_delta
from .ssi import analyze_rw_antidependency_graph


class SymLeaseLedger:
    """Zero-daemon SQLite-WAL AST-symbol lease coordinator."""

    def __init__(self, db_path: Path | str = ":memory:") -> None:
        self._db_path = str(db_path)
        self._conn: sqlite3.Connection | None = None
        if self._db_path == ":memory:":
            self._conn = self._open_conn()
            self._init_schema(self._conn)
        else:
            Path(self._db_path).parent.mkdir(parents=True, exist_ok=True)
            with contextlib.closing(self._open_conn()) as conn:
                self._init_schema(conn)

    def close(self) -> None:
        """Explicitly close any held in-memory SQLite connection."""
        if self._conn is not None:
            self._conn.close()
            self._conn = None

    def __enter__(self) -> SymLeaseLedger:
        return self

    def __exit__(self, *args: object) -> None:
        self.close()

    def __del__(self) -> None:
        with contextlib.suppress(Exception):
            self.close()

    def _open_conn(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self._db_path, timeout=5.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA busy_timeout=5000")
        if self._db_path != ":memory:":
            conn.execute("PRAGMA journal_mode=WAL")
        return conn

    @contextlib.contextmanager
    def _session(self) -> Iterator[sqlite3.Connection]:
        if self._conn is not None:
            yield self._conn
            self._conn.commit()
        else:
            with contextlib.closing(self._open_conn()) as conn:
                yield conn
                conn.commit()

    @staticmethod
    def _init_schema(conn: sqlite3.Connection) -> None:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS leases (
                agent_id TEXT NOT NULL,
                symbol_id TEXT NOT NULL,
                mode TEXT NOT NULL CHECK(mode IN ('read', 'write_body', 'write_sig')),
                acquired_at REAL NOT NULL,
                expires_at REAL NOT NULL,
                PRIMARY KEY (agent_id, symbol_id, mode)
            );
            CREATE TABLE IF NOT EXISTS rw_edges (
                reader_agent TEXT NOT NULL,
                writer_agent TEXT NOT NULL,
                symbol_id TEXT NOT NULL,
                created_at REAL NOT NULL,
                PRIMARY KEY (reader_agent, writer_agent, symbol_id)
            );
            """
        )

    @staticmethod
    def _prune_expired(conn: sqlite3.Connection, now_ts: float) -> None:
        conn.execute("DELETE FROM leases WHERE expires_at <= ?", (now_ts,))
        conn.execute(
            """
            DELETE FROM rw_edges
            WHERE reader_agent NOT IN (SELECT DISTINCT agent_id FROM leases)
               OR writer_agent NOT IN (SELECT DISTINCT agent_id FROM leases)
            """
        )

    def acquire(
        self,
        agent_id: str,
        *,
        read_symbols: Sequence[str] = (),
        write_body_symbols: Sequence[str] = (),
        write_sig_symbols: Sequence[str] = (),
        ttl_sec: int = 300,
        allow_deferred_ssi: bool = False,
        use_rust: bool = True,
    ) -> dict[str, Any]:
        """Acquire symbol leases enforcing WAW exclusion, body-only parallelism, and Cahill SSI."""
        clean_agent = agent_id.strip()
        if not clean_agent:
            raise ValueError("agent_id must be non-empty.")

        reads = sorted({s.strip() for s in read_symbols if s.strip()})
        w_body = sorted({s.strip() for s in write_body_symbols if s.strip()})
        w_sig = sorted({s.strip() for s in write_sig_symbols if s.strip()})
        all_writes = sorted(set(w_body) | set(w_sig))

        now_ts = time.time()
        expires_at = now_ts + max(1, int(ttl_sec))

        with self._session() as conn:
            self._prune_expired(conn, now_ts)
            existing_rows = conn.execute(
                "SELECT agent_id, symbol_id, mode FROM leases WHERE agent_id != ?",
                (clean_agent,),
            ).fetchall()

            for row in existing_rows:
                other = str(row["agent_id"])
                sym = str(row["symbol_id"])
                mode = str(row["mode"])
                if mode in ("write_body", "write_sig") and sym in all_writes:
                    res: dict[str, Any] = {
                        "granted": False,
                        "status": "CONFLICT",
                        "conflict_kind": "WAW_SYMBOL_COLLISION",
                        "agent_id": clean_agent,
                        "conflicting_agent": other,
                        "symbol_id": sym,
                        "directive_frame": f"@@CONFLICT path={sym} reason=WAW_SYMBOL_COLLISION",
                    }
                    res["receipt_sha256"] = canonical_sha256(res)
                    return res

            new_edges: list[tuple[str, str, str]] = []
            parallel_body: list[str] = []
            for row in existing_rows:
                other = str(row["agent_id"])
                sym = str(row["symbol_id"])
                mode = str(row["mode"])
                if mode == "read" and sym in w_sig:
                    if not allow_deferred_ssi:
                        res = {
                            "granted": False,
                            "status": "CONFLICT",
                            "conflict_kind": "RAW_SIGNATURE_BREAK",
                            "agent_id": clean_agent,
                            "conflicting_agent": other,
                            "symbol_id": sym,
                            "directive_frame": f"@@CONFLICT path={sym} reason=RAW_SIGNATURE_BREAK",
                        }
                        res["receipt_sha256"] = canonical_sha256(res)
                        return res
                    new_edges.append((other, clean_agent, sym))
                elif mode == "write_sig" and sym in reads:
                    new_edges.append((clean_agent, other, sym))
                elif (mode == "read" and sym in w_body) or (mode == "write_body" and sym in reads):
                    parallel_body.append(sym)

            existing_edges = [
                (str(r["reader_agent"]), str(r["writer_agent"]), str(r["symbol_id"]))
                for r in conn.execute("SELECT reader_agent, writer_agent, symbol_id FROM rw_edges").fetchall()
            ]
            candidate = sorted(set(existing_edges) | set(new_edges))
            cycle_res = analyze_rw_antidependency_graph(candidate, use_rust=use_rust)
            if cycle_res["has_cycle"]:
                witness = new_edges[0][2] if new_edges else "graph"
                res = {
                    "granted": False,
                    "status": "CONFLICT",
                    "conflict_kind": "SSI_DANGEROUS_CYCLE",
                    "agent_id": clean_agent,
                    "cycles": cycle_res["cycles"],
                    "backend": cycle_res["backend"],
                    "directive_frame": f"@@CONFLICT path={witness} reason=SSI_DANGEROUS_CYCLE",
                }
                res["receipt_sha256"] = canonical_sha256(res)
                return res

            for sym in reads:
                conn.execute(
                    "INSERT OR REPLACE INTO leases VALUES (?, ?, 'read', ?, ?)",
                    (clean_agent, sym, now_ts, expires_at),
                )
            for sym in w_body:
                conn.execute(
                    "INSERT OR REPLACE INTO leases VALUES (?, ?, 'write_body', ?, ?)",
                    (clean_agent, sym, now_ts, expires_at),
                )
            for sym in w_sig:
                conn.execute(
                    "INSERT OR REPLACE INTO leases VALUES (?, ?, 'write_sig', ?, ?)",
                    (clean_agent, sym, now_ts, expires_at),
                )
            for r_ag, w_ag, sym in new_edges:
                conn.execute(
                    "INSERT OR REPLACE INTO rw_edges VALUES (?, ?, ?, ?)",
                    (r_ag, w_ag, sym, now_ts),
                )

        granted: dict[str, Any] = {
            "granted": True,
            "status": "GRANTED",
            "agent_id": clean_agent,
            "concurrency_mode": "BODY_ONLY_PARALLEL" if parallel_body else "DISJOINT_SERIALIZABLE",
            "parallel_body_symbols": sorted(set(parallel_body)),
            "rw_edges_added": [{"reader": r, "writer": w, "symbol_id": s} for r, w, s in new_edges],
            "directive_frame": f"@@ALLOW target={clean_agent}",
        }
        granted["receipt_sha256"] = canonical_sha256(granted)
        return granted

    def verify_edit(
        self,
        agent_id: str,
        before_source: str,
        after_source: str,
        *,
        module_name: str = "module",
        language: str = "python",
    ) -> dict[str, Any]:
        """Verify concrete edit diff stayed within held symbol leases."""
        clean_agent = agent_id.strip()
        delta = classify_source_delta(before_source, after_source, module_name=module_name, language=language)
        now_ts = time.time()
        with self._session() as conn:
            self._prune_expired(conn, now_ts)
            rows = conn.execute(
                "SELECT symbol_id, mode FROM leases WHERE agent_id = ?",
                (clean_agent,),
            ).fetchall()
        held_body = {str(r["symbol_id"]) for r in rows if r["mode"] in ("write_body", "write_sig")}
        held_sig = {str(r["symbol_id"]) for r in rows if r["mode"] == "write_sig"}

        violations: list[dict[str, str]] = []
        for sym in delta["body_only_modified"]:
            if sym not in held_body:
                violations.append({"symbol_id": sym, "reason": "MISSING_BODY_LEASE"})
        for sym in delta["signature_modified"] + delta["removed"]:
            if sym not in held_sig:
                violations.append({"symbol_id": sym, "reason": "LEASE_ESCALATION_REQUIRED"})

        valid = len(violations) == 0
        frame = (
            f"@@PASS target={module_name}"
            if valid
            else f"@@CONFLICT path={violations[0]['symbol_id']} reason={violations[0]['reason']}"
        )
        out: dict[str, Any] = {
            "valid": valid,
            "agent_id": clean_agent,
            "module": module_name,
            "violations": violations,
            "delta": delta,
            "directive_frame": frame,
        }
        out["receipt_sha256"] = canonical_sha256(out)
        return out

    def detect_cycles(self, *, use_rust: bool = True) -> dict[str, Any]:
        """Check active rw-antidependency graph for Cahill SSI cycles."""
        now_ts = time.time()
        with self._session() as conn:
            self._prune_expired(conn, now_ts)
            edges = [
                (str(r["reader_agent"]), str(r["writer_agent"]), str(r["symbol_id"]))
                for r in conn.execute("SELECT reader_agent, writer_agent, symbol_id FROM rw_edges").fetchall()
            ]
        return analyze_rw_antidependency_graph(edges, use_rust=use_rust)

    def release(self, agent_id: str) -> dict[str, Any]:
        """Release all active leases and rw edges owned by an agent."""
        clean_agent = agent_id.strip()
        with self._session() as conn:
            cur = conn.execute("DELETE FROM leases WHERE agent_id = ?", (clean_agent,))
            conn.execute(
                "DELETE FROM rw_edges WHERE reader_agent = ? OR writer_agent = ?",
                (clean_agent, clean_agent),
            )
            released = int(cur.rowcount)
        return {
            "ok": True,
            "agent_id": clean_agent,
            "released_leases": released,
            "directive_frame": f"@@DONE target={clean_agent}",
        }

    def status(self) -> dict[str, Any]:
        """Inspect active leases and Cahill rw-antidependency edges."""
        now_ts = time.time()
        with self._session() as conn:
            self._prune_expired(conn, now_ts)
            lease_rows = conn.execute(
                "SELECT agent_id, symbol_id, mode, expires_at FROM leases ORDER BY agent_id, symbol_id, mode"
            ).fetchall()
            edge_rows = conn.execute(
                "SELECT reader_agent, writer_agent, symbol_id FROM rw_edges "
                "ORDER BY reader_agent, writer_agent, symbol_id"
            ).fetchall()
        leases = [
            {
                "agent_id": str(r["agent_id"]),
                "symbol_id": str(r["symbol_id"]),
                "mode": str(r["mode"]),
                "expires_at": float(r["expires_at"]),
            }
            for r in lease_rows
        ]
        edges = [
            {
                "reader_agent": str(r["reader_agent"]),
                "writer_agent": str(r["writer_agent"]),
                "symbol_id": str(r["symbol_id"]),
            }
            for r in edge_rows
        ]
        return {
            "ok": True,
            "active_leases": len(leases),
            "rw_edges_count": len(edges),
            "leases": leases,
            "rw_edges": edges,
        }
