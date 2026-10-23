"""Shared data contract of the FAQ-generation golden (kb-faq-admin-restore R-1, T-1/T-2).

ONE home for what the build, run, score and report steps must agree on, so the four
CLIs cannot drift apart about where a file lives or what a section id is:

* the **tracked** manifest (``services/tests/fixtures/kb_faq_golden/manifest.json``) —
  hashes, mime types, sizes, pair groups, v2/v3 ids, section counts and object keys
  ONLY. OQ-3 (B 2026-10-22): no HR document text and no FAQ text is ever committed;
* the **local, gitignored** data dir (default ``tmp/kb-faq-golden-data``) holding the
  document files, the extracted content, the per-section text and the v2 reference
  FAQ, mirrored to the ``eval`` bucket (``kb_faq_golden_build push`` / ``pull``);
* the stable section id ``<doc key>:s<ord>:<content-hash prefix>`` — the join key
  between the golden, the held-out aspects and a run. (Which heading / lead-in lines a
  question is held to is NOT defined here: the scorer uses the gate's own builder,
  ``knowledge.faq_gen_context``.)

Everything here is pure (no network, no DB) so it is unit-testable.
"""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any, Iterable, Mapping

#: Repo-relative homes. Paths resolve against this file, so a worktree uses its own.
_REPO = Path(__file__).resolve().parents[4]
FIXTURE_DIR = _REPO / "services" / "tests" / "fixtures" / "kb_faq_golden"
MANIFEST_PATH = FIXTURE_DIR / "manifest.json"
HELDOUT_PATH = FIXTURE_DIR / "heldout_aspects.json"
THRESHOLDS_PATH = Path(__file__).resolve().parent / "thresholds.yaml"
#: Gitignored (``tmp/``): document files + HR text never leave this dir except to the
#: access-controlled ``eval`` bucket.
DEFAULT_DATA_DIR = Path("tmp/kb-faq-golden-data")

#: Roles a manifest document can play. ``negative`` = must be refused with 0 FAQ.
ROLE_POSITIVE = "positive"
ROLE_NEGATIVE = "negative"
ROLES = (ROLE_POSITIVE, ROLE_NEGATIVE)
#: Reference sets, in the order a report lists them.
REF_SONNET = "v2_sonnet"
REF_GEMMA = "v2_gemma"
REF_V3 = "v3_gemma"
REFERENCE_SETS = (REF_SONNET, REF_GEMMA, REF_V3)

_KEY_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")


class ManifestError(ValueError):
    """The manifest cannot be honoured — a gate built on it would measure nothing."""


# ── deterministic text helpers ───────────────────────────────────────────────


def norm_text(text: Any) -> str:
    """NFC + casefold + collapsed whitespace — delegates to the gate's span helper, so the
    golden and R-4 compare text in ONE form (``knowledge.faq_span_overlap``)."""
    from services.runtime.knowledge.faq_span_overlap import norm_text as _norm

    return _norm(text)


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_text(text: str) -> str:
    return sha256_bytes(str(text or "").encode("utf-8"))


def section_id(doc_key: str, ord_: int, content_hash: str) -> str:
    """Stable join key: survives a re-run as long as the section text is the same."""
    return f"{doc_key}:s{int(ord_):03d}:{str(content_hash or '')[:10]}"


def sections_from_content(doc_key: str, content: str) -> list[dict[str, Any]]:
    """Golden sections of one document, through the PRODUCTION splitter.

    ``kb_section`` stores no text; ``faq_gate.load_sections`` recovers it by re-running
    :func:`structure.split_sections` over ``kb_document.content`` — this does the same,
    so a golden section is exactly the text ``kb_derive`` proposes from.
    """
    from services.runtime.knowledge.structure import split_sections

    return [{"id": section_id(doc_key, sec.ord, sec.content_hash), "ord": int(sec.ord),
             "path": sec.section_path, "content_hash": sec.content_hash, "text": sec.text}
            for sec in split_sections(content)]


# ── deterministic file IO ────────────────────────────────────────────────────


def dumps(obj: Any) -> str:
    """Byte-stable JSON (sorted keys, 2-space indent, trailing newline)."""
    return json.dumps(obj, ensure_ascii=False, indent=2, sort_keys=True) + "\n"


def write_json(path: Path, obj: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(dumps(obj), encoding="utf-8")


def read_json(path: Path) -> Any:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    """Rows of an append-only jsonl; a torn last line (killed run) is skipped."""
    rows: list[dict[str, Any]] = []
    if not Path(path).is_file():
        return rows
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            rows.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return rows


# ── data dir layout (local + eval bucket share the same relative paths) ──────


def rel_file(doc: Mapping[str, Any]) -> str:
    return f"files/{doc['key']}{doc.get('ext') or ''}"


def rel_sections(key: str) -> str:
    return f"sections/{key}.json"


def rel_references(key: str) -> str:
    return f"references/{key}.json"


def rel_meta() -> str:
    """Local-only titles/filenames (HR wording) — never in git."""
    return "documents.json"


# ── manifest ─────────────────────────────────────────────────────────────────


def load_manifest(path: Path = MANIFEST_PATH) -> dict[str, Any]:
    data = read_json(path)
    validate_manifest(data)
    return data


def validate_manifest(data: Mapping[str, Any], *, require_derived: bool = False) -> None:
    """Fail loud on anything the gate cannot honour (unknown key, broken pair, …).

    ``require_derived`` additionally asks for the fields ``build extract`` writes
    (hash, size, section count, object keys) — the state the tracked file is in.
    """
    if not isinstance(data, Mapping):
        raise ManifestError("manifest: expected an object")
    docs = data.get("documents")
    if not isinstance(docs, list) or not docs:
        raise ManifestError("manifest: 'documents' must be a non-empty list")
    expected = data.get("expected_documents")
    if expected is not None and len(docs) != int(expected):
        raise ManifestError(f"manifest: {len(docs)} documents, expected {expected}")
    keys: set[str] = set()
    for doc in docs:
        key = str(doc.get("key") or "")
        if not _KEY_RE.match(key) or key in keys:
            raise ManifestError(f"manifest: bad or duplicate key {key!r}")
        keys.add(key)
        if doc.get("role") not in ROLES:
            raise ManifestError(f"manifest: {key}: role must be one of {ROLES}")
        if not isinstance(doc.get("v3_id"), int):
            raise ManifestError(f"manifest: {key}: v3_id must be an integer")
        if require_derived:
            for field in ("sha256", "size", "mime", "sections", "objects"):
                if field not in doc:
                    raise ManifestError(f"manifest: {key}: missing derived field {field!r}")
    if not any(d.get("role") == ROLE_NEGATIVE for d in docs):
        raise ManifestError("manifest: at least one negative document is required")
    groups = {g.get("group"): g for g in data.get("pairs") or []}
    for name in data.get("required_pairs") or []:
        if name not in groups:
            raise ManifestError(f"manifest: required pair group {name!r} is missing")
    for name, group in groups.items():
        members = group.get("members") or []
        if len(members) < 2 or not set(members) <= keys:
            raise ManifestError(f"manifest: pair {name!r} needs ≥2 known members")
    for doc in docs:
        if doc.get("pair_group") and doc["pair_group"] not in groups:
            raise ManifestError(f"manifest: {doc['key']}: unknown pair_group")


def documents(manifest: Mapping[str, Any], *, role: str | None = None) -> list[dict[str, Any]]:
    return [d for d in manifest["documents"] if role is None or d.get("role") == role]


def by_key(rows: Iterable[Mapping[str, Any]]) -> dict[str, dict[str, Any]]:
    return {str(r["key"]): dict(r) for r in rows}
