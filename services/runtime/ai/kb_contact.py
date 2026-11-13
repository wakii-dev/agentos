"""Who the employee should contact — resolved from DATA, by an EXPLICIT basis (R-14).

**The defect this module exists to remove.** The contact used to be picked by
``kb_answer_store.owner_contact_for`` with the rule *"lowest document id wins"*, and
**5 of its 6 call sites handed it the whole retrieved HIT POOL** rather than what the
answer actually cited (spec §Context 5). Both halves are wrong and they compound:

* a hit pool is a RETRIEVAL artefact — it holds passages the answer never used, so a
  finance answer could be signed off with the HR contact purely because an HR
  document happened to sit in the pool;
* "lowest document id" is the INGEST ORDER of the corpus. It is deterministic, which
  is what made it look safe, and it is also meaningless: it answers "which document
  was uploaded first", never "whose subject is this".

Nothing in the result said which of the two had happened, so a wrong department was
indistinguishable from a right one — silent-wrong, and the expensive kind: an employee
who calls the wrong department on a payroll question loses a day and trusts the
assistant less for having been confident about it.

**The rule now.** Every contact carries the BASIS it came from, resolved in ONE
query, in a fixed order of specificity, and **no basis may be an un-cited passage**:

====================  ======================================================
basis                 where the value comes from
====================  ======================================================
``document``          the first CITED source document that declares an
                      ``owner_contact`` — the "first citation wins" rule
                      :func:`kb_turn_outcome.dimensions` already uses, because
                      the leading passage is what the answer is built on
``category``          the business category of the FIRST cited document
                      (``kb_document.category_id``) → ``kb_category``'s
                      ``owner_contact``; the tenant's OWN row for that slug
                      outranks the shared seed row
``tenant_default``    the ``other`` ("Khác") category of this tenant — the
                      declared GENERAL contact, shown with the explicit
                      :data:`services.runtime.ai.kb_persona_copy.GENERIC_CONTACT_NOTE`
                      so it never passes for a department's own contact
``none``              nothing is declared ⇒ no contact line at all. The reply
                      stays silent rather than BORROWING some unit's address
``unavailable``       the lookup itself failed (e.g. the R-14 columns are not
                      migrated yet) ⇒ degrade, never cost a delivered answer
====================  ======================================================

Every basis is ``kb_collection``/``kb_category`` **tenant-scoped in SQL**, so a forged
document id and a neighbouring tenant's category can never leak a contact, and the
label makes the distribution observable: ``agentos_kb_contact_basis_total{basis}``
rising on ``tenant_default`` is the signal that the DATA work (filing documents under
a category, giving the category an owner — OQ-13) has not happened yet, not that the
code is broken.

**Why there is no ``hits`` parameter and no ``category_id`` parameter.** Both would
re-open the door this module closes. ``hits`` is the un-cited pool. A caller-supplied
``category_id`` could only come from a GUESS on the refusal paths (nothing is cited
there), and R-14 is explicit that the category must not be inferred: not from
``kb_answer_router.route_intent`` (that returns an INTENT, not a business category)
and not from a new classifier (deferred, OQ-20). A refusal with nothing cited is
therefore *supposed* to land on ``tenant_default`` — "chung" is honest, a department
picked by accident is not.
"""
from __future__ import annotations

import logging
from typing import Any, Sequence

from . import metrics as _ai_metrics

logger = logging.getLogger("agentos.runtime.ai.kb_contact")

#: The contact came from a CITED source document's own ``owner_contact``.
BASIS_DOCUMENT = "document"
#: … from the business category of the first cited document.
BASIS_CATEGORY = "category"
#: … from the tenant's general (``other``) category — shown with the explicit note.
BASIS_TENANT_DEFAULT = "tenant_default"
#: Nothing is declared anywhere ⇒ no contact line (never a borrowed one).
BASIS_NONE = "none"
#: The lookup failed (unmigrated column, dead connection). Observable, never fatal.
BASIS_UNAVAILABLE = "unavailable"

#: Declared in resolution order; also the metric's label vocabulary.
BASES: tuple[str, ...] = (BASIS_DOCUMENT, BASIS_CATEGORY, BASIS_TENANT_DEFAULT,
                          BASIS_NONE, BASIS_UNAVAILABLE)

#: ``kb_category.slug`` holding the tenant's GENERAL contact. One of the ten shared
#: seed rows (``migrations.kb_feedback_wave.SEED_CATEGORIES`` — "Khác", ord 100), so
#: the generic leg is DATA an admin owns, not a constant in code. A tenant that wants
#: its own general contact overrides that slug, exactly as it overrides a label.
TENANT_DEFAULT_SLUG = "other"

CONTACT_BASIS = _ai_metrics.KB_CONTACT_BASIS  # declared once in ai/metrics.py (T-3)


class Contact(str):
    """The contact to show, carrying the BASIS it was resolved from.

    **A ``str`` subclass on purpose.** The ``done`` frame's ``contact`` key is a
    PINNED string (R-14 explicitly does not change that boundary — the FE renders
    ``contactPrefix + contact``), and every frame function in the cascade already
    threads ``contact: str``. Subclassing means the basis rides along the channel
    that already exists: no second argument at five call sites, no way for a tier to
    pass the value and forget the provenance, and every existing consumer
    (``copy.contact_line``, ``emit_done``, the ``kb_message`` write, JSON
    serialisation) keeps working unchanged because this IS a string.

    ``Contact("", basis)`` is falsy exactly like ``""``, so a reply with no contact
    renders no contact line — today's behaviour, unchanged.

    One footgun worth naming: do NOT unpack it (``value, basis = contact`` would
    iterate CHARACTERS). Read :attr:`value` and :attr:`basis`.
    """

    __slots__ = ("basis",)

    def __new__(cls, value: str = "", basis: str = BASIS_NONE) -> "Contact":
        self = super().__new__(cls, value or "")
        self.basis = basis
        return self

    @property
    def value(self) -> str:
        """The contact text, as a plain ``str`` (the spec's ``Contact.value``)."""
        return str(self)

    @property
    def is_generic(self) -> bool:
        """Is this the tenant's general contact rather than a subject owner's?"""
        return self.basis == BASIS_TENANT_DEFAULT

    def __repr__(self) -> str:
        return f"Contact({str(self)!r}, basis={self.basis!r})"


#: ONE statement for the whole cascade: each branch is a basis, ``rank`` is the order
#: of specificity, and the outer ``LIMIT 1`` picks the most specific one that actually
#: resolved. One round trip (a refusal pays for one query, not three), and the order
#: cannot be accidentally re-sequenced by an edit in Python.
#:
#: ``cited`` is the tenant-visible subset of the caller's ids, keeping the CALLER's
#: order through ``WITH ORDINALITY`` — that order is the citation order, which is what
#: replaces "lowest document id". A document this tenant cannot see drops out here, so
#: it can neither supply a contact nor become the leading document.
_RESOLVE_SQL = """
WITH cited AS (
    SELECT c.document_id, c.pos
      FROM unnest(%(ids)s::bigint[]) WITH ORDINALITY AS c(document_id, pos)
      JOIN kb_document d ON d.id = c.document_id
      JOIN kb_collection col ON col.id = d.collection_id
     WHERE col.tenant_id = %(tenant)s
), lead_doc AS (
    SELECT document_id FROM cited ORDER BY pos LIMIT 1
)
(
    SELECT 1 AS rank, 'document' AS basis, btrim(d.owner_contact) AS value
      FROM cited c
      JOIN kb_document d ON d.id = c.document_id
     WHERE btrim(coalesce(d.owner_contact, '')) <> ''
     ORDER BY c.pos
     LIMIT 1
) UNION ALL (
    SELECT 2, 'category', btrim(cat.owner_contact)
      FROM lead_doc l
      JOIN kb_document d ON d.id = l.document_id
      JOIN kb_category own ON own.id = d.category_id
      JOIN kb_category cat ON cat.slug = own.slug
     WHERE (cat.tenant_id = %(tenant)s OR cat.tenant_id IS NULL)
       AND cat.status = 'active'
       AND btrim(coalesce(cat.owner_contact, '')) <> ''
     ORDER BY (cat.tenant_id IS NULL), cat.id
     LIMIT 1
) UNION ALL (
    SELECT 3, 'tenant_default', btrim(cat.owner_contact)
      FROM kb_category cat
     WHERE cat.slug = %(fallback)s
       AND (cat.tenant_id = %(tenant)s OR cat.tenant_id IS NULL)
       AND cat.status = 'active'
       AND btrim(coalesce(cat.owner_contact, '')) <> ''
     ORDER BY (cat.tenant_id IS NULL), cat.id
     LIMIT 1
)
ORDER BY rank
LIMIT 1
"""


def document_ids(citations: Sequence[Any] | None) -> list[int]:
    """The cited document ids, **in citation order**, de-duplicated.

    Accepts the citation dicts the cascade already carries
    (:func:`kb_answer_frames.citation_from_hit` / ``…_from_faq``, both of which have
    a ``document_id``) and bare ids, so a caller that only has ids does not have to
    build throw-away dicts. Order is preserved because order IS the rule; the first
    occurrence of a repeated document keeps its position.
    """
    found: list[int] = []
    seen: set[int] = set()
    for item in citations or ():
        raw = item.get("document_id") if isinstance(item, dict) else item
        if raw is None:
            continue
        try:
            value = int(raw)
        except (TypeError, ValueError):
            continue
        if value not in seen:
            seen.add(value)
            found.append(value)
    return found


def resolve_contact(
    conn: Any, tenant_id: str, *, citations: Sequence[Any] | None = (),
) -> Contact:
    """The contact to show, plus the BASIS it was resolved from (R-14).

    ``citations`` is what the answer CITED — never the retrieved pool. A refusal
    cites nothing, so it legitimately resolves to ``tenant_default`` (or ``none``):
    that is the honest answer, and the metric makes how often it happens visible.

    Degrades rather than raising: a lookup failure returns
    ``Contact("", "unavailable")`` and logs at WARNING. The contact is a HINT appended
    to a reply that is already composed (or already refused), so failing the turn over
    it would discard delivered work — the same trade
    :func:`kb_turn_outcome.dimensions` makes for the statistics dimensions. A
    non-zero ``unavailable`` on the metric is the alarm.
    """
    params = {"ids": document_ids(citations), "tenant": tenant_id,
              "fallback": TENANT_DEFAULT_SLUG}
    try:
        with conn.cursor() as cur:
            cur.execute(_RESOLVE_SQL, params)
            row = cur.fetchone()
    except Exception as exc:  # noqa: BLE001 — a contact hint must not cost the answer
        logger.warning("kb contact unresolved (tenant=%s): %s", tenant_id, exc)
        return _counted(Contact("", BASIS_UNAVAILABLE))
    if not row:
        return _counted(Contact("", BASIS_NONE))
    value = str(_field(row, "value", 2) or "").strip()
    basis = str(_field(row, "basis", 1) or BASIS_NONE)
    if not value:
        return _counted(Contact("", BASIS_NONE))
    return _counted(Contact(value, basis))


def note_for(contact: Any) -> str:
    """The sentence appended to a reply whose contact is the GENERAL one, else ``""``.

    Reads the basis off the :class:`Contact` itself, so a caller cannot show a
    fallback address while silently dropping the caveat; a plain ``str`` (or ``""``)
    carries no basis and gets no note, which keeps every pre-R-14 caller correct.

    Lives here because the BASIS decides it, but the words belong to the persona
    (:data:`kb_persona_copy.GENERIC_CONTACT_NOTE`) — one owner for the voice. Only the
    ``tenant_default`` basis gets it: ``document``/``category`` need no caveat, and
    ``none``/``unavailable`` show no contact at all, so a note promising "the general
    contact" would be describing something that is not on screen.
    """
    if not contact or getattr(contact, "basis", "") != BASIS_TENANT_DEFAULT:
        return ""
    from .kb_persona_copy import GENERIC_CONTACT_NOTE

    return GENERIC_CONTACT_NOTE


def _counted(contact: Contact) -> Contact:
    CONTACT_BASIS.labels(basis=contact.basis).inc()
    return contact


def _field(row: Any, name: str, index: int) -> Any:
    """One value out of a ``dict_row`` OR a tuple row — ``migrate.py`` (the deploy
    gate) uses psycopg's DEFAULT tuple factory while every app path uses ``dict_row``,
    the same split :func:`kb_governance_wave3._cursor` handles."""
    if isinstance(row, dict):
        return row.get(name)
    return row[index]


__all__ = [
    "BASES", "BASIS_CATEGORY", "BASIS_DOCUMENT", "BASIS_NONE",
    "BASIS_TENANT_DEFAULT", "BASIS_UNAVAILABLE", "CONTACT_BASIS", "Contact",
    "TENANT_DEFAULT_SLUG", "document_ids", "note_for", "resolve_contact",
]
