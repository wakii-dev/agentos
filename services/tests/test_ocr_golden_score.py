"""ocr-core-quality T-1 — OCR golden: normalisation, deterministic scoring, R-7 gates, review,
pack fields, the runner sandbox and the K5 query.

Fixtures (``fixtures/ocr_golden``) are synthetic and PII-free: four fake images, two read for
pack fields, one never run. The expected numbers below are hand-computed from them, so a
change to any scoring rule (normalisation, denominators, cap / degenerate rules) turns a
test red.
"""
from __future__ import annotations

import io
import json
import shutil
import sys
from pathlib import Path

import pytest

from services.runtime.ai.eval import ocr_golden_report as report
from services.runtime.ai.eval import ocr_golden_run as run
from services.runtime.ai.eval import ocr_golden_score as sc
from services.runtime.ai.eval.grounding import datetime_iso
from services.runtime.ai.eval.ocr_golden_data import (
    GoldenError, apply_review, load_golden, pack_fields, read_jsonl,
)
from services.runtime.ai.eval.ocr_golden_norm import in_text, norm
from services.runtime.ai.eval.ocr_golden_sandbox import (
    ReadOnlyStore, Sandbox, SandboxViolation, _AppFacade, _ReadOnlyS3, _RefuseAppImport,
)

FIXTURES = Path(__file__).parent / "fixtures" / "ocr_golden"


def _golden(tmp_path: Path, review: list[dict] | None = None) -> Path:
    g = tmp_path / "golden"
    shutil.copytree(FIXTURES, g, ignore=shutil.ignore_patterns("results.jsonl"))
    if review is not None:
        (g / "review.jsonl").write_text("".join(json.dumps(r) + "\n" for r in review),
                                        encoding="utf-8")
    return g


def _run_dir(tmp_path: Path, records: list[dict] | None = None) -> Path:
    r = tmp_path / "run"
    r.mkdir()
    if records is None:
        shutil.copy(FIXTURES / "results.jsonl", r / "results.jsonl")
    else:
        (r / "results.jsonl").write_text("".join(json.dumps(x) + "\n" for x in records),
                                         encoding="utf-8")
    return r


def _scores(run_dir: Path) -> dict:
    return json.loads((run_dir / "scores.json").read_text(encoding="utf-8"))


# ── normalisation (S1 rules) ─────────────────────────────────────────────────


@pytest.mark.parametrize("kind,value,expected", [
    ("order_code", "DH-12 34", "DH1234"),
    ("transaction_ref", "ft.777", "FT777"),
    ("amount", "1.250.000đ", 1250000),
    ("amount", "1.250.000,00 VND", 1250000),
    ("amount", "50,000", 50000),
    ("datetime", "08/12/2026 14:05:59", "2026-12-08T14:05"),
    ("datetime", "2026-12-08 02:05 PM", "2026-12-08T14:05"),
    ("time", "12:30 SA", "00:30"),
    ("status", "  Thành   CÔNG ", "thành công"),
    ("order_code", "null", None),
    ("amount", "  ", None),
])
def test_norm_follows_the_s1_rules(kind, value, expected):
    assert norm(kind, value) == expected


@pytest.mark.parametrize("value,expected", [
    ("9:05", "09:05"),                          # a time alone, no leading zero
    ("09:05 08 thg 9, 2026", "09:05"),          # a date the reader does not read: the time
    ("2026-09-08T09:05:20", "2026-09-08T09:05"),  # the pipeline's ISO value
    ("05/10/2026", "2026-10-05"),               # a date alone (labels of kind date)
    ("14:35 13/13/2026", None),                 # not a calendar day: refused, as the pipeline
    ("9:05 10:00", None),                       # two times: not one value
])
def test_datetime_kinds_are_read_by_the_pipelines_one_reader(value, expected):
    """ocr-core-quality T-13: the scorer parses a date / time with the pipeline's own
    ``grounding.datetime_parts`` — a label and the value the pipeline stores (its
    ``datetime_iso``) always land on the same comparable form."""
    assert norm("datetime", value) == expected
    stored = datetime_iso(value)
    if stored is not None:
        assert norm("datetime", stored) == expected


def test_in_text_reads_a_code_across_table_pipes_and_a_split_date():
    text = "| Mã | DH- 00 01 |\nNgày 08/12/2026 lúc 14:05"
    assert in_text("order_code", "DH0001", text)
    assert in_text("datetime", "2026-12-08T14:05", text)
    assert not in_text("datetime", "2026-12-08T14:06", text)
    assert in_text("amount", 1250000, "Tổng: 1.250.000 đ")


# ── scoring on the fixture run ───────────────────────────────────────────────


def test_fixture_run_scores_the_hand_computed_kpis_and_fails_the_gate(tmp_path):
    golden, out = _golden(tmp_path), _run_dir(tmp_path)
    assert sc.main(["--golden", str(golden), "--run", str(out)]) == 1
    s = _scores(out)
    m = s["metrics"]
    # extract: correct 3 (img1 order_code via code norm, img1 amount via VND norm, img2
    # paid_at via date norm) · wrong 1 (img2 order_code) · fabricated 1 · held 1
    assert s["extract_all"]["correct"] == 3
    assert s["extract_all"]["silent_wrong_verified"] == 1
    assert s["extract_all"]["fabricated"] == 1
    assert s["extract_all"]["held"] == 1
    assert s["extract_all"]["disputed_skip"] == 1     # img1 wallet: the passes disagree
    assert m["k1_accepted_precision"] == 0.6
    assert m["k2_identifier_silent_wrong"] == 1
    assert m["k3_coverage"] == 0.6
    assert m["k3_order_code_coverage"] == 0.5
    # recall: img1 3/3 · img2 1/2 · img3 1/1 · img4 0/1 (not run); disputed X9 not counted
    assert m["recall_fields"] == [5, 7]
    assert m["k4_ocr_recall"] == 0.7143
    assert m["rsa_recall_fields"] == [3, 4]
    # img1 capped then retried under the cap (resolved); img2's only call capped
    assert m["k6_cap_calls"] == 2
    assert m["k6_cap_left"] == 1
    assert m["k6_degenerate_left"] == 2               # img2 empty cells · img3 "-" × 250
    assert m["k7_image_model_ms_p50"] == 2000
    assert m["k7_image_model_ms_p95"] == 2200
    assert m["images_not_run"] == 1
    assert {g["metric"]: g["pass"] for g in s["gates"]} == dict.fromkeys(
        [metric for metric, _ in sc.GATES], False)
    assert s["heldout"] == sc.HELDOUT_NOTE
    assert s["review"] == {"applied": False}


def test_scores_are_byte_identical_whatever_the_record_order(tmp_path):
    golden = _golden(tmp_path)
    rows = read_jsonl(FIXTURES / "results.jsonl")
    a, b = tmp_path / "a", tmp_path / "b"
    for d, records in ((a, rows), (b, list(reversed(rows)))):
        d.mkdir()
        (d / "results.jsonl").write_text("".join(json.dumps(x) + "\n" for x in records),
                                         encoding="utf-8")
        sc.main(["--golden", str(golden), "--run", str(d)])
    assert (a / "scores.json").read_bytes() == (b / "scores.json").read_bytes()


def _perfect_records() -> list[dict]:
    ocr = [{"feature": "kb.ocr", "status": "success", "latency_ms": 900, "in": 500, "out": 400}]
    gold = {"img1": {"order_code": "DH-0001", "amount": "1.250.000đ", "paid_at": None,
                     "wallet": None},
            "img2": {"order_code": "DH-0002", "amount": "50.000", "paid_at": "09/12/2026 08:00",
                     "wallet": None}}
    texts = {"img1": "DH-0001 Tổng 1.250.000đ ngày 08/12/2026 14:05", "img2": "FT-777 Thanh cong",
             "img3": "So don 123", "img4": "DH-0004"}
    out = []
    for key, text in texts.items():
        rec = {"key": key, "ocr_text": text, "calls": ocr}
        if key in gold:
            rec["extraction"] = {"data": gold[key], "evidence": {
                k: {"status": "verified" if v else "empty"} for k, v in gold[key].items()}}
        out.append(rec)
    return out


def test_a_run_meeting_every_r7_threshold_exits_zero(tmp_path):
    golden, out = _golden(tmp_path), _run_dir(tmp_path, _perfect_records())
    assert sc.main(["--golden", str(golden), "--run", str(out)]) == 0
    assert _scores(out)["passed"] is True


def test_each_threshold_is_declared_once_with_the_r7_values():
    assert sc.THRESHOLDS == {
        "k1_accepted_precision_min": 0.98, "k2_identifier_silent_wrong_max": 0,
        "k3_coverage_min": 0.90, "k3_order_code_coverage_min": 0.85,
        "k4_ocr_recall_min": 0.92, "k4_rsa_recall_min": 0.90,
        "k6_cap_left_max": 0, "k6_degenerate_left_max": 0}
    assert {key for _, key in sc.GATES} == set(sc.THRESHOLDS)


def test_a_pack_image_whose_ocr_failed_counts_its_labels_as_held(tmp_path):
    records = _perfect_records()
    records[1] = {"key": "img2", "ocr_text": None, "ocr_error": "OperationError: [x]",
                  "calls": []}
    golden, out = _golden(tmp_path), _run_dir(tmp_path, records)
    sc.main(["--golden", str(golden), "--run", str(out)])
    s = _scores(out)
    assert s["extract_all"]["held"] == 3       # img2: order_code, amount, paid_at
    assert s["metrics"]["ocr_errors"] == {"OperationError": 1}


def test_a_run_on_another_golden_is_refused(tmp_path):
    golden, out = _golden(tmp_path), _run_dir(tmp_path)
    (out / "run.json").write_text(json.dumps({"golden_sha256": {"items.jsonl": "0" * 64}}))
    assert sc.main(["--golden", str(golden), "--run", str(out)]) == 2


def test_quantile_is_nearest_rank():
    assert sc.quantile([5, 1, 3], 0.5) == 3
    assert sc.quantile(list(range(1, 21)), 0.95) == 19
    assert sc.quantile([], 0.5) is None


# ── review (T-0) ─────────────────────────────────────────────────────────────


def test_review_decisions_move_rows_in_and_out_of_the_denominators(tmp_path):
    review = [
        {"_id": "d0", "key": "img1", "kind": "disputed", "decision": "keep"},
        {"_id": "d1", "key": "img1", "kind": "disputed", "decision": "A"},
        {"_id": "d2", "key": "img2", "kind": "disputed", "decision": "B"},
        {"_id": "r0", "key": "img2", "kind": "review_queue", "decision": "drop"},
    ]
    golden, out = _golden(tmp_path, review), _run_dir(tmp_path)
    sc.main(["--golden", str(golden), "--run", str(out)])
    s = _scores(out)
    assert s["review"] == {"applied": True, "rows": 4,
                           "by_decision": {"A": 1, "B": 1, "drop": 1, "keep": 1}}
    assert s["metrics"]["recall_fields"] == [5, 8]       # X9 agreed, not in the text
    assert s["extract_all"]["silent_wrong_verified"] == 2  # wallet "X" ≠ "VI TEST"
    assert s["extract_all"]["held"] == 0                   # img2 amount dropped
    assert s["metrics"]["k2_identifier_silent_wrong"] == 1  # a wallet is no identifier
    assert "phone_bank_transfer" in s["recall_by_doc_type"]
    assert sc.main(["--golden", str(golden), "--run", str(out), "--no-review"]) == 1
    assert _scores(out)["review"] == {"applied": False}


def test_review_set_and_pipeline_replace_the_label_value(tmp_path):
    g = load_golden(_golden(tmp_path), use_review=False)
    labels = g.labels
    apply_review(labels, read_jsonl(FIXTURES / "disputed.jsonl"),
                 read_jsonl(FIXTURES / "review_queue.jsonl"), [
                     {"_id": "d0", "key": "img1", "decision": "set", "value": "x-9 b"},
                     {"_id": "r0", "key": "img2", "decision": "pipeline"}])
    other = next(f for f in labels["img1"]["fields"] if f["kind"] == "other_code")
    assert (other["status"], other["value_norm"]) == ("agreed", "X9B")
    amount = labels["img2"]["pack_fields"]["amount"]
    assert (amount["status"], amount["value_norm"]) == ("agreed", None)


@pytest.mark.parametrize("rows,message", [
    ([{"_id": "d0", "key": "img1", "decision": "maybe"}], "unknown decision"),
    ([{"_id": "d9", "key": "img1", "decision": "keep"}], "names no"),
    ([{"_id": "d0", "key": "img2", "decision": "keep"}], "key differs"),
    ([{"_id": "d0", "key": "img1", "decision": "set"}], "carries no value"),
    ([{"_id": "d0", "key": "img1", "decision": "A"}], "does not apply"),
    ([{"_id": "d1", "key": "img1", "decision": "A"},
      {"_id": "d1", "key": "img1", "decision": "B"}], "disagree"),
])
def test_a_review_that_cannot_be_applied_fails_loud(tmp_path, rows, message):
    with pytest.raises(GoldenError, match=message):
        load_golden(_golden(tmp_path, rows))


# ── pack fields: the pack's own image-read step ─────────────────────────────


def _pack(tmp_path: Path, steps: list[dict]) -> Path:
    d = tmp_path / "packs"
    d.mkdir()
    pack = {"workflows": [{"id": "wf_test_image_read", "version": "1.2.3",
                           "definition": {"steps": steps}}]}
    (d / "test-pack.json").write_text(json.dumps(pack), encoding="utf-8")
    return d


def _step(sid: str, names: list[str], skill: str = "document_image_extract") -> dict:
    return {"id": sid, "skill_ref": {"skill_id": skill},
            "params": {"fields": [{"name": n, "type": "string"} for n in names]}}


def test_pack_fields_picks_the_image_step_whose_fields_are_the_labelled_ones(tmp_path):
    d = _pack(tmp_path, [_step("s1_ocr", ["a", "b"], "document_text_extract"),
                         _step("s2_fields", ["a", "b"]), _step("s3_reread", ["a"])])
    got = pack_fields("wf_test_image_read.tenant_test", ["b", "a"], packs_dir=d)
    assert (got["step_id"], got["version"], got["pack"]) == ("s2_fields", "1.2.3",
                                                             "test-pack.json")
    with pytest.raises(GoldenError, match="0 document_image_extract"):
        pack_fields("wf_test_image_read", ["c"], packs_dir=d)


def test_pack_fields_refuses_two_different_field_lists(tmp_path):
    second = _step("s4", ["a", "b"])
    second["params"]["fields"][0]["type"] = "code"
    d = _pack(tmp_path, [_step("s2_fields", ["a", "b"]), second])
    with pytest.raises(GoldenError, match="2 document_image_extract"):
        pack_fields("wf_test_image_read", ["a", "b"], packs_dir=d)


def test_the_shipped_w2_pack_resolves_its_image_fields_step():
    got = pack_fields("wf_ams_inc_03_1.long_chau", ["doc_type", "order_code", "order_number",
                                                    "amount", "paid_at", "transaction_ref",
                                                    "wallet"])
    assert got["step_id"] == "s02d_image_fields"
    assert got["code_candidates"] is True  # #2823 T-5c: the step binds the ticket's codes
    # #2823 T-13: the field contracts reach the runner as the pack declares them
    by = {f["name"]: f for f in got["fields"]}
    assert (by["order_code"]["type"], by["order_code"]["pattern"]) == ("code", r"\d{23}")
    assert (by["transaction_ref"]["type"], by["transaction_ref"]["pattern"]) == (
        "code", r"\d{8,20}|(?=[0-9]*[A-Za-z])[0-9A-Za-z]{8,32}")
    assert by["paid_at"]["type"] == "datetime" and "pattern" not in by["paid_at"]


def test_pack_fields_reports_whether_the_step_binds_code_candidates(tmp_path):
    bound = _step("s2_fields", ["a"])
    bound["inputs"] = {"code_candidates": "${s0.rows_derived.0.run_codes}"}
    d = _pack(tmp_path, [bound])
    assert pack_fields("wf_test_image_read", ["a"], packs_dir=d)["code_candidates"] is True
    bound.pop("inputs")
    (d / "test-pack.json").write_text(json.dumps({"workflows": [{
        "id": "wf_test_image_read", "definition": {"steps": [bound]}}]}), encoding="utf-8")
    assert pack_fields("wf_test_image_read", ["a"], packs_dir=d)["code_candidates"] is False


# ── sandbox: production code, no app boot, no write ─────────────────────────


def test_app_facade_offers_get_store_and_nothing_else(monkeypatch):
    store = object()
    facade = _AppFacade(store)  # type: ignore[arg-type]
    monkeypatch.setitem(sys.modules, "services.api.app", facade)
    from services.api.app import get_store  # the flag readers' import

    assert get_store() is store
    with pytest.raises(SandboxViolation):
        _ = facade._store
    with pytest.raises(AttributeError):
        _ = facade.__path__
    with pytest.raises(SandboxViolation):
        _RefuseAppImport().find_spec("services.api._app_bootstrap")
    assert _RefuseAppImport().find_spec("json") is None
    assert issubclass(SandboxViolation, BaseException)
    assert not issubclass(SandboxViolation, Exception)  # no fail-open handler eats it


class _FakeS3:
    def __init__(self):
        self.got = []

    def put_object(self, **_kw):
        raise AssertionError("a write reached the object store")

    def get_object(self, **kw):
        self.got.append(kw)
        return {"Body": io.BytesIO(b"x")}


def test_object_store_writes_are_recorded_not_sent():
    import threading

    raw, ledger = _FakeS3(), {"put_object_skipped": 0, "put_bytes_skipped": 0}
    guarded = _ReadOnlyS3(raw, ledger, threading.Lock())
    assert guarded.put_object(Bucket="b", Key="k", Body=b"abcd") == {}
    assert ledger == {"put_object_skipped": 1, "put_bytes_skipped": 4}
    assert guarded.get_object(Bucket="b", Key="k")["Body"].read() == b"x"
    with pytest.raises(SandboxViolation):
        guarded.delete_object(Bucket="b", Key="k")


def _png(text: str) -> bytes:
    from PIL import Image, ImageDraw

    image = Image.new("RGB", (240, 60), "white")
    ImageDraw.Draw(image).text((8, 20), text, fill="black")
    out = io.BytesIO()
    image.save(out, format="PNG")
    return out.getvalue()


def test_ref_door_serves_staged_bytes_inside_the_tenant_scope_only():
    from services.runtime.object_refs import RefError

    sandbox, body = Sandbox(), _png("DH-0001 TEST")
    item = read_jsonl(FIXTURES / "items.jsonl")[0]
    ref = run.golden_ref(item)
    with sandbox.item(ref, body) as calls:
        assert sandbox._read_ref_bytes(ref, max_bytes=10**6,
                                       extra={"tenant_id": item["tenant"]}) == body
        with pytest.raises(RefError):
            sandbox._read_ref_bytes(ref, max_bytes=10**6, extra={"tenant_id": "other"})
        with pytest.raises(RefError):
            sandbox._read_ref_bytes(ref, max_bytes=10, extra={"tenant_id": item["tenant"]})
        sandbox._record_call(feature="kb.ocr", status="success", latency_ms=7,
                             input_tokens=3, output_tokens=2)
    assert calls == [{"feature": "kb.ocr", "status": "success", "error_code": None,
                      "latency_ms": 7, "in": 3, "out": 2}]
    with pytest.raises(RefError):
        sandbox._read_ref_bytes(ref, max_bytes=10**6, extra={"tenant_id": item["tenant"]})


def test_runner_feeds_the_ocr_text_to_extract_with_the_pack_fields(monkeypatch):
    """Runner plumbing on a Pillow image: bytes through the ref door, OCR text as
    ``cross_text``, the pack step's fields, every model call recorded per image."""
    from services.runtime.operations import _ref_document
    from services.runtime.operations import extract as extract_op

    sandbox, body = Sandbox(), _png("DH-0001 1.250.000d")
    item = read_jsonl(FIXTURES / "items.jsonl")[0]
    seen = {}

    def fake_read(data, params, ctx):
        seen["bytes"] = sandbox._read_ref_bytes(data[0]["ref"], max_bytes=10**6,
                                                extra=ctx.extra)
        sandbox._record_call(feature="kb.ocr", status="success", latency_ms=5,
                             input_tokens=1, output_tokens=1)
        return {"content_kind": "document", "text": "DH-0001", "metadata": {}}

    async def fake_extract(params, data, ctx):
        seen["params"] = params
        return {"data": {"order_code": "DH0001"}, "evidence": {}, "validation": {}}

    monkeypatch.setattr(_ref_document, "read_document", fake_read)
    monkeypatch.setattr(extract_op, "execute", fake_extract)
    sandbox.raw_s3 = type("S3", (), {"get_object": lambda self, **kw: {
        "Body": io.BytesIO(body)}})()
    fields = [{"name": "order_code", "type": "code"}]
    runner = run.Runner(sandbox, golden_uri="s3://bucket/ocr-golden/v1/", input_kind="shrunk",
                        run_id="t", fields_for={item["pack_workflow"]: {
                            "pack": "p.json", "version": "1", "step_id": "s", "fields": fields}})
    rec = runner.one(item)
    assert seen["bytes"] == body
    assert seen["params"] == {"fields": fields, "cross_text": "DH-0001"}
    assert rec["extraction"]["data"] == {"order_code": "DH0001"}
    assert [c["feature"] for c in rec["calls"]] == ["kb.ocr"]
    assert rec["pack"] == {"pack": "p.json", "version": "1", "step_id": "s"}


@pytest.mark.parametrize("binds,codes,expected", [
    (True, ["DH-0001", "DH-0002"], ["DH-0001", "DH-0002"]),  # mirrors s02d of the W2 pack
    (True, None, []),  # an item without ticket codes: an empty list, as the pack binds
    (False, ["DH-0001"], None),  # a step that binds none: never sent
])
def test_runner_passes_the_ticket_codes_as_code_candidates(monkeypatch, binds, codes, expected):
    """#2823 T-5c (R-5 source c): the item's ``ticket_codes`` reach op ``extract`` as
    ``code_candidates`` exactly when the pack step binds that input."""
    from services.runtime.operations import _ref_document
    from services.runtime.operations import extract as extract_op

    sandbox = Sandbox()
    item = {**read_jsonl(FIXTURES / "items.jsonl")[0]}
    if codes is not None:
        item["ticket_codes"] = codes
    seen = {}

    async def fake_extract(params, data, ctx):
        seen["params"] = params
        return {"data": {}, "evidence": {}, "validation": {}}

    monkeypatch.setattr(_ref_document, "read_document", lambda data, params, ctx: {
        "content_kind": "document", "text": "DH-0001", "metadata": {}})
    monkeypatch.setattr(extract_op, "execute", fake_extract)
    sandbox.raw_s3 = type("S3", (), {"get_object": lambda self, **kw: {
        "Body": io.BytesIO(_png("DH-0001"))}})()
    spec = {"pack": "p.json", "version": "1", "step_id": "s", "code_candidates": binds,
            "fields": [{"name": "order_code", "type": "code"}]}
    run.Runner(sandbox, golden_uri="s3://bucket/ocr-golden/v1/", input_kind="shrunk",
               run_id="t", fields_for={item["pack_workflow"]: spec}).one(item)
    assert seen["params"].get("code_candidates") == expected
    assert ("code_candidates" in seen["params"]) is binds


def test_runner_refuses_more_than_four_calls_in_flight(tmp_path):
    assert run.main(["--golden", "s3://b/p/", "--golden-dir", str(tmp_path / "g"),
                     "--out", str(tmp_path / "o"), "--concurrency", "5"]) == 2


def test_read_only_store_refuses_writes(pg_store):
    import psycopg

    store = ReadOnlyStore(pg_store.dsn)
    store.assert_read_only()
    with store._conn() as con, pytest.raises(psycopg.errors.ReadOnlySqlTransaction):
        store._exec(con, "INSERT INTO tenant_config (tenant_id, key, value) VALUES (?,?,?)",
                    ("t", "k", "v"))


# ── K5: the operational query, on a real PG clone ───────────────────────────


def _seed_k5(pg_store) -> None:
    # the STORED shape of a published version: the skill ref sits under ``config``
    definition = {"steps": [{"id": "s02b_image_ocr",
                             "config": {"skill_ref": {"skill_id": "document_text_extract"}}},
                            {"id": "s06c_decision", "config": {"skill_ref": {"skill_id": "rule"}}}]}
    with pg_store._conn() as c:
        for wf in ("wf_ams_inc_03_1.tenant_test", "wf_other_flow.tenant_test"):
            pg_store._exec(c, "INSERT INTO workflows (id, name, tenant_id, definition_json) "
                              "VALUES (?,?,?,?)", (wf, wf, "tenant_test",
                                                   pg_store._json(definition)))
            pg_store._exec(c, "INSERT INTO workflow_versions (id, workflow_id, tenant_id, "
                              "version, definition_json) VALUES (?,?,?,?,?)",
                           (f"v-{wf}", wf, "tenant_test", "1.0.0", pg_store._json(definition)))
        runs = [  # run, workflow, age days, image step status, outputs of the other step
            ("r-unconfirmed", "wf_ams_inc_03_1.tenant_test", 1, "succeeded",
             {"decisions": [{"check_id": "read_unconfirmed"}]}),
            ("r-unread", "wf_ams_inc_03_1.tenant_test", 2, "succeeded",
             {"rows_derived": [{"ocr_unread": [{"file": "a.png"}]}]}),
            ("r-clean", "wf_ams_inc_03_1.tenant_test", 3, "succeeded",  # an object / null
             {"rows_derived": [{"ocr_unread": []}],                     # ocr_unread is no
              "column_formats": {"ocr_unread": {"kind": "list"}},       # unread image
              "other": {"ocr_unread": None}}),
            ("r-skipped", "wf_ams_inc_03_1.tenant_test", 4, "skipped",
             {"decisions": [{"check_id": "read_unconfirmed"}]}),
            ("r-old", "wf_ams_inc_03_1.tenant_test", 40, "succeeded",
             {"decisions": [{"check_id": "read_unconfirmed"}]}),
            ("r-not-ams", "wf_other_flow.tenant_test", 1, "succeeded",
             {"decisions": [{"check_id": "read_unconfirmed"}]}),
        ]
        for run_id, wf, age, status, outputs in runs:
            pg_store._exec(c, "INSERT INTO runs (run_id, tenant_id, workflow_id, "
                              "workflow_version_id, status, started_at) VALUES "
                              "(?,?,?,?,'succeeded', now() - make_interval(days => ?))",
                           (run_id, "tenant_test", wf, f"v-{wf}", age))
            ocr_step = "s02b_image_ocr[0]" if run_id == "r-unread" else "s02b_image_ocr"
            pg_store._exec(c, "INSERT INTO run_steps (run_id, tenant_id, step_id, step_type, "
                              "status, outputs_json) VALUES (?,?,?,?,?,?)",
                           (run_id, "tenant_test", ocr_step, "ai_generated", status,
                            pg_store._json({"items": []})))
            pg_store._exec(c, "INSERT INTO run_steps (run_id, tenant_id, step_id, step_type, "
                              "status, outputs_json) VALUES (?,?,?,?,?,?)",
                           (run_id, "tenant_test", "s06c_decision", "ai_generated",
                            "succeeded", pg_store._json(outputs)))


def test_k5_counts_held_ams_runs_with_an_image_ocr_step(pg_store):
    _seed_k5(pg_store)
    result = report.run_k5(30, store=ReadOnlyStore(pg_store.dsn))
    rows = {r["workflow"]: r for r in result["rows"]}
    every = rows["ALL"]
    assert every["ams_runs"] == 4                 # r-old is outside the window
    assert every["runs_with_image_ocr"] == 3      # r-skipped never ran its OCR step
    assert (every["read_unconfirmed"], every["ocr_unread"], every["held"]) == (1, 1, 2)
    assert every["rate"] == 0.6667
    assert set(rows) == {"ALL", "wf_ams_inc_03_1"}


# ── report + compare ─────────────────────────────────────────────────────────


def test_report_and_compare_flag_a_screen_type_losing_more_than_one_field(tmp_path):
    golden = _golden(tmp_path)
    a = _run_dir(tmp_path, _perfect_records())
    sc.main(["--golden", str(golden), "--run", str(a)])
    worse = _perfect_records()
    worse[0]["ocr_text"] = "nothing readable"
    b = tmp_path / "b"
    b.mkdir()
    (b / "results.jsonl").write_text("".join(json.dumps(x) + "\n" for x in worse))
    sc.main(["--golden", str(golden), "--run", str(b)])
    assert report.main(["--run", str(b)]) == 0
    page = (b / "report.html").read_text(encoding="utf-8")
    assert "TRƯỢT" in page and sc.HELDOUT_NOTE in page
    assert "DH-0001" not in page                  # counts only, never label values
    diff = report.compare(_scores(a), _scores(b))
    rsa = next(d for d in diff["doc_types"] if d["doc_type"] == "rsa_order_detail")
    assert (rsa["lost"], rsa["over_limit"]) == (3, True)
    k4 = next(r for r in diff["metrics"] if r["metric"] == "k4_ocr_recall")
    assert k4["better"] is False
    assert report.main(["--compare", str(a), str(b)]) == 0
    assert (b / "compare.html").is_file()
