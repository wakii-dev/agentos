"""Spec platform-feedback T-5 — ``runtime/feedback`` rules on real PostgreSQL.

* every status pair: legal (AD-5) ⇒ applied + ``status_changed`` event, illegal ⇒
  :class:`FeedbackConflict` and nothing written;
* keyset cursor: no skip / no repeat, malformed ⇒ 422 error;
* isolation: reporter sees only their own (tenant AND sub), triage sees all;
* redaction before storage (contacts masked, UI labels kept; context = a CLOSED schema
  (the client's keys only, typed, console entries exactly {level, message, at}; else 422),
  then every string redacted by VALUE, only safe-token build / locale + {w,h} viewport kept);
  validation of context / text;
* one closed rule for both reply doors; orphan objects counted on every failure;
* list rows are ``FeedbackSummary`` (no ``context``);
* the domain vocabulary mirrors the DB CHECKs (``_status_vocab``).
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import MagicMock, patch
from uuid import uuid4

import pytest

from services.runtime import feedback as fb
from services.runtime.feedback import store as fb_store
from services.runtime.migrations import _status_vocab as vocab

TENANT = "fptshop"
OTHER_TENANT = "long_chau"
FAKE_EMAIL = "user" + "@" + "example.com"
FAKE_PHONE = "09" + "00000000"
UI_LABELS = "Bấm Lưu thì Màn Hình Phê Duyệt Hóa Đơn treo"
USER_AGENT = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/130.0 Safari/537.36")
TRIAGE = fb_store.Viewer(sub="svc.ai-team", tenant_id=None, is_triage=True)


def _seed(store, *, status: str = "received", tenant: str = TENANT, reporter: str = "alice",
          created_at: datetime | None = None) -> str:
    """Insert one report directly (no redaction / objects) — rules under test only."""
    feedback_id = f"fb_{uuid4().hex[:16]}"
    when = created_at or store._now()
    with store._conn() as c:
        seq = store._fetchone(c, "SELECT nextval('platform_feedback_code_seq') AS n")
        store._exec(
            c,
            "INSERT INTO platform_feedback (feedback_id, code, tenant_id, reporter_sub, "
            "category, severity, status, description, context, created_at, updated_at) "
            "VALUES (%s,%s,%s,%s,'bug','minor',%s,'mô tả','{}',%s,%s)",
            (feedback_id, f"FB-{int(dict(seq)['n']):04d}", tenant, reporter, status,
             when, when))
    return feedback_id


def _status(store, feedback_id: str) -> str:
    with store._conn() as c:
        row = store._fetchone(c, "SELECT status FROM platform_feedback WHERE feedback_id = %s",
                              (feedback_id,))
    return dict(row)["status"]


def _events(store, feedback_id: str) -> list[dict]:
    with store._conn() as c:
        rows = store._fetchall(
            c, "SELECT actor_kind, kind, from_status, to_status, body FROM "
               "platform_feedback_events WHERE feedback_id = %s ORDER BY created_at, event_id",
            (feedback_id,))
    return [dict(r) for r in rows]


# ── vocabulary ───────────────────────────────────────────────────────────────

@pytest.mark.parametrize("table,column,mirror", [
    ("platform_feedback", "category", fb.CATEGORIES),
    ("platform_feedback", "severity", fb.SEVERITIES),
    ("platform_feedback", "status", fb.STATUSES),
    ("platform_feedback_events", "actor_kind", fb.ACTOR_KINDS),
    ("platform_feedback_events", "kind", fb.EVENT_KINDS),
    ("platform_feedback_attachments", "kind", fb.ATTACHMENT_KINDS),
    ("platform_feedback_attachments", "status", fb.ATTACHMENT_STATUSES),
])
def test_the_domain_vocabulary_mirrors_the_db_check(table, column, mirror):
    assert vocab.values(table, column) == mirror


def test_the_transition_table_only_names_known_statuses():
    assert set(fb.TRANSITIONS) == set(fb.STATUSES)
    for source, targets in fb.TRANSITIONS.items():
        assert source not in targets and set(targets) <= set(fb.STATUSES)
    assert fb.TRANSITIONS["closed"] == ("triaging",)


# ── transitions (AD-5) ───────────────────────────────────────────────────────

@pytest.mark.parametrize("source", fb.STATUSES)
def test_every_status_pair_is_legal_or_a_conflict(pg_store, source):
    for target in fb.STATUSES:
        if target == source:
            continue
        feedback_id = _seed(pg_store, status=source)
        if target in fb.TRANSITIONS[source]:
            out = fb_store.patch(pg_store, feedback_id, actor_sub="svc.ai-team",
                                 changes={"status": target})
            assert out["status"] == target, (source, target)
            assert _events(pg_store, feedback_id) == [
                {"actor_kind": "team", "kind": "status_changed", "from_status": source,
                 "to_status": target, "body": None}]
        else:
            with pytest.raises(fb.FeedbackConflict):
                fb_store.patch(pg_store, feedback_id, actor_sub="svc.ai-team",
                               changes={"status": target})
            assert _status(pg_store, feedback_id) == source, (source, target)
            assert _events(pg_store, feedback_id) == []


def test_patch_sets_and_clears_the_phase_two_placeholders(pg_store):
    feedback_id = _seed(pg_store)
    out = fb_store.patch(pg_store, feedback_id, actor_sub="t",
                         changes={"ai_category": "ui", "jira_key": "AIX-1"})
    assert (out["ai_category"], out["jira_key"], out["status"]) == ("ui", "AIX-1", "received")
    out = fb_store.patch(pg_store, feedback_id, actor_sub="t", changes={"jira_key": None})
    assert out["jira_key"] is None and out["ai_category"] == "ui"
    with pytest.raises(fb.FeedbackValidationError):
        fb_store.patch(pg_store, feedback_id, actor_sub="t", changes={})
    with pytest.raises(fb.FeedbackValidationError):
        fb_store.patch(pg_store, feedback_id, actor_sub="t", changes={"status": None})


def test_a_team_reply_on_patch_is_redacted_and_follows_the_status_move(pg_store):
    feedback_id = _seed(pg_store)
    fb_store.patch(pg_store, feedback_id, actor_sub="t",
                   changes={"status": "need_info", "reply": f"Gửi lại cho {FAKE_EMAIL}"})
    events = _events(pg_store, feedback_id)
    assert [(e["kind"], e["actor_kind"]) for e in events] == [
        ("status_changed", "team"), ("reply", "team")]
    assert FAKE_EMAIL not in events[1]["body"]


def test_unknown_report_is_not_found(pg_store):
    with pytest.raises(fb.FeedbackNotFound):
        fb_store.patch(pg_store, "fb_missing", actor_sub="t", changes={"status": "closed"})


# ── replies ──────────────────────────────────────────────────────────────────

def test_a_reporter_reply_on_need_info_reopens_triage(pg_store):
    feedback_id = _seed(pg_store, status="need_info")
    viewer = fb_store.Viewer(sub="alice", tenant_id=TENANT)
    event = fb_store.add_reply(pg_store, feedback_id, viewer, body="đây")
    assert event["actor_kind"] == "reporter" and event["kind"] == "reply"
    assert _status(pg_store, feedback_id) == "triaging"
    assert [(e["actor_kind"], e["kind"], e["to_status"]) for e in _events(
        pg_store, feedback_id)] == [("reporter", "reply", None),
                                    ("system", "status_changed", "triaging")]


def test_a_team_reply_does_not_move_the_status(pg_store):
    feedback_id = _seed(pg_store, status="need_info")
    event = fb_store.add_reply(pg_store, feedback_id, TRIAGE, body="đã nhận")
    assert event["actor_kind"] == "team"
    assert _status(pg_store, feedback_id) == "need_info"


def test_a_reply_to_closed_is_a_conflict(pg_store):
    feedback_id = _seed(pg_store, status="closed")
    with pytest.raises(fb.FeedbackConflict):
        fb_store.add_reply(pg_store, feedback_id, TRIAGE, body="x")
    assert _events(pg_store, feedback_id) == []


def test_a_patch_reply_to_closed_is_the_same_conflict_unless_it_reopens(pg_store):
    feedback_id = _seed(pg_store, status="closed")
    with pytest.raises(fb.FeedbackConflict):
        fb_store.patch(pg_store, feedback_id, actor_sub="t", changes={"reply": "x"})
    with pytest.raises(fb.FeedbackConflict):   # "closed" again is no reopening move
        fb_store.patch(pg_store, feedback_id, actor_sub="t",
                       changes={"status": "closed", "reply": "x"})
    assert _events(pg_store, feedback_id) == []
    out = fb_store.patch(pg_store, feedback_id, actor_sub="t",
                         changes={"status": "triaging", "reply": "mở lại"})
    assert out["status"] == "triaging"
    assert [e["kind"] for e in _events(pg_store, feedback_id)] == ["status_changed", "reply"]


def test_a_report_closed_under_a_reply_counts_orphans_not_a_db_failure():
    """Closed between the pre-check and the locked re-read (no DB needed)."""
    open_row = {"feedback_id": "fb_1", "tenant_id": TENANT, "reporter_sub": "alice",
                "status": "triaging"}
    keys = {"fba_1": "tenants/fptshop/feedback/fb_1/fba_1-s.png"}
    with patch.object(fb_store, "_load", side_effect=[open_row, {**open_row, "status": "closed"}]), \
            patch.object(fb_store.attachments, "put_all", return_value=keys), \
            patch.object(fb_store.attachments, "record_orphans") as orphans, \
            pytest.raises(fb.FeedbackConflict):
        fb_store.add_reply(MagicMock(), "fb_1", TRIAGE, body="x")
    orphans.assert_called_once_with("fb_1", keys, "report closed before the reply was saved")


# ── isolation + cursor ───────────────────────────────────────────────────────

def test_the_reporter_sees_only_their_own_reports(pg_store):
    mine = _seed(pg_store, reporter="alice")
    _seed(pg_store, reporter="bob")
    _seed(pg_store, reporter="alice", tenant=OTHER_TENANT)   # same sub, other tenant
    items, _cursor, _more = fb_store.list_mine(pg_store, TENANT, "alice")
    assert [i["feedback_id"] for i in items] == [mine]
    for viewer in (fb_store.Viewer(sub="bob", tenant_id=TENANT),
                   fb_store.Viewer(sub="alice", tenant_id=OTHER_TENANT),
                   fb_store.Viewer(sub="alice", tenant_id=None)):
        with pytest.raises(fb.FeedbackNotFound):
            fb_store.detail(pg_store, mine, viewer)
    assert fb_store.detail(pg_store, mine, TRIAGE)["feedback"]["feedback_id"] == mine
    every, _c, _m = fb_store.list_triage(pg_store)
    assert len(every) == 3
    assert all(set(i) == set(fb_store.SUMMARY_COLUMNS) for i in every + items)
    assert "context" not in fb_store.SUMMARY_COLUMNS
    assert len(fb_store.list_triage(pg_store, tenant_id=OTHER_TENANT)[0]) == 1


def test_the_keyset_cursor_neither_skips_nor_repeats(pg_store):
    base = datetime(2026, 11, 1, tzinfo=timezone.utc)
    ids = [_seed(pg_store, created_at=base + timedelta(minutes=i)) for i in range(5)]
    seen, cursor = [], None
    while True:
        items, cursor, more = fb_store.list_mine(pg_store, TENANT, "alice", cursor=cursor,
                                                 limit=2)
        seen += [i["feedback_id"] for i in items]
        if not more:
            assert cursor is None
            break
    assert seen == list(reversed(ids))


def test_a_malformed_cursor_or_filter_is_a_validation_error(pg_store):
    with pytest.raises(fb.FeedbackValidationError):
        fb_store.list_mine(pg_store, TENANT, "alice", cursor="%%%not-base64")
    with pytest.raises(fb.FeedbackValidationError):
        fb_store.list_triage(pg_store, status="open")
    with pytest.raises(fb.FeedbackValidationError):
        fb_store.list_triage(pg_store, category="other")


# ── create: validation + redaction ───────────────────────────────────────────

def test_create_redacts_description_and_context_strings(pg_store):
    out = fb_store.create(
        pg_store, TENANT, reporter_sub="alice", category="bug", severity="blocker",
        description=f"Liên hệ {FAKE_EMAIL} / {FAKE_PHONE}",
        context={"route": "/kb", "viewport": {"w": 1280, "h": 720},
                 "console": [{"level": "warn", "message": f"to {FAKE_EMAIL}",
                              "at": "2026-11-03T10:15:30.123Z"}]})
    assert FAKE_EMAIL not in out["description"] and FAKE_PHONE not in out["description"]
    assert FAKE_EMAIL not in str(out["context"])
    assert out["context"]["viewport"] == {"w": 1280, "h": 720}
    assert _events(pg_store, out["feedback_id"]) == [
        {"actor_kind": "reporter", "kind": "created", "from_status": None,
         "to_status": "received", "body": None}]


@pytest.mark.parametrize("context", [
    [1, 2], {"console": "x"}, {"console": [{}] * (fb.MAX_CONSOLE_ENTRIES + 1)},
    {"url": "x" * (fb.MAX_CONTEXT_BYTES + 1)}, {"url": "a\x00b"},
])
def test_a_bad_context_is_refused(context):
    with pytest.raises(fb.FeedbackValidationError):
        fb_store.validate_context(context)


def test_a_bad_field_stores_nothing(pg_store):
    for over in ({"category": "x"}, {"severity": "x"}, {"description": ""},
                 {"description": "x" * (fb.MAX_DESCRIPTION + 1)}):
        args = {"category": "bug", "severity": "minor", "description": "ok", **over}
        with pytest.raises(fb.FeedbackValidationError):
            fb_store.create(pg_store, TENANT, reporter_sub="alice", **args)
    assert fb_store.list_triage(pg_store)[0] == []


# ── redaction policy (pure — review pass 1 finding 1) ────────────────────────

def test_ui_labels_survive_while_contacts_are_masked():
    from services.runtime.feedback.redaction import redact_text
    assert redact_text(UI_LABELS) == UI_LABELS
    # The NER PERSON layer obeys mask_names too (it tags this English label a person).
    assert redact_text("Error in Hoang Anh Approval screen") == \
        "Error in Hoang Anh Approval screen"
    out = redact_text(f"{UI_LABELS}; gửi {FAKE_EMAIL} hoặc gọi {FAKE_PHONE}")
    assert out.startswith(UI_LABELS + "; gửi «")
    assert FAKE_EMAIL not in out and FAKE_PHONE not in out


FAKE_CCCD = "079" + "123456789"


def test_context_strings_are_redacted_by_value_not_exempted_by_key():
    """Review pass 2 finding 1: a CCCD in an HR path / an email in a query is masked."""
    from services.runtime.feedback.redaction import redact_context
    url = f"https://p/hr/nv/{FAKE_CCCD}?ref={FAKE_EMAIL}"
    ctx = {"url": url, "route": f"/hr/nv/{FAKE_CCCD}",
           "user_agent": f"{USER_AGENT} {FAKE_EMAIL}",
           "console": [{"level": "error", "message": f"Workflow Detail Page {FAKE_EMAIL}",
                        "at": "2026-11-03T10:15:30.123Z"}]}
    assert fb_store.validate_context(ctx) is ctx
    out = redact_context(ctx)
    assert out["url"].startswith("https://p/hr/nv/«CCCD_") and "?ref=«EMAIL_ADDRESS_" in out["url"]
    assert FAKE_CCCD not in str(out) and FAKE_EMAIL not in str(out)
    assert out["route"].startswith("/hr/nv/«CCCD_")
    assert out["user_agent"].startswith(USER_AGENT + " «")
    assert out["console"][0]["message"].startswith("Workflow Detail Page «")


def test_browser_string_build_locale_and_viewport_survive():
    """Contact-only policy leaves a real Chrome/Edge browser string and UI paths intact."""
    from services.runtime.feedback.redaction import redact_context
    edge = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like "
            "Gecko) Chrome/131.0.0.0 Safari/537.36 Edg/131.0.0.0")
    for browser in (USER_AGENT, edge):
        # A numeric build stamp is a SAFE_TOKEN ⇒ kept (it is not PII); the same
        # digits in free text would become «TAXID_n».
        for build in ("index-AbC123.js", "2026110412", "dev"):
            ctx = {"url": "https://portal.example/workflows/wf_0a1b2c3d?tab=runs",
                   "route": "/workflows/wf_0a1b2c3d", "user_agent": browser,
                   "app_build": build, "locale": "vi-VN", "viewport": {"w": 1440, "h": 900},
                   "timestamp": "2026-11-03T10:15:30.123Z"}
            assert redact_context(ctx) == ctx, (browser, build)


@pytest.mark.parametrize("key", ["app_build", "locale"])
def test_a_build_or_locale_that_is_not_a_safe_token_is_redacted_as_free_text(key):
    from services.runtime.feedback.redaction import redact_context
    assert redact_context({key: "2026110412"})[key] == "2026110412"   # safe token
    for value in (f"v1 {FAKE_EMAIL}", f"{FAKE_EMAIL}", f"x+{FAKE_CCCD}"):
        out = redact_context({key: value})
        assert FAKE_EMAIL not in str(out) and FAKE_CCCD not in str(out), value


#: The shape ``collectContext()`` sends — ONE fixture shared with the FE (review pass 4,
#: finding 3): ``diagnostics.test.ts`` asserts ``collectContext()`` emits exactly these
#: keys (top-level and per console entry), this file asserts the server admits them.
#: A new FE key without a server allowlist change fails one side.
CONTEXT_FIXTURE = (Path(__file__).resolve().parents[1] / "ui-v2" / "src" / "components"
                   / "feedback" / "__fixtures__" / "feedback-context.sample.json")
CLIENT_CONTEXT = json.loads(CONTEXT_FIXTURE.read_text(encoding="utf-8"))


def test_the_shared_fixture_is_the_server_schema():
    from services.runtime.feedback.redaction import CONSOLE_ENTRY_FIELDS, CONTEXT_FIELDS
    assert set(CLIENT_CONTEXT) == CONTEXT_FIELDS
    assert CLIENT_CONTEXT["console"] and all(
        set(entry) == CONSOLE_ENTRY_FIELDS for entry in CLIENT_CONTEXT["console"])


def test_the_real_client_context_passes_validation_and_survives_redaction():
    """Review pass 3 finding 2: the closed schema must admit the browser client's output."""
    from services.runtime.feedback.redaction import redact_context
    assert fb_store.validate_context(CLIENT_CONTEXT) is CLIENT_CONTEXT
    assert redact_context(CLIENT_CONTEXT) == CLIENT_CONTEXT
    # The client may also send an empty console / blank build / headless 0x0 viewport.
    edge = {**CLIENT_CONTEXT, "console": [], "app_build": "", "locale": "",
            "viewport": {"w": 0, "h": 0}}
    assert fb_store.validate_context(edge) is edge
    partial = {"route": "/x"}   # every key is optional
    assert fb_store.validate_context(partial) is partial


_ENTRY = {"level": "error", "message": "x", "at": "2026-11-03T10:15:30.123Z"}


@pytest.mark.parametrize("context", [
    # review pass 3 finding 2: PII in a dict KEY / as a JSON NUMBER under an unknown key
    {"note": {FAKE_EMAIL: "x", "cccd": int(FAKE_CCCD)}},
    {FAKE_EMAIL: "x"}, {"phone": int(FAKE_PHONE)}, {"extra": "x"},
    # system keys of the wrong type (review pass 2)
    {"url": "https://p/x", "user_agent": {"note": f"call {FAKE_PHONE} {FAKE_EMAIL}"}},
    {"url": ["https://p/x"]}, {"route": 1}, {"user_agent": None},
    {"timestamp": 1730628930}, {"app_build": {"any": "shape"}}, {"locale": 1},
    {"viewport": {"w": 1, "h": 2, "note": FAKE_EMAIL}}, {"viewport": {"w": "1", "h": 2}},
    {"viewport": {"w": True, "h": 2}}, {"viewport": [1, 2]}, {"viewport": "1440x900"},
    {"viewport": {"w": 10 ** 30, "h": 2}}, {"viewport": {"w": -1, "h": 2}},
    {"viewport": {"w": 100_001, "h": 2}}, {"viewport": {"w": 1.5, "h": 2}},
    # console entries outside {level ∈ error|warn, message: str, at: str}
    {"console": [{**_ENTRY, "cccd": int(FAKE_CCCD)}]}, {"console": [{**_ENTRY, FAKE_EMAIL: 1}]},
    {"console": [{"level": "error", "message": "x"}]}, {"console": [{**_ENTRY, "level": "info"}]},
    {"console": [{**_ENTRY, "message": int(FAKE_PHONE)}]}, {"console": [{**_ENTRY, "at": 1}]},
    {"console": [{**_ENTRY, "message": {"k": "v"}}]}, {"console": ["plain string"]},
    {"console": [_ENTRY, [1]]},
])
def test_anything_outside_the_client_schema_is_a_validation_error(context):
    """Unknown keys, wrong types, out-of-range viewport, malformed console ⇒ 422."""
    with pytest.raises(fb.FeedbackValidationError):
        fb_store.validate_context(context)


def _compact_bytes(context: dict) -> int:
    """What the browser measures: ``JSON.stringify`` ⇒ compact separators, UTF-8."""
    return len(json.dumps(context, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))


def _context_of_exactly(size: int) -> dict:
    """32 console entries (the near-cap shape of review pass 4 finding 1), padded so the
    compact JSON is exactly ``size`` bytes."""
    ctx = {**CLIENT_CONTEXT, "console": [
        {"level": "error", "message": "m" * 1900, "at": "2026-11-03T10:15:30.123Z"}
        for _ in range(32)]}
    ctx["route"] += "r" * (size - _compact_bytes(ctx))
    assert _compact_bytes(ctx) == size
    return ctx


def test_a_compact_context_of_exactly_the_cap_passes_and_one_byte_more_is_a_422():
    """Review pass 4 finding 1: the store measures the bytes the client sent, compact."""
    from services.api._feedback_forms import parse_context
    at_cap = _context_of_exactly(fb.MAX_CONTEXT_BYTES)
    raw = json.dumps(at_cap, ensure_ascii=False, separators=(",", ":"))
    assert parse_context(raw) == at_cap
    assert fb_store.validate_context(at_cap) is at_cap
    with pytest.raises(fb.FeedbackValidationError):
        fb_store.validate_context(_context_of_exactly(fb.MAX_CONTEXT_BYTES + 1))


@pytest.mark.parametrize("context", [
    {"route": "/x\ud83d"},
    {"console": [{"level": "error", "message": "boom \ud83d", "at": "t"}]},
    {"user_agent": "\udc00 tail"},
])
def test_a_lone_surrogate_in_the_context_is_a_422_not_a_500(context):
    """Review pass 4 finding 2: ``"\\ud83d"`` decodes but has no UTF-8 form."""
    from services.api._feedback_forms import parse_context
    decoded = parse_context(json.dumps(context))       # escaped form, as JSON.stringify sends
    with pytest.raises(fb.FeedbackValidationError) as err:
        fb_store.validate_context(decoded)
    assert err.value.code == "FEEDBACK_INVALID"
    raw = json.dumps(context, ensure_ascii=False)       # raw lone surrogate in the field
    with pytest.raises(fb.FeedbackValidationError) as err:
        parse_context(raw)
    assert err.value.code == "FEEDBACK_INVALID"


def test_a_redactor_error_propagates():
    from services.runtime.feedback import redaction
    with patch.object(redaction.Redactor, "redact", side_effect=RuntimeError("boom")), \
            pytest.raises(RuntimeError):
        redaction.redact_text("x")


# ── object store partial failure (pure — review pass 1 finding 5) ────────────

def test_a_partial_object_store_failure_counts_the_written_objects_as_orphans():
    from services.api.routes_uploads import ObjectStoreWriteError
    from services.runtime.feedback import attachments as fb_files
    files = fb_files.prepare([fb_files.IncomingFile(f"s{i}.png", "image/png",
                                                    b"\x89PNG\r\n\x1a\nxx") for i in range(3)])
    written = []

    def store_upload(*, key_prefix, safe_name, content, content_type):
        if len(written) == 2:
            raise ObjectStoreWriteError("minio down")
        written.append(f"{key_prefix}{safe_name}")
        return written[-1]

    with patch("services.api.routes_uploads._store_upload_to_object_store", store_upload), \
            patch.object(fb_files, "count") as counter, \
            pytest.raises(fb.FeedbackStorageUnavailable):
        fb_files.put_all(TENANT, "fb_1", files)
    orphan_calls = [c for c in counter.call_args_list
                    if c.args[0] == "agentos_feedback_orphan_objects_total"]
    assert len(orphan_calls) == 2 == len(written)


# ── file classification (pure) ───────────────────────────────────────────────

@pytest.mark.parametrize("name,declared,content,expected", [
    ("a.png", "image/png", b"\x89PNG\r\n\x1a\nxx", ("image/png", "screenshot")),
    ("a.JPG", "image/jpeg", b"\xff\xd8\xffxx", ("image/jpeg", "screenshot")),
    ("a.gif", "", b"GIF89axx", ("image/gif", "screenshot")),
    ("a.webp", "image/webp", b"RIFF\x00\x00\x00\x00WEBPxx", ("image/webp", "screenshot")),
    ("a.webm", "video/webm;codecs=vp8", b"\x1a\x45\xdf\xa3xx", ("video/webm", "recording")),
    ("a.mp4", "video/mp4", b"\x00\x00\x00\x18ftypmp42", ("video/mp4", "recording")),
    ("a.json", "application/json", b'{"a": 1}', ("application/json", "file")),
    ("a.log", "text/x-log", "lỗi".encode(), ("text/plain", "file")),
])
def test_allowed_files_are_classified(name, declared, content, expected):
    from services.runtime.feedback.attachments import classify
    assert classify(name, declared, content) == expected


@pytest.mark.parametrize("name,declared,content", [
    ("a.svg", "image/svg+xml", b"<svg/>"), ("a.png", "image/png", b"GIF89a"),
    ("a.mp4", "video/webm", b"\x00\x00\x00\x18ftyp"), ("a.txt", "text/plain", b"\xff\xfe"),
    ("a.png", "image/png", b""), ("a", "", b"x"),
])
def test_disallowed_files_are_refused(name, declared, content):
    from services.runtime.feedback.attachments import classify
    with pytest.raises(fb.FeedbackValidationError):
        classify(name, declared, content)


@pytest.mark.parametrize("raw,expected", [("../x.png", "x.png"), ("a/b/c.log", "c.log")])
def test_file_names_keep_only_the_base_name(raw, expected):
    from services.runtime.feedback.attachments import safe_file_name
    assert safe_file_name(raw) == expected


@pytest.mark.parametrize("raw", ["", "..", ".env", "a\\b.png", "x\n.png", "a" * 201 + ".png"])
def test_bad_file_names_are_refused(raw):
    from services.runtime.feedback.attachments import safe_file_name
    with pytest.raises(fb.FeedbackValidationError):
        safe_file_name(raw)
