"""A chat form's file field carries the workflow's saved SAMPLE file (spec
``docs/specs/run-input-sample-file.html`` R-5, AD-4; boundary "Thẻ chat ↔ client"):
``field.sample = {workflow_id, input_name, version, filename}`` on a ``file`` field whose
input is declared ``"sample": true`` and has a saved sample — nothing otherwise."""
from __future__ import annotations

from contextlib import contextmanager
from datetime import date
from types import SimpleNamespace

import pytest

from services.runtime.ai import chat_card_samples
from services.runtime.ai.chat_card_form import form_from_definition
from services.runtime.ai.chat_card_samples import SAMPLE_REF_KEY, with_samples
from services.runtime.ai.chat_card_schema import CardSchemaError, validate_card

TODAY = date(2026, 11, 14)
REF = {"workflow_id": "wf_hr07a", "input_name": "contract_list", "version": 2,
       "filename": "hr07a-mau-danh-sach-ky.xlsx"}
DEFINITION = {"inputs": [
    {"name": "contract_list", "type": "file", "label": "Danh sách ký", "sample": True},
    {"name": "plain", "type": "file", "label": "Tệp khác"},
    {"name": "month", "type": "string", "label": "Tháng"},
]}


def _card(inputs: list[dict]) -> dict:
    return form_from_definition({"inputs": inputs}, form_id="workflow:wf_hr07a",
                                turn_id="t1", plan_hash="h", title="x", today=TODAY)


def _fields(card: dict) -> dict[str, dict]:
    return {f["name"]: f for f in card["fields"]}


# ── schema ───────────────────────────────────────────────────────────────────

def _form_with(field_extra: dict) -> dict:
    return {"card": "form", "form_id": "f", "turn_id": "t", "plan_hash": "h", "title": "x",
            "submit_label": "Tiếp tục", "advanced": [],
            "fields": [{"name": "contract_list", "type": "file", "label": "Danh sách ký",
                        "required": True, "value": None, **field_extra}]}


def test_the_schema_admits_a_field_sample_ref_and_a_field_without_one():
    validate_card(_form_with({"sample": REF}))
    validate_card(_form_with({}))


@pytest.mark.parametrize("bad", [
    {**REF, "url": "https://x"},                                   # closed: no extra key
    {k: v for k, v in REF.items() if k != "version"},              # every key required
    {**REF, "version": "2"},                                       # version is an integer
    {**REF, "version": 0},                                         # versions start at 1
    "hr07a-mau-danh-sach-ky.xlsx",                                 # an object, not a name
])
def test_the_schema_refuses_a_malformed_sample_ref(bad):
    with pytest.raises(CardSchemaError):
        validate_card(_form_with({"sample": bad}))


def test_the_published_schema_matches_the_validator_on_sample():
    jsonschema = pytest.importorskip("jsonschema")
    from services.runtime.ai.chat_card_schema import chat_card_schema

    published = chat_card_schema()
    jsonschema.validate(_form_with({"sample": REF}), published)
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(_form_with({"sample": {**REF, "url": "x"}}), published)


# ── builder (pure) ───────────────────────────────────────────────────────────

def test_the_builder_copies_the_ref_onto_a_file_field_only():
    card = _card([{"name": "contract_list", "type": "file", "label": "Danh sách ký",
                   SAMPLE_REF_KEY: REF},
                  {"name": "month", "type": "string", "label": "Tháng", SAMPLE_REF_KEY: REF},
                  {"name": "plain", "type": "file", "label": "Tệp khác"}])
    fields = _fields(card)
    assert fields["contract_list"]["sample"] == REF
    assert "sample" not in fields["month"]   # a ref on a non-file input is never shipped
    assert "sample" not in fields["plain"]
    validate_card(card)


# ── enrichment (the caller's I/O step) ───────────────────────────────────────

class _Conn:
    """A connection answering ``template_store.latest_in`` from ``saved``, keyed by
    ``(tenant, workflow, input, role)``; ``fail`` = every query raises."""

    def __init__(self, saved=None, fail=False):
        self.saved, self.fail, self.queries, self.savepoints = dict(saved or {}), fail, [], 0

    @contextmanager
    def transaction(self):
        self.savepoints += 1
        yield

    def cursor(self):
        conn = self

        class _Cursor:
            row = None

            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

            def execute(self, sql, params=()):
                conn.queries.append((sql, tuple(params)))
                if conn.fail:
                    raise RuntimeError("relation does not exist")
                self.row = conn.saved.get(tuple(params))

            def fetchone(self):
                return self.row

        return _Cursor()


def _row(version=2, role="sample"):
    return {"template_id": "wst_1", "tenant_id": "fptshop", "workflow_id": "wf_hr07a",
            "input_name": "contract_list", "version": version, "role": role,
            "filename": "hr07a-mau-danh-sach-ky.xlsx", "header_fingerprint": "{}"}


SAVED = {("fptshop", "wf_hr07a", "contract_list", "sample"): _row()}


def test_a_saved_sample_puts_the_ref_on_its_input_and_only_sample_inputs_are_looked_up():
    conn = _Conn(SAVED)
    shown = with_samples(DEFINITION, conn, tenant_id="fptshop", workflow_id="wf_hr07a")
    by_name = {i["name"]: i for i in shown["inputs"]}
    assert by_name["contract_list"][SAMPLE_REF_KEY] == REF
    assert SAMPLE_REF_KEY not in by_name["plain"] and SAMPLE_REF_KEY not in by_name["month"]
    # tenant-scoped, sample role only, one lookup per sample input, under a savepoint
    assert [p for _, p in conn.queries] == [("fptshop", "wf_hr07a", "contract_list", "sample")]
    assert conn.savepoints == 1
    assert SAMPLE_REF_KEY not in DEFINITION["inputs"][0]  # the caller's definition is untouched
    fields = _fields(_card(shown["inputs"]))
    assert fields["contract_list"]["sample"] == REF and "sample" not in fields["plain"]


def test_no_saved_sample_no_ref():
    shown = with_samples(DEFINITION, _Conn(), tenant_id="fptshop", workflow_id="wf_hr07a")
    assert all(SAMPLE_REF_KEY not in i for i in shown["inputs"])


def test_another_tenants_sample_is_not_offered():
    conn = _Conn({("long_chau", "wf_hr07a", "contract_list", "sample"): _row()})
    shown = with_samples(DEFINITION, conn, tenant_id="fptshop", workflow_id="wf_hr07a")
    assert all(SAMPLE_REF_KEY not in i for i in shown["inputs"])


def test_a_stored_file_is_not_a_sample():
    conn = _Conn({("fptshop", "wf_hr07a", "contract_list", "stored"): _row(role="stored")})
    shown = with_samples(DEFINITION, conn, tenant_id="fptshop", workflow_id="wf_hr07a")
    assert all(SAMPLE_REF_KEY not in i for i in shown["inputs"])


def test_a_failed_lookup_keeps_the_form_without_a_download(caplog):
    conn = _Conn(fail=True)
    with caplog.at_level("WARNING", logger="agentos.runtime.ai.chat_card_samples"):
        shown = with_samples(DEFINITION, conn, tenant_id="fptshop", workflow_id="wf_hr07a")
    assert all(SAMPLE_REF_KEY not in i for i in shown["inputs"])
    assert "sample file lookup failed" in caplog.text


@pytest.mark.parametrize("workflow_id,conn", [(None, _Conn(SAVED)), ("wf_hr07a", None)])
def test_no_workflow_or_no_connection_means_no_query(workflow_id, conn):
    shown = with_samples(DEFINITION, conn, tenant_id="fptshop", workflow_id=workflow_id)
    assert shown == DEFINITION
    assert conn is None or conn.queries == []


def test_a_definition_without_sample_inputs_never_queries():
    conn = _Conn(SAVED)
    definition = {"inputs": [{"name": "plain", "type": "file"}]}
    assert with_samples(definition, conn, tenant_id="fptshop",
                        workflow_id="wf_hr07a") == definition
    assert conn.queries == []


# ── wired at both chat surfaces ──────────────────────────────────────────────

def _plan():
    return SimpleNamespace(target="workflow:wf_hr07a", missing=("contract_list",),
                           context_refs={}, params={}, plan_hash="h", turn_id="t1")


def _context(conn, label, tenant):
    return {"workflow_id": "wf_hr07a", "name": "Chuẩn bị import eContract",
            "definition": DEFINITION}


def test_portal_tim_form_offers_the_sample(monkeypatch):
    from services.api import _intent_chat
    from services.runtime.ai import surface_cowork

    monkeypatch.setattr(surface_cowork, "definition_of", _context)
    _text, built = _intent_chat._missing_inputs(_plan(), conn=_Conn(SAVED), tenant_id="fptshop")
    form = next(c for c in built if c["card"] == "form")
    assert _fields(form)["contract_list"]["sample"] == REF


def test_cowork_form_offers_the_sample(monkeypatch):
    from services.runtime.ai import surface_cowork

    plan = _plan()
    plan.gate = "ask"
    outcome = SimpleNamespace(outcome="clarify", reason="missing_params", turn_id="t1",
                              question="Em cần thêm.", options=(), plan=plan, t0_top=())
    allowed = SimpleNamespace(labels=(plan.target,), titles={}, title_of=lambda label: label)
    monkeypatch.setattr(surface_cowork, "definition_of", _context)
    monkeypatch.setattr(surface_cowork, "route_turn", lambda conn, **kw: outcome)
    monkeypatch.setattr("services.runtime.intent.context.allowed_labels",
                        lambda conn, principal, **kw: allowed)
    result = surface_cowork.run_turn(_Conn(SAVED), principal=object(), tenant_id="fptshop",
                                     kind="text", text="chuẩn bị import", label=None,
                                     today=TODAY)
    (form,) = result.cards
    assert _fields(form)["contract_list"]["sample"] == REF


def test_the_lookup_reads_the_sample_role_through_the_one_store(monkeypatch):
    """The ref comes from ``template_store.latest_in(role="sample")`` — not a second query."""
    seen = []

    def latest_in(conn, **kw):
        seen.append(kw)
        return _row()

    monkeypatch.setattr("services.runtime.report_delivery.template_store.latest_in", latest_in)
    with_samples(DEFINITION, _Conn(), tenant_id="fptshop", workflow_id="wf_hr07a")
    assert seen == [{"tenant_id": "fptshop", "workflow_id": "wf_hr07a",
                     "input_name": "contract_list", "role": "sample"}]
    assert chat_card_samples.SAMPLE_REF_KEY == "sample_ref"


def test_saved_sample_on_postgres(pg_conn):
    """The real table: a saved sample row ⇒ the ref; a ``stored`` row of the same input does
    not count."""
    import json

    with pg_conn.cursor() as cur:
        cur.execute(
            "INSERT INTO workflows (id, tenant_id, name, owner_sub, status, definition_json) "
            "VALUES ('wf_smp1', 'fptshop', 'Chuẩn bị import', 'me', 'published', %s::jsonb)",
            [json.dumps(DEFINITION)])
    pg_conn.commit()

    def insert(template_id, version, role):
        with pg_conn.cursor() as cur:
            cur.execute(
                "INSERT INTO workflow_stored_templates (template_id, tenant_id, workflow_id, "
                "input_name, version, object_key, filename, size_bytes, content_sha256, "
                "header_digest, uploaded_by, role) VALUES (%s, 'fptshop', 'wf_smp1', "
                "'contract_list', %s, 'k', 'hr07a-mau-danh-sach-ky.xlsx', 1, 'sha', 'd', "
                "'me', %s)", (template_id, version, role))
        pg_conn.commit()

    insert("wst_s0", 1, "stored")
    assert all(SAMPLE_REF_KEY not in i for i in with_samples(
        DEFINITION, pg_conn, tenant_id="fptshop", workflow_id="wf_smp1")["inputs"])
    insert("wst_s1", 1, "sample")
    insert("wst_s2", 2, "sample")
    shown = with_samples(DEFINITION, pg_conn, tenant_id="fptshop", workflow_id="wf_smp1")
    assert shown["inputs"][0][SAMPLE_REF_KEY] == {**REF, "workflow_id": "wf_smp1"}
