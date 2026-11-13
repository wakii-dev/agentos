"""R-14 (``kb-harness-wave-3`` T-16) — the owner contact is resolved from DATA, by an
EXPLICIT basis, and NEVER from a passage the answer did not cite.

Runs on the per-test PostgreSQL clone (the autouse PG isolation fixture), so the ten
seeded shared categories, the R-14 columns applied by
``migrations.kb_governance_wave3``, the admin write door and the resolver all see ONE
real database. A unit test with a fake cursor could not catch any of the defects
below: all of them are ORDER and TENANT-SCOPE properties of SQL.

What is pinned here (each maps to the spec's red-when-removed table for R-14):

* **the basis is the CITATION, not the corpus' ingest order** — a finance answer
  citing the AF document gets the AF contact even though an HR document with a LOWER
  id sits in the same pool. Restore ``ORDER BY d.id`` and the finance answer is signed
  off by HR, which is the production defect (#37) this task removes.
* **the pool is never a basis** — the five refusal call sites used to hand
  ``owner_contact_for`` the whole retrieved hit pool. Pinned statically (the sources
  must not mention a hit pool near the lookup) and behaviourally (a refusal resolves
  to the general contact even when the pool is full of owned documents).
* **the category owns the contact, the tenant's row outranks the shared one** — how
  one chain's HR desk differs from another's with no new table (OQ-15).
* **an un-owned category falls to the tenant's GENERAL contact and SAYS so** — it
  never borrows a neighbouring department's address, and the reply carries the
  explicit note so "chung" cannot read as "your department".
* **another tenant's contact never leaks** — not through a category, not through a
  forged document id.
* **the migration is idempotent** — two clean applies lift a database that has
  neither column, and the CHECKs refuse a blank where a contact belongs.
* **the metric counts every resolution by basis** — the only way to see that the BU
  data work (OQ-13) has not happened yet.
"""
from __future__ import annotations

import pytest

from services.api import _kb_categories_db as catdb
from services.api._kb_db import kb_connection
from services.runtime.ai import kb_answer_store as store
from services.runtime.ai import kb_contact, kb_persona
from services.runtime.migrations import kb_governance_wave3 as migration

TENANT = "fptshop"
OTHER_TENANT = "long_chau"

#: Two of the ten seeded shared categories (``migrations.kb_feedback_wave``).
AF_SLUG = "finance-accounting"
HR_SLUG = "human-resources"

AF_CONTACT = "ketoan@fptshop.example.vn"
HR_CONTACT = "nhansu@fptshop.example.vn"
GENERAL_CONTACT = "aix@fptshop.example.vn"


# ── fixtures / helpers ───────────────────────────────────────────────────────


@pytest.fixture
def conn():
    with kb_connection() as handle:
        yield handle


def _category_id(conn, slug: str, *, tenant: str = TENANT) -> int:
    """The id a DOCUMENT would be filed under — the most specific visible row, the
    same ordering ``_kb_categories_db.list_categories`` renders."""
    with conn.cursor() as cur:
        cur.execute("SELECT id FROM kb_category WHERE slug = %s "
                    "  AND (tenant_id IS NULL OR tenant_id = %s) "
                    "ORDER BY (tenant_id IS NULL), id LIMIT 1", (slug, tenant))
        row = cur.fetchone()
    assert row is not None, f"the shared category {slug} must be seeded"
    return int(row["id"])


def _shared_category_id(conn, slug: str) -> int:
    with conn.cursor() as cur:
        cur.execute("SELECT id FROM kb_category WHERE slug = %s AND tenant_id IS NULL",
                    (slug,))
        row = cur.fetchone()
    assert row is not None, f"{slug} must exist as a SHARED seed row"
    return int(row["id"])


def _document(conn, *, tenant: str = TENANT, category_id: int | None = None,
              owner_contact: str | None = None, title: str = "Quy định thử R-14",
              collection: str = "r14-contact") -> int:
    """One ``kb_document``. The id is assigned by the sequence, so the ORDER in which
    these are created is exactly the "lowest document id" the old rule used."""
    with conn.cursor() as cur:
        cur.execute("INSERT INTO kb_collection (tenant_id, name) VALUES (%s, %s) "
                    "ON CONFLICT (tenant_id, name) DO UPDATE SET name = EXCLUDED.name "
                    "RETURNING id", (tenant, collection))
        collection_id = int(cur.fetchone()["id"])
        cur.execute(
            "INSERT INTO kb_document (collection_id, title, content, status, "
            "    category_id, owner_contact) "
            "VALUES (%s, %s, 'nội dung', 'ready', %s, %s) RETURNING id",
            (collection_id, title, category_id, owner_contact))
        document_id = int(cur.fetchone()["id"])
    conn.commit()
    return document_id


def _own_category(conn, slug: str, *, tenant: str = TENANT, label: str = "Thử",
                  contact: str | None = None, department: str = "hr") -> int:
    """The tenant's OWN row for ``slug`` — created through the admin door, so what the
    resolver reads is what the screen writes (one path, not two). Every category owns a
    department (R-25 / D-17: required, the DB CHECK refuses a row without one)."""
    row = catdb.create_category(conn, tenant, slug=slug, label=label,
                                owner_contact=contact, owner_department_slug=department)
    return int(row["id"])


#: Group-level desk on a SHARED seed row. The seed rows carry no department (the R-25
#: CHECK is NOT VALID, so old rows are not scanned) but any UPDATE re-checks the row, so
#: the row is given its owner in the same write — as the kb.config holder must (R-25).
_SHARED_CONTACT = ("UPDATE kb_category SET owner_contact = %s, owner_department_slug = "
                   "COALESCE(owner_department_slug, 'hr') WHERE id = %s")


def _set_general(conn, contact: str | None, *, tenant: str = TENANT) -> None:
    """Give (or clear) this tenant's GENERAL contact — the ``other`` category."""
    _own_category(conn, kb_contact.TENANT_DEFAULT_SLUG, tenant=tenant, label="Khác",
                  contact=contact)


def _basis_count(basis: str) -> float:
    return kb_contact.CONTACT_BASIS.labels(basis=basis)._value.get()  # noqa: SLF001


def _citations(*document_ids: int) -> list[dict[str, object]]:
    """Citation dicts in the shape the cascade builds (``citation_from_hit``)."""
    return [{"chunk_id": None, "document_id": d} for d in document_ids]


# ── basis 1: the citation, not the corpus' ingest order ──────────────────────


def test_a_finance_answer_citing_the_af_document_gets_the_af_contact(conn):
    """The headline defect (#37), inverted into a test.

    The HR document is created FIRST, so it holds the LOWER id — the value the old
    "lowest document id wins" rule returned. The answer cites AF first, so the AF
    contact is the right one. **Red when the fix is reverted**: restore
    ``ORDER BY d.id`` in the document basis and this comes back ``HR_CONTACT``.
    """
    hr_doc = _document(conn, category_id=_category_id(conn, HR_SLUG),
                       owner_contact=HR_CONTACT, title="Nội quy nghỉ phép")
    af_doc = _document(conn, category_id=_category_id(conn, AF_SLUG),
                       owner_contact=AF_CONTACT, title="Quy định tạm ứng")
    assert hr_doc < af_doc, "the HR document must hold the lower id for this to bite"

    found = kb_contact.resolve_contact(conn, TENANT,
                                       citations=_citations(af_doc, hr_doc))

    assert found.value == AF_CONTACT
    assert found.basis == kb_contact.BASIS_DOCUMENT
    assert found.value != HR_CONTACT, "the lowest-document-id rule must be gone"


def test_the_old_door_follows_the_same_citation_order(conn):
    """``kb_answer_store.owner_contact_for`` is the door the ANSWERED path still calls
    (``kb_answer_progressive``), and it now delegates to the resolver — so the rule was
    fixed at the GENERIC tier, not per call site. Reverting it to its own
    ``ORDER BY d.id`` SELECT makes this red while every other test here stays green,
    which is precisely the per-case patch R-14 forbids."""
    hr_doc = _document(conn, owner_contact=HR_CONTACT)
    af_doc = _document(conn, owner_contact=AF_CONTACT)
    assert hr_doc < af_doc

    assert store.owner_contact_for(conn, TENANT, [af_doc, hr_doc]) == AF_CONTACT
    assert store.owner_contact_for(conn, TENANT, [hr_doc, af_doc]) == HR_CONTACT


def test_the_first_citation_that_declares_an_owner_wins(conn):
    """A leading document with no declared owner does not make the turn contactless —
    the next CITED document answers. Every candidate is still a cited source of this
    very answer, which is the invariant (not "some document in the pool")."""
    silent = _document(conn, owner_contact=None, title="Phụ lục không có đầu mối")
    owned = _document(conn, owner_contact=AF_CONTACT)

    found = kb_contact.resolve_contact(conn, TENANT,
                                       citations=_citations(silent, owned))
    assert (found.value, found.basis) == (AF_CONTACT, kb_contact.BASIS_DOCUMENT)


def test_a_blank_owner_contact_is_not_a_contact(conn):
    """``''`` and whitespace mean "not declared" — the same thing ``NULL`` means — so a
    document whose owner column was filled with spaces must not win the basis and must
    not render an empty contact line."""
    blank = _document(conn, owner_contact="   ")
    owned = _document(conn, owner_contact=HR_CONTACT)

    found = kb_contact.resolve_contact(conn, TENANT, citations=_citations(blank, owned))
    assert found.value == HR_CONTACT


# ── basis 2: the business category of the leading cited document ─────────────


def test_an_unowned_document_falls_to_its_own_category_contact(conn):
    """The DATA shape R-14 was written for: documents rarely declare an owner, but
    their category can. Long Châu's corpus is the opposite case — every document
    carries the SAME contact — which is why the category layer exists at all."""
    _own_category(conn, AF_SLUG, label="Tài chính – Kế toán", contact=AF_CONTACT,
                  department="finance-accounting")
    doc = _document(conn, category_id=_shared_category_id(conn, AF_SLUG),
                    owner_contact=None)

    found = kb_contact.resolve_contact(conn, TENANT, citations=_citations(doc))

    assert found.value == AF_CONTACT
    assert found.basis == kb_contact.BASIS_CATEGORY


def test_the_tenant_row_outranks_the_shared_row_for_the_same_slug(conn):
    """OQ-15: a chain declares its OWN desk for a shared category by overriding the
    slug. The document still points at the SHARED row (that is what the 118 FPTShop
    documents will do), so resolving by category id alone would read the group-level
    contact forever — the override has a different id."""
    shared = _shared_category_id(conn, HR_SLUG)
    with conn.cursor() as cur:
        cur.execute(_SHARED_CONTACT, ("hr-tap-doan@example.vn", shared))
    conn.commit()
    _own_category(conn, HR_SLUG, label="Nhân sự", contact=HR_CONTACT)

    doc = _document(conn, category_id=shared, owner_contact=None)
    found = kb_contact.resolve_contact(conn, TENANT, citations=_citations(doc))

    assert found.value == HR_CONTACT, "the tenant's own desk wins"
    assert found.basis == kb_contact.BASIS_CATEGORY


def test_the_category_comes_from_the_LEADING_citation_only(conn):
    """"First citation wins" — the rule ``kb_turn_outcome.dimensions`` already uses,
    because the leading passage is what the answer is built on.

    Walking on to a later citation's category would re-introduce the defect in a new
    costume: an answer led by an AF document would be signed off by HR merely because
    HR's category happens to have a contact and AF's does not.
    """
    _own_category(conn, HR_SLUG, label="Nhân sự", contact=HR_CONTACT)
    _set_general(conn, GENERAL_CONTACT)
    af_doc = _document(conn, category_id=_shared_category_id(conn, AF_SLUG))
    hr_doc = _document(conn, category_id=_shared_category_id(conn, HR_SLUG))

    found = kb_contact.resolve_contact(conn, TENANT,
                                       citations=_citations(af_doc, hr_doc))

    assert found.value == GENERAL_CONTACT, "AF has no desk ⇒ general, never HR's"
    assert found.basis == kb_contact.BASIS_TENANT_DEFAULT


def test_an_archived_override_falls_back_to_the_shared_desk(conn):
    """Archiving is the soft delete (there is no DELETE), so an archived override must
    stop supplying a contact — otherwise "we closed that desk" would keep routing
    employees to it."""
    shared = _shared_category_id(conn, AF_SLUG)
    with conn.cursor() as cur:
        cur.execute(_SHARED_CONTACT, ("af-tap-doan@example.vn", shared))
    conn.commit()
    own = _own_category(conn, AF_SLUG, label="Tài chính", contact=AF_CONTACT)
    catdb.update_category(conn, TENANT, own, status="archived")

    doc = _document(conn, category_id=shared)
    found = kb_contact.resolve_contact(conn, TENANT, citations=_citations(doc))
    assert found.value == "af-tap-doan@example.vn"


# ── basis 3 + 4: the general contact, said out loud / nothing at all ─────────


def test_a_refusal_cites_nothing_so_it_lands_on_the_general_contact(conn):
    """The pool is NOT a basis. Three owned documents are retrievable and one even
    declares the HR desk, but the turn cited none of them, so the honest answer is the
    tenant's general contact. **Red when ``hits`` come back**: pass the pool and this
    returns ``HR_CONTACT`` with basis ``document``."""
    _set_general(conn, GENERAL_CONTACT)
    pool = [_document(conn, owner_contact=HR_CONTACT),
            _document(conn, owner_contact=AF_CONTACT),
            _document(conn, owner_contact=None)]
    assert pool, "the pool must exist — it just must not be a basis"

    found = kb_contact.resolve_contact(conn, TENANT)

    assert found.value == GENERAL_CONTACT
    assert found.basis == kb_contact.BASIS_TENANT_DEFAULT
    assert found.is_generic


def test_the_general_contact_is_shown_WITH_an_explicit_note(conn):
    """"Chung" is only honest if the reply says it is "chung". The caveat is the half
    the resolver alone cannot deliver: without it, the fallback address reads as "this
    is the team that owns your question"."""
    _set_general(conn, GENERAL_CONTACT)
    found = kb_contact.resolve_contact(conn, TENANT)

    note = kb_contact.note_for(found)
    assert note == kb_persona.GENERIC_CONTACT_NOTE
    assert note.startswith(" "), "it joins the end of the refusal paragraph"
    assert "chung" in note
    assert "Tím" in note and "anh chị" in note, "persona voice (tone lint rules)"


def test_a_subject_owner_contact_is_shown_WITHOUT_the_note(conn):
    """The caveat must not leak onto a precise answer: a document- or category-owned
    contact IS the subject's desk, and apologising for it would be false."""
    doc = _document(conn, owner_contact=AF_CONTACT)
    found = kb_contact.resolve_contact(conn, TENANT, citations=_citations(doc))

    assert found.basis == kb_contact.BASIS_DOCUMENT
    assert kb_contact.note_for(found) == ""
    assert not found.is_generic


def test_no_declared_contact_anywhere_shows_nothing_rather_than_borrowing(conn):
    """The case the spec calls out: a category with no desk must NOT be given a
    neighbour's. With no general contact either, the reply stays silent — a falsy
    ``Contact`` renders no contact line at all (``kb_answer_prompt.contact_line``)."""
    _set_general(conn, None)
    _own_category(conn, HR_SLUG, label="Nhân sự", contact=HR_CONTACT)
    doc = _document(conn, category_id=_shared_category_id(conn, AF_SLUG))

    found = kb_contact.resolve_contact(conn, TENANT, citations=_citations(doc))

    assert found.value == ""
    assert found.basis == kb_contact.BASIS_NONE
    assert not found, "falsy ⇒ no contact line, no borrowed address"
    assert kb_contact.note_for(found) == "", "nothing on screen ⇒ nothing to caveat"


# ── tenant scope: a contact never crosses a tenant ───────────────────────────


def test_another_tenants_general_contact_never_leaks(conn):
    """``kb_category`` reads are "shared rows + my own"; the neighbour's override is
    neither. With no own desk and no own general row, the answer is silence."""
    _set_general(conn, "aix@longchau.example.vn", tenant=OTHER_TENANT)
    _own_category(conn, AF_SLUG, tenant=OTHER_TENANT, label="Tài chính",
                  contact="ketoan@longchau.example.vn")

    found = kb_contact.resolve_contact(conn, TENANT)
    assert found.value == ""
    assert found.basis == kb_contact.BASIS_NONE


def test_a_forged_document_id_reads_no_contact(conn):
    """The document basis joins ``kb_collection`` so a citation the caller invented —
    or borrowed from a neighbouring tenant — cannot read its owner, and cannot become
    the LEADING document either (it drops out of the visible set entirely)."""
    _set_general(conn, GENERAL_CONTACT)
    foreign = _document(conn, tenant=OTHER_TENANT, owner_contact="ai@longchau.vn",
                        collection="r14-foreign",
                        category_id=_shared_category_id(conn, AF_SLUG))
    mine = _document(conn, owner_contact=None,
                     category_id=_shared_category_id(conn, HR_SLUG))
    _own_category(conn, HR_SLUG, label="Nhân sự", contact=HR_CONTACT)

    found = kb_contact.resolve_contact(conn, TENANT,
                                       citations=_citations(foreign, mine))

    assert found.value == HR_CONTACT, "the foreign citation is invisible, so MINE leads"
    assert found.basis == kb_contact.BASIS_CATEGORY


# ── the five call sites no longer know about the pool ────────────────────────


def _contact_calls(module_name: str) -> list[str]:
    """Every ``kb_contact.resolve_contact(...)`` call in ``module_name``, rendered
    back to source.

    AST, not a line scan: the first version of this guard compared one LINE at a time
    and a re-added pool simply moved to the next line, so the guard passed while the
    defect was back. ``ast.unparse`` renders the WHOLE call however it is wrapped.
    """
    import ast
    from pathlib import Path

    tree = ast.parse((Path(store.__file__).parent / module_name)
                     .read_text(encoding="utf-8"))
    return [ast.unparse(node) for node in ast.walk(tree)
            if isinstance(node, ast.Call)
            and ast.unparse(node.func).endswith("resolve_contact")]


def test_no_refusal_call_site_hands_a_hit_pool_to_the_contact_lookup():
    """Static pin for "**bỏ hẳn tham số hits** khỏi 5 điểm gọi" (R-14).

    Behaviour tests can only prove the resolver is right; this proves the five tiers
    stopped ASKING the wrong question. Red the moment a pool reaches a lookup again —
    including ``citations=[h.get("document_id") for h in hits]`` wrapped onto its own
    line, which is how the pool got there in the first place.
    """
    from pathlib import Path

    sites = {
        # evidence gate · open conflict · clarify — moved with the post-retrieval
        # stages out of kb_answer.py (spec kb-learning-loop T-1)
        "kb_answer_evidence.py": 3,
        "kb_answer_stages.py": 1,   # composer produced no answer
        "kb_answer_frames.py": 1,   # verifier rejected the draft
    }
    for name, expected in sites.items():
        text = (Path(store.__file__).parent / name).read_text(encoding="utf-8")
        assert "owner_contact_for" not in text, f"{name} still uses the old door"
        calls = _contact_calls(name)
        assert len(calls) >= expected, f"{name}: {len(calls)} call(s), want {expected}"
        for call in calls:
            assert "hits" not in call, f"{name}: a pool reached the lookup — {call}"


def test_the_answered_path_keeps_using_the_shared_door():
    """The 6th call site (``kb_answer_progressive``, T-15's file this wave) passes its
    CITATIONS and is deliberately untouched: fixing the rule inside
    ``owner_contact_for`` is what made it correct without a second edit. If it ever
    grows its own ``owner_contact`` read, the two paths can disagree — which is the
    structure R-14 exists to prevent."""
    import re
    from pathlib import Path

    text = (Path(store.__file__).parent / "kb_answer_progressive.py").read_text(
        encoding="utf-8")
    assert "owner_contact_for" in text, "the answered path must keep using the door"
    assert re.search(r"owner_contact(?!_for)", text) is None, \
        "the answered path must not read the column itself"


# ── the metric ───────────────────────────────────────────────────────────────


def test_every_resolution_is_counted_under_its_basis(conn):
    """``agentos_kb_contact_basis_total{basis}`` is how "the BU data work has not
    happened yet" becomes visible instead of being mistaken for a code bug: a corpus
    with no categories filed in shows up as a rising ``tenant_default``."""
    _set_general(conn, GENERAL_CONTACT)
    _own_category(conn, AF_SLUG, label="Tài chính", contact=AF_CONTACT)
    owned = _document(conn, owner_contact=HR_CONTACT)
    by_category = _document(conn, category_id=_shared_category_id(conn, AF_SLUG))

    before = {b: _basis_count(b) for b in kb_contact.BASES}
    kb_contact.resolve_contact(conn, TENANT, citations=_citations(owned))
    kb_contact.resolve_contact(conn, TENANT, citations=_citations(by_category))
    kb_contact.resolve_contact(conn, TENANT)
    after = {b: _basis_count(b) for b in kb_contact.BASES}

    assert after[kb_contact.BASIS_DOCUMENT] - before[kb_contact.BASIS_DOCUMENT] == 1
    assert after[kb_contact.BASIS_CATEGORY] - before[kb_contact.BASIS_CATEGORY] == 1
    assert (after[kb_contact.BASIS_TENANT_DEFAULT]
            - before[kb_contact.BASIS_TENANT_DEFAULT]) == 1


def test_a_failed_lookup_is_counted_and_degrades_instead_of_costing_the_answer():
    """The contact is a HINT appended to a reply that is already composed or already
    refused, so a lookup failure must not fail the turn — but it must not be invisible
    either. ``unavailable`` on the metric is the alarm (an unmigrated column, a dead
    connection)."""
    class _DeadConn:
        def cursor(self):
            raise RuntimeError("connection is closed")

    before = _basis_count(kb_contact.BASIS_UNAVAILABLE)
    found = kb_contact.resolve_contact(_DeadConn(), TENANT)

    assert (found.value, found.basis) == ("", kb_contact.BASIS_UNAVAILABLE)
    assert _basis_count(kb_contact.BASIS_UNAVAILABLE) - before == 1
    assert kb_contact.note_for(found) == ""


# ── the admin write door + the schema ────────────────────────────────────────


def test_the_admin_door_writes_what_the_resolver_reads(conn):
    """Producer → store → reader, traced end to end: the value BU types on the admin
    screen is the value an employee is handed. Two doors for one column is how they
    start to disagree, so the resolver has no write path of its own."""
    created = catdb.create_category(conn, TENANT, slug=AF_SLUG, label="Tài chính",
                                    owner_contact=AF_CONTACT,
                                    owner_department_slug="finance-accounting")
    assert created["owner_contact"] == AF_CONTACT
    assert created["owner_department_slug"] == "finance-accounting"

    listed = [c for c in catdb.list_categories(conn, TENANT)
              if c["slug"] == AF_SLUG and c["tenant_id"] == TENANT]
    assert listed and listed[0]["owner_contact"] == AF_CONTACT

    doc = _document(conn, category_id=_shared_category_id(conn, AF_SLUG))
    assert kb_contact.resolve_contact(conn, TENANT,
                                      citations=_citations(doc)).value == AF_CONTACT

    cleared = catdb.update_category(conn, TENANT, int(created["id"]), owner_contact="")
    assert cleared is not None and cleared["owner_contact"] is None, "'' clears it"


def test_a_label_where_a_department_slug_belongs_is_refused_at_the_write(conn):
    """``owner_department_slug`` is a machine identifier (rules.md §13.1), the same
    rule ``slug`` carries. Refusing at the WRITE is what keeps a display name from
    sitting in the column forever, matching nothing and explaining nothing."""
    with pytest.raises(ValueError, match="kebab-case"):
        catdb.create_category(conn, TENANT, slug=HR_SLUG, label="Nhân sự",
                              owner_department_slug="Phòng Nhân sự")


def test_a_patch_that_only_renames_keeps_the_contact(conn):
    """A contact BU filled in must survive an unrelated rename — ``None`` means "not
    updated", never "clear it"."""
    created = catdb.create_category(conn, TENANT, slug=HR_SLUG, label="Nhân sự",
                                    owner_contact=HR_CONTACT, owner_department_slug="hr")
    renamed = catdb.update_category(conn, TENANT, int(created["id"]),
                                    label="Nhân sự & Phúc lợi")
    assert renamed is not None and renamed["owner_contact"] == HR_CONTACT


def test_the_db_refuses_a_blank_where_a_contact_belongs(conn):
    """``kb_category_owner_contact_chk`` is the backstop under the API validation:
    ``''`` and ``NULL`` must not both be storable, or every reader needs two tests for
    "no contact"."""
    import psycopg

    own = _own_category(conn, HR_SLUG, label="Nhân sự", contact=HR_CONTACT)
    with pytest.raises(psycopg.errors.CheckViolation):
        with conn.cursor() as cur:
            cur.execute("UPDATE kb_category SET owner_contact = '  ' WHERE id = %s",
                        (own,))
    conn.rollback()


def _rewind_r14(conn) -> None:
    """Take R-14 back OUT of the schema — the state of a database that has T-11's half
    of this migration but has never seen T-16's."""
    with conn.cursor() as cur:
        cur.execute("ALTER TABLE kb_category DROP CONSTRAINT IF EXISTS "
                    "kb_category_owner_contact_chk")
        cur.execute("ALTER TABLE kb_category DROP CONSTRAINT IF EXISTS "
                    "kb_category_owner_department_chk")
        cur.execute("ALTER TABLE kb_category DROP COLUMN IF EXISTS owner_contact")
        cur.execute("ALTER TABLE kb_category DROP COLUMN IF EXISTS "
                    "owner_department_slug")
    conn.commit()


def _r14_schema(conn) -> dict:
    with conn.cursor() as cur:
        cur.execute("SELECT column_name FROM information_schema.columns "
                    "WHERE table_name = 'kb_category' AND column_name = ANY(%s) "
                    "ORDER BY 1", (["owner_contact", "owner_department_slug"],))
        columns = [r["column_name"] for r in cur.fetchall()]
        cur.execute("SELECT conname, pg_get_constraintdef(oid) AS def "
                    "FROM pg_constraint WHERE conname = ANY(%s) ORDER BY 1",
                    (["kb_category_owner_contact_chk",
                      "kb_category_owner_department_chk"],))
        checks = {r["conname"]: r["def"] for r in cur.fetchall()}
    return {"columns": columns, "checks": checks}


def test_a_db_without_the_r14_columns_is_lifted_by_two_clean_applies(conn):
    """The gate T-11 had to fix the hard way: the probe must ANSWER on a database that
    is missing this change set (it runs at IMPORT time, so raising there is a
    collection-time outage), and two applies must both be clean.

    Also pins the ORDER: the T-16 columns are appended AFTER T-11's, so nothing was
    inserted ahead of the ``category_id`` DDL that every later statement reads.
    """
    _rewind_r14(conn)
    assert _r14_schema(conn)["columns"] == [], "the rewind must really remove them"

    assert migration.schema_complete(conn) is False       # answers, never raises
    assert migration._schema_complete_safe(conn) is False
    migration.apply_postgres(conn)                        # pass 1
    assert migration.schema_complete(conn) is True
    migration.apply_postgres(conn)                        # pass 2 — clean no-op
    assert migration.schema_complete(conn) is True

    state = _r14_schema(conn)
    assert state["columns"] == ["owner_contact", "owner_department_slug"]
    assert set(state["checks"]) == {"kb_category_owner_contact_chk",
                                    "kb_category_owner_department_chk"}
    assert "btrim" in state["checks"]["kb_category_owner_contact_chk"]
    # T-11's half is untouched by the extension.
    with conn.cursor() as cur:
        cur.execute("SELECT column_name FROM information_schema.columns "
                    "WHERE table_name = 'kb_approval_stage' "
                    "  AND column_name = ANY(%s) ORDER BY 1",
                    (["category_id", "sod_mode"],))
        assert [r["column_name"] for r in cur.fetchall()] == ["category_id",
                                                              "sod_mode"]


def test_the_apply_folds_a_blank_contact_before_adding_the_check(conn):
    """``ALTER TABLE ADD CONSTRAINT`` VALIDATES existing rows, so one blank left by an
    earlier partial apply would make this migration raise on every boot — the
    crash-loop class. Normalising ``''`` to ``NULL`` first makes the statement
    unconditionally safe without weakening the rule."""
    own = _own_category(conn, HR_SLUG, label="Nhân sự", contact=HR_CONTACT)
    _rewind_r14(conn)
    with conn.cursor() as cur:
        cur.execute("ALTER TABLE kb_category ADD COLUMN owner_contact TEXT")
        cur.execute("UPDATE kb_category SET owner_contact = '   ' WHERE id = %s",
                    (own,))
    conn.commit()

    migration.apply_postgres(conn)          # must not raise on the blank row

    assert migration.schema_complete(conn) is True
    with conn.cursor() as cur:
        cur.execute("SELECT owner_contact FROM kb_category WHERE id = %s", (own,))
        assert cur.fetchone()["owner_contact"] is None


def test_the_resolver_degrades_loudly_while_the_columns_are_missing(conn):
    """Before the migration has run, the resolver must report ``unavailable`` rather
    than raising: a turn in flight during a rollout still gets its answer, and the
    metric says why the contact is missing."""
    _rewind_r14(conn)
    before = _basis_count(kb_contact.BASIS_UNAVAILABLE)

    found = kb_contact.resolve_contact(conn, TENANT)

    assert (found.value, found.basis) == ("", kb_contact.BASIS_UNAVAILABLE)
    assert _basis_count(kb_contact.BASIS_UNAVAILABLE) - before == 1
    conn.rollback()
    migration.apply_postgres(conn)
