"""AST symbol signature and body hash extractor for Python and Rust sources."""

from __future__ import annotations

import ast
import hashlib
import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

_RUST_ITEM_RE = re.compile(
    r"^\s*(?P<vis>pub(?:\([^)]*\))?\s+)?(?P<async>async\s+)?"
    r"(?P<kind>fn|struct|trait|enum)\s+(?P<name>[A-Za-z_][A-Za-z0-9_]*)"
    r"(?P<sig>[^{;]*)",
    re.MULTILINE,
)


def canonical_sha256(payload: Mapping[str, Any]) -> str:
    """Compute canonical SHA-256 digest of a JSON-safe dictionary."""
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _short_sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


@dataclass(frozen=True, slots=True)
class SymbolSignature:
    """Canonical AST signature fingerprint separated from implementation body hash."""

    symbol_id: str
    kind: str
    sig_text: str
    sig_sha256: str
    body_sha256: str
    lineno: int
    end_lineno: int

    @property
    def versioned_ref(self) -> str:
        """Canonical module:QualName@sig_sha256 reference."""
        return f"{self.symbol_id}@{self.sig_sha256}"

    def to_dict(self) -> dict[str, Any]:
        """Serialize into a JSON-safe dict."""
        return {
            "symbol_id": self.symbol_id,
            "versioned_ref": self.versioned_ref,
            "kind": self.kind,
            "sig_text": self.sig_text,
            "sig_sha256": self.sig_sha256,
            "body_sha256": self.body_sha256,
            "lineno": self.lineno,
            "end_lineno": self.end_lineno,
        }


def _unparse(node: ast.AST | None) -> str:
    return "" if node is None else ast.unparse(node)


def _func_sig(node: ast.FunctionDef | ast.AsyncFunctionDef) -> str:
    prefix = "async def" if isinstance(node, ast.AsyncFunctionDef) else "def"
    decs = [f"@{_unparse(d)}" for d in node.decorator_list]
    args = _unparse(node.args)
    ret = f" -> {_unparse(node.returns)}" if node.returns is not None else ""
    header = f"{prefix} {node.name}({args}){ret}"
    return ("\n".join(decs) + "\n" + header) if decs else header


def _body_hash(stmts: Sequence[ast.stmt]) -> str:
    return _short_sha256("|".join(ast.dump(s, include_attributes=False) for s in stmts))


def extract_rust_symbol_signatures(
    source: str,
    *,
    module_name: str = "module",
) -> dict[str, SymbolSignature]:
    """Extract lightweight Rust fn/struct/trait/enum signature fingerprints."""
    out: dict[str, SymbolSignature] = {}
    lines = source.splitlines()
    for match in _RUST_ITEM_RE.finditer(source):
        kind = match.group("kind")
        name = match.group("name")
        vis = (match.group("vis") or "").strip()
        is_async = (match.group("async") or "").strip()
        tail = " ".join(match.group("sig").split())
        sig_text = " ".join(p for p in (vis, is_async, kind, name, tail) if p)
        lineno = source[: match.start()].count("\n") + 1
        end_lineno = min(len(lines), lineno + 1)
        brace = source.find("{", match.end())
        body_slice = ""
        if brace != -1:
            depth = 0
            end_pos = brace
            for idx in range(brace, len(source)):
                if source[idx] == "{":
                    depth += 1
                elif source[idx] == "}":
                    depth -= 1
                    if depth == 0:
                        end_pos = idx
                        break
            body_slice = source[brace : end_pos + 1]
            end_lineno = source[: end_pos + 1].count("\n") + 1
        sym_id = f"{module_name}:{name}"
        out[sym_id] = SymbolSignature(
            symbol_id=sym_id,
            kind=f"rust_{kind}",
            sig_text=sig_text,
            sig_sha256=_short_sha256(sig_text),
            body_sha256=_short_sha256(" ".join(body_slice.split())),
            lineno=lineno,
            end_lineno=end_lineno,
        )
    return out


def extract_symbol_signatures(
    source: str,
    *,
    module_name: str = "module",
    language: str = "python",
) -> dict[str, SymbolSignature]:
    """Extract AST symbol signatures cleanly separated from body hashes."""
    if language.strip().lower() == "rust":
        return extract_rust_symbol_signatures(source, module_name=module_name)
    tree = ast.parse(source)
    out: dict[str, SymbolSignature] = {}
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            sym_id = f"{module_name}:{node.name}"
            sig_text = _func_sig(node)
            out[sym_id] = SymbolSignature(
                symbol_id=sym_id,
                kind="async_function" if isinstance(node, ast.AsyncFunctionDef) else "function",
                sig_text=sig_text,
                sig_sha256=_short_sha256(sig_text),
                body_sha256=_body_hash(node.body),
                lineno=int(node.lineno),
                end_lineno=int(node.end_lineno or node.lineno),
            )
        elif isinstance(node, ast.ClassDef):
            cls_id = f"{module_name}:{node.name}"
            decs = [f"@{_unparse(d)}" for d in node.decorator_list]
            bases = ", ".join(_unparse(b) for b in node.bases)
            header = f"class {node.name}({bases})" if bases else f"class {node.name}"
            sig_text = ("\n".join(decs) + "\n" + header) if decs else header
            out[cls_id] = SymbolSignature(
                symbol_id=cls_id,
                kind="class",
                sig_text=sig_text,
                sig_sha256=_short_sha256(sig_text),
                body_sha256=_body_hash(node.body),
                lineno=int(node.lineno),
                end_lineno=int(node.end_lineno or node.lineno),
            )
            for item in node.body:
                if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    m_id = f"{module_name}:{node.name}.{item.name}"
                    m_sig = _func_sig(item)
                    out[m_id] = SymbolSignature(
                        symbol_id=m_id,
                        kind="method",
                        sig_text=m_sig,
                        sig_sha256=_short_sha256(m_sig),
                        body_sha256=_body_hash(item.body),
                        lineno=int(item.lineno),
                        end_lineno=int(item.end_lineno or item.lineno),
                    )
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            sym_id = f"{module_name}:{node.target.id}"
            sig_text = f"{node.target.id}: {_unparse(node.annotation)}"
            val_text = _unparse(node.value) if node.value is not None else ""
            out[sym_id] = SymbolSignature(
                symbol_id=sym_id,
                kind="annotated_var",
                sig_text=sig_text,
                sig_sha256=_short_sha256(sig_text),
                body_sha256=_short_sha256(val_text),
                lineno=int(node.lineno),
                end_lineno=int(node.end_lineno or node.lineno),
            )
    return out


def classify_source_delta(
    before_source: str,
    after_source: str,
    *,
    module_name: str = "module",
    language: str = "python",
) -> dict[str, Any]:
    """Classify touched AST symbols into unchanged, body_only, signature_modified, added, removed."""
    before = extract_symbol_signatures(before_source, module_name=module_name, language=language)
    after = extract_symbol_signatures(after_source, module_name=module_name, language=language)

    unchanged: list[str] = []
    body_only: list[str] = []
    sig_mod: list[str] = []
    added = sorted(set(after) - set(before))
    removed = sorted(set(before) - set(after))

    for sym_id in sorted(set(before) & set(after)):
        if before[sym_id].sig_sha256 != after[sym_id].sig_sha256:
            sig_mod.append(sym_id)
        elif before[sym_id].body_sha256 != after[sym_id].body_sha256:
            body_only.append(sym_id)
        else:
            unchanged.append(sym_id)

    payload: dict[str, Any] = {
        "module": module_name,
        "language": language,
        "unchanged": unchanged,
        "body_only_modified": body_only,
        "signature_modified": sig_mod,
        "added": added,
        "removed": removed,
        "signature_safe": len(sig_mod) == 0 and len(removed) == 0,
    }
    payload["receipt_sha256"] = canonical_sha256(payload)
    return payload
