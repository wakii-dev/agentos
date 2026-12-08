"""The read-only half of adding an FAQ by hand — shared by the single add and the import.

Split out of :mod:`services.api._kb_faq_db` (§6.2 size budget) when the Excel import
(spec kb-faq-excel-import R-4…R-6) needed the SAME checks without the write. There is
ONE rule set; the two doors differ only in what they do with its verdict:

* :func:`prepare_document` — the DOCUMENT-level checks, run once per request: the
  document is open for FAQ (BR-18), has an applicability scope, the caller holds a level
  in its department (D-5), the chain resolves, a platform admin is read-only (D-15) and
  where a new FAQ enters the chain. Returns a :class:`ManualContext`.
* :func:`prepare_manual` — the ROW-level checks: text present, section, the grounding
  verdict (D-10), the backlog link, an exact duplicate. A pure read; returns a
  :class:`ManualPlan`. ``create_manual`` writes it, the import previews it.
* :func:`resolve_section_path` — a human-typed section path ("Điều 4 › Khoản 1") to
  one ``kb_section`` row. Pure (no DB), so it is unit-testable on its own.

``hold_for_review`` (the import): the FAQ always waits (Chờ duyệt) — at the first stage
after the creator's level, or at the FINAL stage when the creator already holds it; a
tenant with NO chain gets a ``candidate`` without a stage (the historical no-chain
queue). It is never published, and a gate override is refused.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Sequence

from services.runtime.knowledge import faq_approval, faq_gate as gate, faq_store
from services.runtime.knowledge import department_access as access

NO_SOURCE_VI = ("Không tìm thấy văn bản nguồn của FAQ này — không thể kiểm chứng số/ngày "
                "trong đáp án, nên không lưu được. Hãy gắn lại văn bản nguồn.")
DEFAULT_REVISION_NOTE = "tạo thủ công"
#: A path separator in what a person types: ``›`` (what the screen shows), ``>``, ``/``.
_PATH_SEPARATORS = ("›", ">", "/")


@dataclass
class ManualContext:
    """What is true of the DOCUMENT for every FAQ added to it in one request."""

    tenant_id: str
    document_id: int
    document: dict[str, Any]
    scopes: list[int]
    chain: tuple[Any, ...]
    scoped: tuple[str, ...]
    #: Where a new FAQ enters the chain (``None`` = past the final stage / no chain).
    entry: Any
    #: Goes straight to Đã duyệt (never with ``hold_for_review``).
    published: bool
    hold_for_review: bool = False
    _sections: dict[int, dict[str, Any]] | None = field(default=None, repr=False)

    def sections(self, conn: Any) -> dict[int, dict[str, Any]]:
        """``{ord: section}`` of the document, loaded once per context."""
        if self._sections is None:
            self._sections = gate.load_sections(
                conn, self.tenant_id, self.document_id,
                str(self.document.get("content") or ""))
        return self._sections


@dataclass
class ManualPlan:
    """The verdict of :func:`prepare_manual` — everything ``create_manual`` writes."""

    ctx: ManualContext
    question: str
    answer: str
    paraphrases: Sequence[str]
    section: dict[str, Any] | None
    #: The grounding gate's verdict on the answer (D-10); refused ⇒ ``not verdict.ok``.
    verdict: gate.GateOutcome
    backlog_id: int | None
    #: The FAQ this question repeats (same question, same document / section), if any.
    exact: dict[str, Any] | None

    @property
    def section_id(self) -> int | None:
        return int(self.section["id"]) if self.section else None


def _document_lifecycle(conn: Any, tenant_id: str, document_id: int) -> dict[str, Any]:
    with conn.cursor() as cur:
        cur.execute("SELECT d.status, d.lifecycle_status, d.category_id FROM kb_document d "
                    "JOIN kb_collection c ON c.id = d.collection_id "
                    "WHERE d.id = %s AND c.tenant_id = %s", (int(document_id), tenant_id))
        row = cur.fetchone()
    if row is None:
        raise ValueError(f"Không tìm thấy văn bản nguồn #{document_id} trong tenant này.")
    return dict(row)


def _assert_document_open_for_add(doc: dict[str, Any], document_id: int) -> None:
    """BR-18 — the ONE rule ``doc_actions`` also asks for the ``add_faq`` button."""
    from services.runtime.knowledge.doc_actions import rule_add_faq

    rule_add_faq(doc, document_id)


def _document_scopes(conn: Any, tenant_id: str, document_id: int) -> list[int]:
    doc = gate.load_document(conn, tenant_id, int(document_id))
    if doc is None:
        raise ValueError(f"Không tìm thấy văn bản nguồn #{document_id} trong tenant này.")
    scopes = sorted({int(s) for s in (doc.get("scope_ids") or [])})
    if not scopes:
        raise ValueError(
            f"Văn bản nguồn #{document_id} chưa khai phạm vi áp dụng — FAQ sinh ra từ "
            "nó sẽ không được trả lời. Hãy khai phạm vi cho văn bản trước.")
    return scopes


def _section_for(conn: Any, tenant_id: str, document_id: int, section_id: int | None,
                 sections: dict[int, dict[str, Any]] | None = None) -> dict[str, Any] | None:
    if not section_id:
        return None
    if sections is None:
        doc = gate.load_document(conn, tenant_id, int(document_id))
        sections = gate.load_sections(conn, tenant_id, int(document_id),
                                      str((doc or {}).get("content") or ""))
    for section in sections.values():
        if int(section["id"]) == int(section_id):
            return section
    raise ValueError(f"Không tìm thấy mục #{section_id} trong văn bản #{document_id}.")


def open_document(conn: Any, tenant_id: str, document_id: int) -> list[int]:
    """Document is open for FAQ (409 ``DOCUMENT_NOT_ELIGIBLE``) and has a scope (422);
    returns its applicability scope ids."""
    _assert_document_open_for_add(_document_lifecycle(conn, tenant_id, document_id),
                                  document_id)
    return _document_scopes(conn, tenant_id, document_id)


def build_context(conn: Any, tenant_id: str, document_id: int, scopes: list[int], *,
                  actor: str, roles: Sequence[str], hold_for_review: bool = False,
                  override_reason: str = "") -> ManualContext:
    """Department level (D-5), chain, admin read-only (D-15), entry stage, override rule."""
    doc = gate.load_document(conn, tenant_id, int(document_id)) or {}
    category_id = faq_approval.category_of_document(conn, document_id)
    scoped = access.scope_roles(conn, tenant_id, actor=actor, roles=roles,
                                department=access.owner_department(conn, tenant_id,
                                                                   category_id))
    chain = faq_approval.resolve_chain(conn, tenant_id, category_id=category_id).require()
    if chain and faq_approval.refusal_code(chain, scoped) == faq_approval.CODE_ADMIN_READ_ONLY:
        raise faq_approval.refusal_error(chain, chain[0], scoped)
    entry = faq_approval.entry_after_creator(chain, scoped)
    if hold_for_review:
        if override_reason:
            raise ValueError("FAQ nhập từ tệp luôn chờ duyệt — không vượt cổng bám văn bản "
                             "khi nhập.")
        # Past the creator's level ⇒ wait at the FINAL stage; no chain ⇒ no stage at all.
        entry = entry or (chain[-1] if chain else None)
        published = False
    else:
        published = entry is None
        if override_reason and not (chain and faq_approval.holds_final(chain, scoped)):
            raise faq_approval.ChainRoleError(
                "Chỉ cấp duyệt cuối được vượt cổng bám văn bản.",
                stage=chain[-1] if chain else None,
                code=faq_approval.CODE_OVERRIDE_FORBIDDEN)
    return ManualContext(tenant_id=tenant_id, document_id=int(document_id), document=doc,
                         scopes=scopes, chain=tuple(chain), scoped=tuple(scoped),
                         entry=entry, published=published, hold_for_review=hold_for_review)


def prepare_document(conn: Any, tenant_id: str, *, document_id: int, actor: str,
                     roles: Sequence[str], hold_for_review: bool = False,
                     override_reason: str = "") -> ManualContext:
    """All the DOCUMENT-level checks of an add, once. Pure read; failures are the ones
    ``faq_errors`` already maps (403 ``ADMIN_READ_ONLY`` / ``FORBIDDEN_DEPARTMENT``,
    409 ``DOCUMENT_NOT_ELIGIBLE`` / ``STAGE_AMBIGUOUS``, 422 ``VALIDATION_ERROR``)."""
    scopes = open_document(conn, tenant_id, document_id)
    return build_context(conn, tenant_id, document_id, scopes, actor=actor, roles=roles,
                         hold_for_review=hold_for_review, override_reason=override_reason)


def grounding(ctx: ManualContext, section: dict[str, Any] | None, answer: str, *,
              sections: dict[int, dict[str, Any]] | None = None) -> gate.GateOutcome:
    """Every number/date of ``answer`` exists in the source (the section WITH the sections
    nested under it — ``Điều 4`` + its ``Khoản``, #2749 — else the whole document) — the
    ONE grounding check (R-28, D-10), the same text ``_kb_faq_db.source_text`` reads."""
    from services.runtime.knowledge import section_tree

    run = (section_tree.nested_run(sections, int(section["id"]))
           if section and sections is not None else None)
    text = (section_tree.run_text(run) if run else str(section["text"]) if section
            else str(ctx.document.get("content") or ""))
    if not text:
        return gate.GateOutcome(False, gate.REASON_SECTION_MISSING, NO_SOURCE_VI)
    return gate.verify_manual_claims(answer, text)


def prepare_manual(
    conn: Any, tenant_id: str, *, question: str, answer: str, document_id: int,
    section_id: int | None, paraphrases: Sequence[str], actor: str,
    roles: Sequence[str] = (), source_unanswered_id: int | None = None,
    override_reason: str = "", hold_for_review: bool = False,
    ctx: ManualContext | None = None, strict: bool = True,
) -> ManualPlan:
    """The ROW-level checks of an add (R-28, R-9 / UC13). Pure read.

    ``ctx`` — the document-level result when the caller already has it (the import runs
    :func:`prepare_document` once for the whole file); without it they run here, in the
    historical order. ``strict`` — a refused grounding gate raises
    ``faq_approval.GateBlocked`` (the single add); the import passes ``False`` and reads
    ``plan.verdict`` instead, to say WHICH line was refused.
    """
    question = " ".join(str(question or "").split())
    answer = str(answer or "").strip()
    if not question or not answer:
        raise ValueError("Câu hỏi và đáp án không được để trống.")
    if ctx is None:
        scopes = open_document(conn, tenant_id, document_id)
        section = _section_for(conn, tenant_id, document_id, section_id)
        ctx = build_context(conn, tenant_id, document_id, scopes, actor=actor, roles=roles,
                            hold_for_review=hold_for_review, override_reason=override_reason)
    else:
        # A context decides publish / entry, so it must be the one THIS add asked for:
        # a non-hold context reused by the import would publish (spec R-5).
        if (ctx.hold_for_review != hold_for_review or int(ctx.document_id) != int(document_id)
                or (override_reason and ctx.hold_for_review)):
            raise RuntimeError("prepare_manual: ctx was built for a different add")
        section = _section_for(conn, tenant_id, document_id, section_id, ctx.sections(conn))
    verdict = grounding(ctx, section, answer, sections=ctx.sections(conn) if section else None)
    if strict and not verdict.ok and not (ctx.published and override_reason):
        raise faq_approval.GateBlocked(verdict)
    backlog_id = (faq_approval.assert_unanswered_exists(conn, tenant_id, source_unanswered_id)
                  if source_unanswered_id else None)
    exact = faq_store.find_existing(
        conn, tenant_id, question=question,
        section_id=int(section["id"]) if section else None, document_id=document_id)
    return ManualPlan(ctx=ctx, question=question, answer=answer, paraphrases=paraphrases,
                      section=section, verdict=verdict, backlog_id=backlog_id, exact=exact)


def duplicate_warnings(row: dict[str, Any], exact: dict[str, Any] | None) -> list[dict[str, Any]]:
    """R-9 / BR-11: a suspected duplicate is SAID, never blocked."""
    found = []
    if exact is not None:
        found.append({"code": "DUPLICATE_QUESTION", "faq_id": int(exact["id"]),
                      "message_vi": f"Câu hỏi trùng với FAQ #{exact['id']} của cùng văn bản."})
    if row.get("near_dup_of"):
        found.append({"code": "NEAR_DUPLICATE", "faq_id": int(row["near_dup_of"]),
                      "message_vi": f"Nghi trùng ý với FAQ #{row['near_dup_of']}: "
                                    f"“{row.get('near_dup_question') or ''}”."})
    return found


# ── section path resolver (pure) ─────────────────────────────────────────────


def fold_path(text: Any) -> tuple[str, ...]:
    """A typed section path as comparable segments: lower case, no diacritics, spaces
    collapsed, ``›`` / ``>`` / ``/`` all separate segments, empty segments dropped."""
    from services.runtime.knowledge.lexical_leg import _ascii_fold

    raw = str(text if text is not None else "")
    for sep in _PATH_SEPARATORS:
        raw = raw.replace(sep, "\n")
    return tuple(seg for seg in (" ".join(_ascii_fold(p).split()) for p in raw.split("\n"))
                 if seg)


def resolve_section_path(path_text: str, sections: Sequence[dict[str, Any]],
                         ) -> tuple[dict[str, Any] | None, str]:
    """``(section, "")`` for the section a typed path names, else ``(None, detail_vi)``.

    Exact path first; otherwise the UNIQUE section whose path ENDS with the typed one
    ("Khoản 1" alone matches only when one section ends so). None / several ⇒ not
    found, and the detail says which, so the author can add a parent segment."""
    wanted = fold_path(path_text)
    if not wanted:
        return None, "Mục nguồn trống."
    folded = [(s, fold_path(s.get("section_path"))) for s in sections]
    exact = [s for s, segs in folded if segs == wanted]
    if len(exact) == 1:
        return exact[0], ""
    suffix = exact or [s for s, segs in folded
                       if len(segs) >= len(wanted) and segs[-len(wanted):] == wanted]
    if len(suffix) == 1:
        return suffix[0], ""
    shown = str(path_text).strip()
    if not suffix:
        return None, f"Không có mục nào của văn bản nguồn khớp “{shown}”."
    names = "; ".join(f"“{s.get('section_path')}”" for s in suffix[:5])
    more = f" (và {len(suffix) - 5} mục khác)" if len(suffix) > 5 else ""
    return None, (f"Có {len(suffix)} mục khớp “{shown}”: {names}{more} — hãy ghi đủ đường "
                  "dẫn để chỉ còn một mục.")


__all__ = [
    "DEFAULT_REVISION_NOTE", "ManualContext", "ManualPlan", "NO_SOURCE_VI", "build_context",
    "duplicate_warnings", "fold_path", "grounding", "open_document", "prepare_document",
    "prepare_manual", "resolve_section_path",
]
