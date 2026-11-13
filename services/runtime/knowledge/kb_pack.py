"""Seed a KB pack through the PRODUCTION ingest path (Golden 2 · G-11).

A *pack* is one tracked JSON file of synthetic data: KB scopes, policy documents
(Markdown), and the kNN examples that let the Intent Gateway recognise the turns
those documents answer. Nothing in this module knows which use case it is
seeding — "nghỉ phép" exists only inside ``packs/*.json`` (rules.md §3.2: a use
case may be DATA, never a production symbol).

Why a loader instead of ``INSERT``-by-hand: a hand-written row set drifts from
the pipeline it is supposed to represent. Everything here goes through the same
calls the Temporal activities make, in the same order:

``ensure_scopes``            ``kb_scope`` (upsert on the ``(tenant, BU)`` key)
``KnowledgeIngestor.ingest_document``
                             → ``kb_document`` + ``kb_section`` + ``kb_chunk``
                               + ``kb_document_audience`` + ``kb_applicability``
                               + ``ready`` (the whole R-01/R-02/R-17 lifecycle)
``store_doc_date`` → ``apply_date_supersede``
                             same order as ``activities/kb_ingest`` (R-27)
``faq_gen.propose_for_sections`` → ``faq_publish.publish_derived`` (gate, R-24) →
``approval_seed.release_through_chain`` (the R-12 chain, ``seed:`` approver)

**No model is ever called.** Only sections that already ARE curated Q&A rows
(``- Câu hỏi:`` / ``- Trả lời:``, recognised by ``faq_gen.qa_row_proposal``) are
handed to the proposer, so ``propose_for_sections`` finds nothing left to ask an
LLM about and the published FAQ is byte-identical on every run. Prose articles
("Điều 4 …") are NOT proposed: they serve retrieval + citation (T2) and a T1
shortcut for them is model-dependence. The gate still verifies every span verbatim.

Idempotence = the ingest ``content_hash`` check (a re-run reports ``duplicate``).
Fail-loud: a pack declares how many FAQ it expects per document
(``expect_published_faq``); a run that cannot account for them raises instead of
leaving a knowledge base that answers some questions and silently refuses others.
"""
from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any, Callable, Sequence

logger = logging.getLogger(__name__)

#: Tracked pack directory shipped inside the API/worker image.
PACK_DIR = Path(__file__).resolve().parent / "packs"

DEFAULT_COLLECTION = "policy"

#: Audience written when a pack document declares none. EXPLICIT because zero
#: audience rows means "nobody can retrieve it" (fail-closed, R-03) — a seeded
#: policy nobody can read would look like a retrieval bug.
TENANT_WIDE_AUDIENCE: tuple[dict[str, str], ...] = ({"kind": "all"},)

#: ``intent_example.origin`` for pack rows. Seeded rows are tenant-wide
#: (``owner_sub IS NULL``) and carry a ``source_ref``, which is what makes them
#: removable with ONE statement (:data:`DELETE_EXAMPLES_SQL`).
ORIGIN_SEED = "seed"

#: The one statement that undoes :func:`seed_intent_examples` (OQ-7: seeding the
#: shared corpus must be reversible without touching anything else).
DELETE_EXAMPLES_SQL = (
    "DELETE FROM intent_example "
    " WHERE tenant_id = %(tenant)s AND origin = %(origin)s "
    "   AND owner_sub IS NULL AND source_ref = ANY(%(refs)s::text[])"
)

_SCOPE_UPSERT_SQL = """
    INSERT INTO kb_scope (tenant_id, business_unit, label, aliases,
                          source_department_codes)
    VALUES (%(tenant)s, %(bu)s, %(label)s, %(aliases)s, %(departments)s)
    ON CONFLICT (coalesce(tenant_id, ''), coalesce(business_unit, ''))
    DO UPDATE SET label = EXCLUDED.label, aliases = EXCLUDED.aliases,
                  source_department_codes = EXCLUDED.source_department_codes,
                  updated_at = NOW()
    RETURNING id
"""


class PackError(ValueError):
    """A malformed pack. Raised eagerly so a typo never seeds half a corpus."""


# ── pack shape ───────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class ScopeSpec:
    """One ``kb_scope`` row. ``business_unit`` is the pack's OWN key.

    The unique index is ``(coalesce(tenant_id,''), coalesce(business_unit,''))``,
    so a pack that left ``business_unit`` empty would upsert the tenant-wide row
    and rename whatever scope already owned it. A pack therefore must name its
    business unit.
    """

    key: str
    business_unit: str
    label: str
    aliases: tuple[str, ...] = ()
    departments: tuple[str, ...] = ()


@dataclass(frozen=True)
class DocSpec:
    """One policy document to ingest."""

    key: str
    title: str
    markdown: str
    scopes: tuple[str, ...]
    doc_code: str = ""
    collection: str = DEFAULT_COLLECTION
    audience: tuple[dict[str, Any], ...] = TENANT_WIDE_AUDIENCE
    owner_contact: str = ""
    effective_from: date | None = None
    effective_to: date | None = None
    #: How many FAQ this document must account for after the gate runs.
    expect_published_faq: int = 0


@dataclass(frozen=True)
class ExampleSpec:
    """One tenant-wide kNN example for the Intent Gateway corpus."""

    label: str
    text: str
    source_ref: str


@dataclass(frozen=True)
class KbPack:
    """A parsed pack. Pure data — assertable without a database."""

    pack_id: str
    tenant_id: str
    scopes: tuple[ScopeSpec, ...]
    documents: tuple[DocSpec, ...]
    intent_examples: tuple[ExampleSpec, ...] = ()
    notes: str = ""

    @property
    def example_labels(self) -> tuple[str, ...]:
        return tuple(sorted({e.label for e in self.intent_examples}))

    @property
    def example_source_refs(self) -> tuple[str, ...]:
        return tuple(sorted({e.source_ref for e in self.intent_examples}))

    def examples_for(self, label: str) -> tuple[ExampleSpec, ...]:
        return tuple(e for e in self.intent_examples if e.label == label)


def _text(raw: Any, field: str) -> str:
    if not isinstance(raw, str) or not raw.strip():
        raise PackError(f"{field} phải là chuỗi không rỗng, nhận {raw!r}")
    return raw.strip()


def _strs(raw: Any, field: str) -> tuple[str, ...]:
    if raw is None:
        return ()
    if not isinstance(raw, list):
        raise PackError(f"{field} phải là danh sách, nhận {type(raw).__name__}")
    return tuple(_text(item, f"{field}[]") for item in raw)


def _markdown(raw: Any, key: str) -> str:
    """Markdown as a string, or as a list of lines (JSON has no heredoc)."""
    if isinstance(raw, list):
        lines = [item if isinstance(item, str) else "" for item in raw]
        body = "\n".join(lines)
    elif isinstance(raw, str):
        body = raw
    else:
        raise PackError(f"document {key}: 'markdown' phải là chuỗi hoặc danh sách dòng")
    if not body.strip():
        raise PackError(f"document {key}: 'markdown' rỗng")
    return body


def _as_date(raw: Any, field: str) -> date | None:
    if raw in (None, ""):
        return None
    try:
        return date.fromisoformat(str(raw))
    except ValueError as exc:
        raise PackError(f"{field} không phải ngày ISO (YYYY-MM-DD): {raw!r}") from exc


def _audience(raw: Any, key: str) -> tuple[dict[str, Any], ...]:
    from .doc_ingest import normalize_audience

    if raw is None:
        return TENANT_WIDE_AUDIENCE
    if not isinstance(raw, list):
        raise PackError(f"document {key}: 'audience' phải là danh sách")
    try:
        pairs = normalize_audience(raw)
    except ValueError as exc:
        raise PackError(f"document {key}: audience không hợp lệ — {exc}") from exc
    return tuple({"kind": kind, "value": value} if value else {"kind": kind}
                 for kind, value in pairs)


def parse_pack(data: dict[str, Any]) -> KbPack:
    """Validate one decoded pack document. Every cross-reference is checked."""
    if not isinstance(data, dict):
        raise PackError(f"pack phải là object, nhận {type(data).__name__}")
    scopes = tuple(
        ScopeSpec(
            key=_text(row.get("key"), "scope.key"),
            business_unit=_text(row.get("business_unit"), "scope.business_unit"),
            label=_text(row.get("label"), "scope.label"),
            aliases=_strs(row.get("aliases"), "scope.aliases"),
            departments=_strs(row.get("source_department_codes"),
                              "scope.source_department_codes"),
        )
        for row in (data.get("scopes") or [])
    )
    if not scopes:
        raise PackError("pack phải khai ít nhất một 'scopes[]' (R-17: nội dung "
                        "không có phạm vi áp dụng thì không được phục vụ)")
    documents = tuple(
        DocSpec(
            key=_text(row.get("key"), "document.key"),
            title=_text(row.get("title"), "document.title"),
            markdown=_markdown(row.get("markdown"), str(row.get("key"))),
            scopes=_strs(row.get("scopes"), "document.scopes"),
            doc_code=str(row.get("doc_code") or "").strip(),
            collection=str(row.get("collection") or DEFAULT_COLLECTION).strip(),
            audience=_audience(row.get("audience"), str(row.get("key"))),
            owner_contact=str(row.get("owner_contact") or "").strip(),
            effective_from=_as_date(row.get("effective_from"),
                                    "document.effective_from"),
            effective_to=_as_date(row.get("effective_to"), "document.effective_to"),
            expect_published_faq=int(row.get("expect_published_faq") or 0),
        )
        for row in (data.get("documents") or [])
    )
    if not documents:
        raise PackError("pack phải khai ít nhất một 'documents[]'")
    examples = tuple(
        ExampleSpec(
            label=_text(row.get("label"), "intent_example.label"),
            text=_text(row.get("text"), "intent_example.text"),
            source_ref=_text(row.get("source_ref"), "intent_example.source_ref"),
        )
        for row in (data.get("intent_examples") or [])
    )
    pack = KbPack(
        pack_id=_text(data.get("pack_id"), "pack_id"),
        tenant_id=_text(data.get("tenant_id"), "tenant_id"),
        scopes=scopes, documents=documents, intent_examples=examples,
        notes=str(data.get("notes") or ""),
    )
    _validate(pack)
    return pack


def _validate(pack: KbPack) -> None:
    """Fail loud on a dangling key, a duplicate, or an invalid intent label."""
    from services.runtime.intent.labels import is_valid_label

    scope_keys = {s.key for s in pack.scopes}
    if len(scope_keys) != len(pack.scopes):
        raise PackError("scopes[].key bị trùng")
    if len({s.business_unit for s in pack.scopes}) != len(pack.scopes):
        raise PackError("scopes[].business_unit bị trùng (khoá duy nhất của kb_scope)")
    doc_keys = {d.key for d in pack.documents}
    if len(doc_keys) != len(pack.documents):
        raise PackError("documents[].key bị trùng")
    for doc in pack.documents:
        if not doc.scopes:
            raise PackError(f"document {doc.key}: thiếu 'scopes' (R-17)")
        unknown = sorted(set(doc.scopes) - scope_keys)
        if unknown:
            raise PackError(f"document {doc.key}: scope không tồn tại {unknown}")
        if (doc.effective_from and doc.effective_to
                and doc.effective_to < doc.effective_from):
            raise PackError(f"document {doc.key}: effective_to < effective_from")
    seen: set[tuple[str, str]] = set()
    for example in pack.intent_examples:
        if not is_valid_label(example.label):
            raise PackError(
                f"intent_example.label không đúng văn phạm nhãn: {example.label!r}")
        pair = (example.label, example.text.casefold())
        if pair in seen:
            raise PackError(f"intent_example trùng: {example.label} / {example.text!r}")
        seen.add(pair)


def load_pack(path: Path | str) -> KbPack:
    """Read + validate a pack file."""
    file = Path(path)
    if not file.is_file():
        raise PackError(f"không thấy pack: {file}")
    try:
        data = json.loads(file.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise PackError(f"{file.name}: JSON không hợp lệ — {exc}") from exc
    return parse_pack(data)


# ── dry run ──────────────────────────────────────────────────────────────────


def plan_pack(pack: KbPack, *, tenant_id: str | None = None) -> dict[str, Any]:
    """What :func:`seed_kb_pack` WOULD do. Pure: no DB, no model, no clock."""
    from . import faq_gen
    from .structure import split_sections

    tenant = tenant_id or pack.tenant_id
    documents: list[dict[str, Any]] = []
    for doc in pack.documents:
        sections = split_sections(doc.markdown)
        curated = [s for s in sections if faq_gen.qa_row_proposal(s) is not None]
        documents.append({
            "key": doc.key, "title": doc.title, "collection": doc.collection,
            "doc_code": doc.doc_code, "scopes": list(doc.scopes),
            "sections": len(sections), "curated_qa_sections": len(curated),
            "section_paths": [s.section_path for s in sections],
            "expect_published_faq": doc.expect_published_faq,
            "audience": [dict(a) for a in doc.audience],
        })
    return {
        "pack_id": pack.pack_id, "tenant_id": tenant,
        "scopes": [{"key": s.key, "business_unit": s.business_unit,
                    "label": s.label} for s in pack.scopes],
        "documents": documents,
        "intent_examples": {label: len(pack.examples_for(label))
                            for label in pack.example_labels},
        "intent_example_source_refs": list(pack.example_source_refs),
    }


# ── seeding ──────────────────────────────────────────────────────────────────


def ensure_scopes(conn: Any, pack: KbPack, *,
                  tenant_id: str | None = None) -> dict[str, int]:
    """Upsert every ``kb_scope`` of the pack; returns ``{scope key: id}``."""
    tenant = tenant_id or pack.tenant_id
    out: dict[str, int] = {}
    with conn.cursor() as cur:
        for spec in pack.scopes:
            cur.execute(_SCOPE_UPSERT_SQL, {
                "tenant": tenant, "bu": spec.business_unit, "label": spec.label,
                "aliases": list(spec.aliases),
                "departments": list(spec.departments),
            })
            out[spec.key] = int(cur.fetchone()["id"])
    conn.commit()
    return out


def _publish_curated_faq(conn: Any, tenant_id: str, document_id: int, *,
                         actor: str) -> Any:
    """Run the R-24 publish gate over the document's curated Q&A rows only.

    Mirrors ``activities/kb_derive``: load the stored (already redacted) content,
    keep the sections whose hash still matches, propose, gate, commit. The only
    difference is the filter to Q&A rows, which is what removes the model.
    """
    from . import approval_seed, faq_gen, faq_publish
    from .faq_gate import load_document, load_sections
    from .structure import split_sections

    doc = load_document(conn, tenant_id, document_id)
    if doc is None:
        raise PackError(
            f"document {document_id} không thuộc tenant {tenant_id!r} — "
            "không thể xuất bản FAQ")
    content = str(doc.get("content") or "")
    eligible = load_sections(conn, tenant_id, document_id, content)
    curated = [section for section in split_sections(content)
               if int(section.ord) in eligible
               and faq_gen.qa_row_proposal(section) is not None]
    proposals = faq_gen.propose_for_sections(curated, tenant_id=tenant_id)
    report = faq_publish.publish_derived(conn, tenant_id, document_id, proposals,
                                         actor=actor)
    conn.commit()  # gated rows persist as candidate even if the release below refuses
    approval_seed.release_through_chain(conn, tenant_id, document_id, [
        *report.published_faq_ids, *report.duplicate_faq_ids], actor=actor)
    conn.commit()
    return report


def seed_kb_pack(conn: Any, pack: KbPack, *, tenant_id: str | None = None,
                 actor: str = "seed_kb_pack") -> dict[str, Any]:
    """Materialise ``pack`` into ``conn``. Idempotent; caller needs no commit.

    Returns ``{pack_id, tenant_id, scope_ids, documents: [...], intent_examples}``
    where each document carries ``{key, document_id, status, chunk_count,
    section_count, published_faq, duplicate_faq}``.
    """
    from .doc_dates import extract_doc_date
    from .ingest import KnowledgeIngestor
    from .supersede import apply_date_supersede, store_doc_date

    tenant = tenant_id or pack.tenant_id
    scope_ids = ensure_scopes(conn, pack, tenant_id=tenant)
    out: list[dict[str, Any]] = []
    for doc in pack.documents:
        result = KnowledgeIngestor(conn, tenant).ingest_document(
            collection_name=doc.collection, markdown=doc.markdown, title=doc.title,
            scope_ids=[scope_ids[key] for key in doc.scopes],
            audience=[dict(entry) for entry in doc.audience],
            doc_code=doc.doc_code or None,
            effective_from=doc.effective_from, effective_to=doc.effective_to,
            owner_contact=doc.owner_contact or None,
            source_type="seed", metadata={"pack_id": pack.pack_id,
                                          "pack_document": doc.key},
        )
        document_id = result.get("document_id")
        if not document_id:
            # ``ingest_document`` only returns no id when it refused to write at
            # all; that is a pack/schema fault, not a normal outcome.
            raise PackError(
                f"document {doc.key}: ingest không trả document_id ({result})")
        document_id = int(document_id)
        # Same order as ``activities/kb_ingest``: date first, then version ordering.
        store_doc_date(conn, document_id, extract_doc_date(doc.markdown))
        apply_date_supersede(conn, tenant, document_id)
        conn.commit()

        report = _publish_curated_faq(conn, tenant, document_id, actor=actor)
        published = len(report.published_faq_ids)
        duplicate = len(report.duplicate_faq_ids)
        if published + duplicate < doc.expect_published_faq:
            raise PackError(
                f"document {doc.key}: cổng xuất bản chỉ ghi nhận "
                f"{published} mới + {duplicate} đã có FAQ, pack cần "
                f"{doc.expect_published_faq} (lý do bỏ qua: "
                f"{report.skipped_reason or 'không có'}; bị từ chối: "
                f"{len(report.rejected_faq_ids)})")
        out.append({
            "key": doc.key, "document_id": document_id,
            "status": str(result.get("status") or ""),
            "skipped": bool(result.get("skipped")),
            "chunk_count": int(result.get("chunk_count") or 0),
            "section_count": int(result.get("section_count") or 0),
            "published_faq": published, "duplicate_faq": duplicate,
            "rejected_faq": len(report.rejected_faq_ids),
        })
        logger.info("kb pack %s: document %s → %s", pack.pack_id, doc.key, out[-1])
    examples = seed_intent_examples(conn, pack, tenant_id=tenant)
    return {"pack_id": pack.pack_id, "tenant_id": tenant, "scope_ids": scope_ids,
            "documents": out, "intent_examples": examples}


def seed_intent_examples(
    conn: Any, pack: KbPack, *, tenant_id: str | None = None,
    embed: Callable[[str], Sequence[float]] | None = None,
) -> dict[str, int]:
    """Upsert the pack's kNN examples tenant-wide; returns ``{label: count}``.

    Writes through ``intent.events.upsert_example`` — the ONE writer of
    ``intent_example`` (``knowledge/intent_seed.py`` still targets the v2 table
    ``kb_intent_example`` and must not be used for v3). The embedder defaults to
    ``intent.router.embed``, i.e. the same model+prefix the gateway embeds a turn
    with; a different one would make cosine meaningless (§6.4).
    """
    from services.runtime.intent import events, router

    tenant = tenant_id or pack.tenant_id
    embed_fn = embed or router.embed
    counts: dict[str, int] = {}
    for spec in pack.intent_examples:
        events.upsert_example(
            conn, tenant_id=tenant, label=spec.label, text=spec.text,
            embedding=list(embed_fn(spec.text)), origin=ORIGIN_SEED,
            owner_sub=None, source_ref=spec.source_ref)
        counts[spec.label] = counts.get(spec.label, 0) + 1
    if counts:
        logger.info("kb pack %s: seeded intent examples %s", pack.pack_id, counts)
    return counts


def delete_intent_examples(conn: Any, *, tenant_id: str,
                           source_refs: Sequence[str]) -> int:
    """Undo :func:`seed_intent_examples` with ONE statement. Returns rows removed."""
    refs = [str(ref) for ref in source_refs if str(ref).strip()]
    if not refs:
        return 0
    with conn.cursor() as cur:
        cur.execute(DELETE_EXAMPLES_SQL,
                    {"tenant": tenant_id, "origin": ORIGIN_SEED, "refs": refs})
        removed = cur.rowcount
    conn.commit()
    return int(removed)


__all__ = [
    "DEFAULT_COLLECTION", "DELETE_EXAMPLES_SQL", "ORIGIN_SEED", "PACK_DIR",
    "TENANT_WIDE_AUDIENCE", "DocSpec", "ExampleSpec", "KbPack", "PackError",
    "ScopeSpec", "delete_intent_examples", "ensure_scopes", "load_pack",
    "parse_pack", "plan_pack", "seed_intent_examples", "seed_kb_pack",
]
