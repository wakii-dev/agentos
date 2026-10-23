"""T-1 — the FAQ-generation golden dataset (spec kb-faq-admin-restore R-1, OQ-3).

Pinned here:

* the TRACKED manifest is what R-1 asks for: 20 documents (docx, PDF incl. two
  "level"-structured PDFs, sheet, one URL stub as the negative case) and the four
  same-content pairs of the RCA — and it carries metadata ONLY (OQ-3: no title, no
  text, no FAQ in git);
* the held-out aspects join the manifest by stable section id, were written PII-clean
  (no digits / e-mails / URLs) and never quote a document;
* ``assemble`` (the pure core of ``build extract``) is deterministic, splits the v2
  reference FAQ by period, and borrows a Sonnet set only from a pair partner
  (identical content first, then the pair);
* the source connection is READ ONLY: a write through it fails at the server.

No CI access: the extraction is exercised on synthetic rows.
"""
from __future__ import annotations

import json
import re
from datetime import datetime, timezone

import pytest

from services.runtime.ai.eval import kb_faq_golden_build as build
from services.runtime.ai.eval import kb_faq_golden_data as gd
from services.runtime.ai.eval import kb_faq_golden_source as src

_SECTION_ID = re.compile(r"^(doc-\d{3}):s\d{3}:[0-9a-f]{10}$")
_TEXT_FIELDS = {"title", "text", "question", "answer", "content", "filename"}


# ── tracked fixtures ─────────────────────────────────────────────────────────


def test_manifest_has_twenty_documents_and_the_four_rca_pairs():
    manifest = gd.load_manifest()
    gd.validate_manifest(manifest, require_derived=True)
    docs = manifest["documents"]
    assert len(docs) == 20
    pairs = {g["group"]: set(g["members"]) for g in manifest["pairs"]}
    # RCA §2.2: FPT Care v2 13/59 ↔ v3 308, thâm niên 92/158, khám sức khoẻ 84/157,
    # công tác 12/193 — by v3 id, which the ETL preserved from v2.
    ids = {d["key"]: d["v3_id"] for d in docs}
    assert {ids[k] for k in pairs["fpt-care"]} == {13, 59, 308}
    assert {ids[k] for k in pairs["seniority-pay"]} == {92, 158}
    assert {ids[k] for k in pairs["health-check"]} == {84, 157}
    assert {ids[k] for k in pairs["business-trip"]} == {12, 193}
    kinds = {d["kind"] for d in docs}
    assert {"docx", "pdf", "sheet", "url-stub"} <= kinds
    assert sum(1 for d in docs if d.get("structure") == "level-lead-in"
               and d["kind"] == "pdf") == 2
    negative = [d for d in docs if d["role"] == gd.ROLE_NEGATIVE]
    assert [d["v3_id"] for d in negative] == [307]


def test_manifest_carries_metadata_only():
    def walk(node, path=""):
        if isinstance(node, dict):
            for key, value in node.items():
                assert key not in _TEXT_FIELDS, f"text-like field {path}.{key} in manifest"
                walk(value, f"{path}.{key}")
        elif isinstance(node, list):
            for item in node:
                walk(item, path)

    manifest = gd.load_manifest()
    walk(manifest["documents"])
    for doc in manifest["documents"]:
        assert re.fullmatch(r"[0-9a-f]{64}", doc["sha256"])
        assert doc["objects"]["file"].startswith(manifest["object_store"]["prefix"])


def test_heldout_aspects_join_the_manifest_and_are_pii_clean():
    manifest = gd.load_manifest()
    by_key = gd.by_key(manifest["documents"])
    heldout = gd.read_json(gd.HELDOUT_PATH)
    aspects = heldout["aspects"]
    assert aspects, "held-out aspects are empty"
    per_doc: dict[str, int] = {}
    for section_id, items in aspects.items():
        match = _SECTION_ID.match(section_id)
        assert match and match.group(1) in by_key, section_id
        assert by_key[match.group(1)]["role"] == gd.ROLE_POSITIVE
        per_doc[match.group(1)] = per_doc.get(match.group(1), 0) + 1
        assert len(items) <= 4
        for aspect in items:
            assert 1 <= len(aspect.split()) <= 12, aspect
            assert not re.search(r"\d|@|https?:|www\.", aspect), aspect
    for key, count in per_doc.items():
        assert count == by_key[key]["sections"], key  # every section was annotated


# ── assemble (pure core of `extract`) ───────────────────────────────────────


def _ts(day: int) -> datetime:
    return datetime(2026, 10, day, 9, 0, tzinfo=timezone.utc)


_CONTENT = "Điều 1. Phạm vi\nÁp dụng cho toàn công ty.\n\nĐiều 2. Hiệu lực\nCó hiệu lực ngay."


def _selection() -> dict:
    return {
        "documents": [
            {"key": "doc-001", "kind": "docx", "pair_group": "p", "role": "positive",
             "v3_id": 1},
            {"key": "doc-002", "kind": "pdf", "pair_group": "p", "role": "positive",
             "v3_id": 2},
            {"key": "doc-003", "kind": "pdf", "pair_group": "p", "role": "positive",
             "v3_id": 3},
            {"key": "doc-009", "kind": "url-stub", "role": "negative", "v3_id": 9}],
        "expected_documents": 4,
        "object_store": {"bucket": "eval", "prefix": "kb-faq-golden/test/"},
        "pairs": [{"group": "p", "members": ["doc-001", "doc-002", "doc-003"]}],
        "reference_periods": {
            "v2_sonnet": {"from": "2026-10-09T00:00:00+00:00",
                          "to": "2026-10-14T00:00:00+00:00"},
            "v2_gemma": {"from": "2026-10-14T00:00:00+00:00",
                         "to": "2026-10-20T00:00:00+00:00"},
            "v3_gemma": {"from": "2026-10-20T00:00:00+00:00", "to": None}},
        "required_pairs": ["p"], "version": 1}


def _rows() -> src.SourceRows:
    doc = {"title": "t", "status": "ready"}
    documents = [
        {**doc, "id": 1, "mime_type": "application/docx", "content": _CONTENT,
         "object_key": "kb/a/one.docx"},
        {**doc, "id": 2, "mime_type": "application/pdf", "content": _CONTENT,
         "object_key": "kb/a/two.pdf"},
        {**doc, "id": 3, "mime_type": "application/pdf", "content": _CONTENT + "\nThêm.",
         "object_key": "kb/a/three.pdf"},
        {**doc, "id": 9, "mime_type": "text/html", "content": "stub", "object_key": "x.html"}]
    faq = {"answer": "Áp dụng cho toàn công ty.", "answer_spans": ["Áp dụng cho toàn công ty."],
           "section_ord": 0, "section_path": "Điều 1", "status": "published", "edited": False}
    faqs = [{**faq, "id": 10, "source_document_id": 1, "question": "Phạm vi?",
             "created_at": _ts(9)},
            {**faq, "id": 11, "source_document_id": 2, "question": "Phạm vi?",
             "created_at": _ts(15)},
            {**faq, "id": 12, "source_document_id": 3, "question": "Phạm vi?",
             "created_at": _ts(22), "section_ord": None}]
    return src.SourceRows(documents=documents, idmap={1: 1, 2: 2}, faqs=faqs)


def test_assemble_is_deterministic_and_splits_reference_periods():
    files = {1: b"one", 2: b"two", 3: b"three", 9: b"<html>"}
    manifest, bundle = build.assemble(_selection(), _rows(), files)
    again, bundle2 = build.assemble(_selection(), _rows(), files)
    assert gd.dumps(manifest) == gd.dumps(again) and bundle == bundle2
    by_key = gd.by_key(manifest["documents"])
    assert by_key["doc-001"]["reference_counts"] == {"v2_gemma": 0, "v2_sonnet": 1,
                                                     "v3_gemma": 0}
    assert by_key["doc-002"]["reference_counts"]["v2_gemma"] == 1
    assert by_key["doc-003"]["reference_counts"]["v3_gemma"] == 1
    assert by_key["doc-003"]["v2_id"] is None and by_key["doc-001"]["v2_id"] == 1
    refs3 = json.loads(bundle["references/doc-003.json"])
    # null section_ord → located by its verbatim span
    assert refs3["v3_gemma"][0]["section"] == json.loads(
        bundle["sections/doc-003.json"])[0]["id"]
    meta = json.loads(bundle["documents.json"])
    assert meta["doc-002"]["filename"] == "two.pdf"


def test_sonnet_reference_is_borrowed_from_identical_content_first():
    manifest, _ = build.assemble(_selection(), _rows(),
                                 {1: b"1", 2: b"2", 3: b"3", 9: b"9"})
    by_key = gd.by_key(manifest["documents"])
    assert (by_key["doc-001"]["sonnet_reference_from"],
            by_key["doc-001"]["sonnet_reference_mode"]) == ("doc-001", "own")
    assert (by_key["doc-002"]["sonnet_reference_from"],
            by_key["doc-002"]["sonnet_reference_mode"]) == ("doc-001", "identical")
    assert (by_key["doc-003"]["sonnet_reference_from"],
            by_key["doc-003"]["sonnet_reference_mode"]) == ("doc-001", "pair")
    assert by_key["doc-009"]["sonnet_reference_mode"] is None


def test_missing_source_file_fails_loud():
    with pytest.raises(src.SourceError, match="doc-009"):
        build.assemble(_selection(), _rows(), {1: b"1", 2: b"2", 3: b"3"})


@pytest.mark.parametrize("mutate, message", [
    (lambda m: m["pairs"].pop(), "required pair group"),
    (lambda m: m["documents"].append(dict(m["documents"][0])), "expected 4"),
    (lambda m: m["documents"][3].update(role="positive"), "negative"),
])
def test_manifest_validation_fails_loud(mutate, message):
    selection = _selection()
    mutate(selection)
    with pytest.raises(gd.ManifestError, match=message):
        gd.validate_manifest(selection)


def test_reference_section_mapping_checks_the_path():
    sections = gd.sections_from_content("doc-001", _CONTENT)
    # stored ord 0 but path "Điều 2": the ord is stale → located by the span instead
    faq = {"section_ord": 0, "section_path": "Điều 2", "answer_spans": ["Có hiệu lực ngay."]}
    assert build.map_reference_section(faq, sections) == sections[1]["id"]
    assert build.map_reference_section({"section_ord": 99, "answer_spans": ["nope"]},
                                       sections) is None


# ── read-only source connection ──────────────────────────────────────────────


def test_source_connection_refuses_writes():
    import psycopg

    from services.api.config import get_db_url

    dsn = get_db_url("")  # the per-worker PG test database bound by conftest
    if not dsn.startswith(("postgresql://", "postgres://")):
        pytest.skip("no PG test database bound")
    conn = src.connect_read_only(dsn)
    try:
        with pytest.raises(psycopg.errors.ReadOnlySqlTransaction):
            conn.execute("CREATE TEMP TABLE kb_faq_golden_probe (x int)")
    finally:
        conn.close()


def test_env_credentials_are_required():
    with pytest.raises(src.SourceError, match=src.SOURCE_DSN_ENV):
        src.require({}, src.SOURCE_DSN_ENV)
    assert build.main(["extract", "--manifest", str(gd.MANIFEST_PATH)], env={}) == 2
