"""W1-02 person by team + evidence attachment (spec ams-inc-08-1-aegis R-10, R-12, R-13, AD-32,
AD-35, AD-36), offline on the W1 golden engine and helpers of ``test_s1_w1_pack``. No DB."""
from __future__ import annotations

import json

import pytest

from services.tests import _ams_lead
from services.tests import test_s1_w1_pack as base
from services.tests.test_s1_w1_pack import GOLDEN, PACK_PATH, TENANT, _pack, _table

#: Every Jira write W1-02 can make, in the order AD-35 requires after the approval.
W1_02_WRITES = ("jira_add_attachment", "jira_add_comment", "jira_update_issue", "jira_transition")
W1_02_FINISHED_STEPS = ["s05z_actor", "s06a_jira_add_attachment", "s06b_jira_add_comment",
                        "s06c_jira_update_issue", "s07a_jira_get_transitions"]
#: #2259 (spec ams-w1-02-single-card D-3): after the card W1-02 reads the ticket again and
#: names the actor (the Monitor now) before the first write.
W1_02_REREAD_CHAIN = ["s05_approval", "s05x_jira_get_issue", "s05y_monitor_email"]
W1_02_NARRATIVE = "s04_narrative"
EVIDENCE_REF = "minio://agentos-artifacts/tenants/long_chau/runs/r1/s/payment-evidence-r1.png"
EVIDENCE_FILE = "payment-evidence-r1.png"
EVIDENCE_REF_2 = "minio://agentos-artifacts/tenants/long_chau/runs/r1/browser/a2-outbound-call.png"
EVIDENCE_FILE_2 = "outbound-call-r1.png"
ANSWER_ICT21 = {"duedate": "2026-11-05", "labels": ["Oshin"], "customfield_10530": [{"id": "31017"}]}


@pytest.fixture(scope="module")
def definitions():
    from services.tests._golden_fake_engine import compile_workflows

    return compile_workflows(_pack(), TENANT)


def _score(definitions, golden, out, **kw):
    return base._score(definitions, golden, out, **kw)


def _w1_02_writes(definitions, tmp_path, monkeypatch, case_id: str, *, inputs: dict | None = None,
                  expect: dict | None = None, fail: str | None = None) -> list[tuple[str, dict]]:
    """``[(tool, arguments)]`` of the Jira writes one golden case makes, in call order, on the
    shared fake engine. ``inputs`` / ``expect`` overlay the case (``None`` removes the entry);
    ``fail`` = the tool answering an error."""
    from services.runtime.tools.mcp_client_hub import McpCallError
    from services.tests import _golden_fake_engine as fe

    lines = (GOLDEN / "wf_ams_w1_02.jsonl").read_text("utf-8").splitlines()
    case = next(c for c in map(json.loads, lines[1:]) if c["id"] == case_id)
    merged = {**case["trigger"]["inputs"], **(inputs or {})}
    case["trigger"]["inputs"] = {k: v for k, v in merged.items() if v is not None}
    decisions = {**case["expect"]["decisions"], **(expect or {})}
    case["expect"]["decisions"] = {k: v for k, v in decisions.items() if v is not None}
    golden = tmp_path / f"{case_id}.jsonl"
    golden.write_text("\n".join([lines[0], json.dumps(case, ensure_ascii=False)]) + "\n", "utf-8")
    seen: list[tuple[str, dict]] = []
    real = fe.GoldenMocks.run

    def run(self, server, tool, arguments, **kw):
        if tool == fail:
            raise McpCallError(f"{server}.{tool} báo lỗi (mẫu)")
        if tool in W1_02_WRITES:
            seen.append((tool, arguments))
        return real(self, server, tool, arguments, **kw)

    monkeypatch.setattr(fe.GoldenMocks, "run", run)
    rc, scores = _score(definitions, golden, tmp_path / f"{case_id}_out")
    assert rc == 0, [c for c in scores["cases"] if not c["strict"]]
    return seen


def _sent(writes: list[tuple[str, dict]], tool: str) -> dict:
    return next(args for name, args in writes if name == tool)


#: #2934: the AMS sheet row 5 / 6 sentence now opens every comment to the project team. The tests
#: that import ``_comment`` check the text AFTER it (verbatim team text, summary, note); the lead
#: itself is pinned by ``test_the_comment_opens_with_the_ams_sheet_sentence`` and
#: ``test_the_run_posts_the_ams_sheet_sentence_first`` (test_ams_2360).
AMS_LEAD = _ams_lead.AMS_LEAD
strip_ams_lead = _ams_lead.strip_ams_lead


def _comment_raw(writes: list[tuple[str, dict]]) -> str:
    return _sent(writes, "jira_add_comment")["comment_body"]


def _comment(writes: list[tuple[str, dict]]) -> str:
    return strip_ams_lead(_comment_raw(writes))


def _no_project_line(writes: list[tuple[str, dict]]) -> None:
    """#2335 (spec ams-use-case-contract R-6): the comment no longer carries the proposal line
    (PL · Chuỗi · Hạn xử lý · Người phụ trách · Epic) — the person is the Jira field, the reason
    a person was not assigned is ``skip_note`` on the card (``s02e.card_plan_note``)."""
    body = _comment(writes)
    assert "Người phụ trách" not in body and "Đề xuất của nhân viên số AgentOS" not in body


@pytest.mark.parametrize(("team", "person", "role"), [("ict", "VanLTB8", "SM team ICT"),
                                                      ("payment", "KhiemHT", "SM team Payment")])
def test_a_team_with_a_row_assigns_its_person_not_the_pl_person(definitions, tmp_path, monkeypatch,
                                                                team, person, role):
    """R-10: the PL of this case maps to DoanNT19; the team's person wins on the Jira field
    (#2335: the comment no longer names a person). No PL lookup ran, so no step can read the PL person."""
    writes = _w1_02_writes(definitions, tmp_path, monkeypatch, "no_team_no_evidence_stays_as_before",
                           inputs={"assignee_team": team},
                           expect={"outputs.s01_mapping.rows_mapped.0.assignee": None,
                                   "outputs.s02e_transform.rows_derived.0.fields":
                                       {**ANSWER_ICT21, "assignee": {"name": person}},
                                   "steps.s01_mapping.status": "skipped",
                                   "steps.s02c_team_pic.status": "succeeded",
                                   "calls.jira-files-write.jira_add_attachment": 0})
    _no_project_line(writes)
    assert role not in _comment(writes)  # the role detail is gone with the line (R-5 / R-6)
    assert "DoanNT19" not in str(writes)


@pytest.mark.parametrize(("team", "project", "reason_team"), [("ops", "FADS", "ops"),
                                                              ("ict", "TADS", "ict")])
def test_a_team_without_a_row_assigns_nobody_and_says_why(definitions, tmp_path, monkeypatch, team,
                                                          project, reason_team):
    """AD-32: declared team, no row for project + team ⇒ no assignee field, the comment names
    the reason, never the PL person (R-12)."""
    key = f"{project}-9233"
    case = "team_without_row_assigns_nobody_and_says_why"
    lines = (GOLDEN / "wf_ams_w1_02.jsonl").read_text("utf-8").splitlines()
    base = next(c for c in map(json.loads, lines[1:]) if c["id"] == case)
    base["trigger"]["inputs"].update(issue_key=key, project_key=project, assignee_team=team)
    record = base["mock"]["records"]["jira"][0]
    record["key"], record["outputs"]["jira_get_issue"]["key"] = key, key
    decisions = base["expect"]["decisions"]
    decisions.pop("outputs.s02e_transform.rows_derived.0.fields")
    decisions["outputs.s02e_transform.rows_derived.0.note_team"] = (
        f"chưa có người phụ trách đội {reason_team} của {project} trong Bảng tra cứu "
        "— không gán Người phụ trách")  # → skip_note → card_plan_note (the card, #2335)
    (tmp_path / "g.jsonl").write_text(
        "\n".join([lines[0], json.dumps(base, ensure_ascii=False)]) + "\n", "utf-8")
    from services.tests import _golden_fake_engine as fe

    seen: dict[str, dict] = {}
    real = fe.GoldenMocks.run

    def run(self, server, tool, arguments, **kw):
        seen[tool] = arguments
        return real(self, server, tool, arguments, **kw)

    monkeypatch.setattr(fe.GoldenMocks, "run", run)
    rc, scores = _score(definitions, tmp_path / "g.jsonl", tmp_path / "out")
    assert rc == 0, [c for c in scores["cases"] if not c["strict"]]
    assert "assignee" not in seen["jira_update_issue"]["fields"]
    body = seen["jira_add_comment"]["comment_body"]
    assert "Người phụ trách" not in body and "Đề xuất của nhân viên số AgentOS" not in body


def test_a_row_with_a_blank_person_assigns_nobody_keeps_the_role(tmp_path, monkeypatch):
    """R-12: the row exists, its person is blank (or spaces) ⇒ same as no row, not the PL person."""
    from services.tests._golden_fake_engine import compile_workflows

    pack = _pack()
    rows = _table(pack, "ams_team_pic")
    next(r for r in rows if r["team"] == "ict")["assignee"] = "  "
    writes = _w1_02_writes(
        compile_workflows(pack, TENANT), tmp_path, monkeypatch,
        "team_without_row_assigns_nobody_and_says_why", inputs={"assignee_team": "ict"},
        expect={"outputs.s02e_transform.rows_derived.0.note_team":
                "chưa có người phụ trách đội ict của FADS trong Bảng tra cứu "
                "— không gán Người phụ trách"})
    assert "assignee" not in _sent(writes, "jira_update_issue")["fields"]
    _no_project_line(writes)


def test_a_team_of_spaces_assigns_nobody_not_the_pl_person(definitions, tmp_path, monkeypatch):
    """AD-32: a non-empty value is a declared team. No row ⇒ no assignee, the reason on the
    comment; never the PL person."""
    writes = _w1_02_writes(definitions, tmp_path, monkeypatch,
                           "team_without_row_assigns_nobody_and_says_why",
                           inputs={"assignee_team": "   "},
                           expect={"outputs.s02e_transform.rows_derived.0.note_team": None})
    assert "assignee" not in _sent(writes, "jira_update_issue")["fields"]
    _no_project_line(writes)
    assert "DoanNT19" not in str(writes)


def test_a_padded_team_still_finds_its_row(definitions, tmp_path, monkeypatch):
    """``table_lookup`` compares trimmed keys, as the first version of this rule did."""
    writes = _w1_02_writes(definitions, tmp_path, monkeypatch,
                           "team_ict_uses_team_person_not_pl_person",
                           inputs={"assignee_team": " ict "})
    assert _sent(writes, "jira_update_issue")["fields"]["assignee"] == {"name": "VanLTB8"}


def test_changing_the_table_row_changes_the_person(tmp_path, monkeypatch):
    """R-12: the person is data, not code."""
    from services.tests._golden_fake_engine import compile_workflows

    pack = _pack()
    next(r for r in _table(pack, "ams_team_pic") if r["team"] == "ict")["assignee"] = "SmMau01"
    writes = _w1_02_writes(
        compile_workflows(pack, TENANT), tmp_path, monkeypatch,
        "team_ict_uses_team_person_not_pl_person",
        expect={"outputs.s02e_transform.rows_derived.0.fields":
                {**ANSWER_ICT21, "assignee": {"name": "SmMau01"}}})
    assert _sent(writes, "jira_update_issue")["fields"]["assignee"] == {"name": "SmMau01"}


def test_no_team_no_evidence_writes_exactly_as_before(definitions, tmp_path, monkeypatch):
    """AD-32: every caller sending none of the new inputs. Literal, written from the pack before
    this change (compared on all 14 older golden cases when it was made)."""
    writes = _w1_02_writes(definitions, tmp_path, monkeypatch,
                           "no_team_no_evidence_stays_as_before",
                           expect={"run.status": "succeeded"})
    assert [t for t, _ in writes] == list(W1_02_WRITES[1:])
    _no_project_line(writes)  # #2335: the proposal line moved off the comment (R-6)
    assert _sent(writes, "jira_update_issue")["fields"] == {**ANSWER_ICT21,
                                                            "assignee": {"name": "DoanNT19"}}


def test_after_approval_the_order_is_attach_comment_fields_transition(definitions, tmp_path,
                                                                      monkeypatch):
    """AD-35. The step's arguments carry the ref (the hub swaps it, ``mcp_file_input``), mime fixed."""
    writes = _w1_02_writes(definitions, tmp_path, monkeypatch,
                           "evidence_attached_before_any_other_write")
    assert [t for t, _ in writes] == list(W1_02_WRITES)
    sent = _sent(writes, "jira_add_attachment")
    assert sent["issue_key"] == "FADS-9234" and sent["filename"].endswith(".png")
    assert sent["mime"] == "image/png" and sent["content_base64"].startswith("minio://")


def test_the_attachment_step_chain_is_declared_in_that_order():
    """Order is the DAG's, not the fake engine's list order."""
    wf = next(w for w in _pack()["workflows"] if w["id"] == "wf_ams_w1_02")
    steps = {s["id"]: s for s in wf["definition"]["steps"]}
    for before, after in zip(W1_02_FINISHED_STEPS, W1_02_FINISHED_STEPS[1:], strict=False):
        assert steps[after]["depends_on"] == [before]
    for before, after in zip(W1_02_REREAD_CHAIN, W1_02_REREAD_CHAIN[1:], strict=False):
        assert steps[after]["depends_on"] == [before]
    assert set(steps["s05z_actor"]["depends_on"]) == {"s05y_monitor_email", "s05x_jira_get_issue"}


def test_an_attachment_failure_stops_every_other_write(definitions, tmp_path, monkeypatch):
    """AD-35: the ticket has not moved; AMS can run it again."""
    writes = _w1_02_writes(definitions, tmp_path, monkeypatch,
                           "evidence_attached_before_any_other_write", fail="jira_add_attachment",
                           expect={"run.status": "failed",
                                   "steps.s06a_jira_add_attachment.status": "failed",
                                   "outputs.s02e_transform.rows_derived.0.fields": None,
                                   "calls.jira-files-write.jira_add_attachment": 0,
                                   "calls.jira-write.jira_add_comment": 0,
                                   "calls.jira-write.jira_update_issue": 0,
                                   "calls.jira-write.jira_transition": 0,
                                   "calls.jira.jira_get_transitions": 0})
    assert writes == []


def test_evidence_without_a_filename_fails_before_any_write(definitions, tmp_path, monkeypatch):
    """A ref nobody can name is not silently dropped: the attachment step fails loud."""
    writes = _w1_02_writes(definitions, tmp_path, monkeypatch,
                           "evidence_attached_before_any_other_write",
                           inputs={"evidence_filename": None},
                           expect={"run.status": "failed",
                                   "steps.s06a_jira_add_attachment.status": "failed",
                                   "outputs.s02e_transform.rows_derived.0.fields": None,
                                   "calls.jira-files-write.jira_add_attachment": 0,
                                   "calls.jira-write.jira_add_comment": 0,
                                   "calls.jira-write.jira_update_issue": 0,
                                   "calls.jira-write.jira_transition": 0,
                                   "calls.jira.jira_get_transitions": 0})
    assert writes == []


@pytest.mark.parametrize("case", ["no_team_no_evidence_stays_as_before",
                                  "evidence_already_on_ticket_is_not_attached_again"])
def test_a_skipped_attachment_lets_the_rest_run_with_no_new_reason(definitions, tmp_path,
                                                                   monkeypatch, case):
    """AD-36: no evidence / the same file already there ⇒ no attachment call, the other writes
    run and the run ends ``succeeded`` (no degrade reason of its own)."""
    writes = _w1_02_writes(definitions, tmp_path, monkeypatch, case,
                           expect={"run.status": "succeeded",
                                   "calls.jira-files-write.jira_add_attachment": 0})
    assert [t for t, _ in writes] == list(W1_02_WRITES[1:])


def test_another_file_on_the_ticket_does_not_stop_the_attachment(definitions, tmp_path,
                                                                 monkeypatch):
    """AD-36 compares by name: only the SAME file name counts as already attached."""
    writes = _w1_02_writes(definitions, tmp_path, monkeypatch,
                           "evidence_already_on_ticket_is_not_attached_again",
                           inputs={"evidence_filename": "payment-evidence-other-run.png"},
                           expect={"calls.jira-files-write.jira_add_attachment": 1,
                                   "steps.s06a_jira_add_attachment.status": "succeeded"})
    assert [t for t, _ in writes] == list(W1_02_WRITES)


#: Every write of a run that stopped at the attachment step (spec recording-screenshot-evidence R-5).
STOPPED_AT_ATTACHMENT = {"run.status": "failed", "steps.s06a_jira_add_attachment.status": "failed",
                         "outputs.s02e_transform.rows_derived.0.fields": None,
                         "outputs.s02d_evidence_check.rows_derived.0.evidence_due": None,
                         "outputs.s06a_jira_add_attachment.succeeded": None,
                         "calls.jira-files-write.jira_add_attachment": 0,
                         "calls.jira-write.jira_add_comment": 0,
                         "calls.jira-write.jira_update_issue": 0,
                         "calls.jira-write.jira_transition": 0, "calls.jira.jira_get_transitions": 0}


def test_many_images_are_attached_one_call_each_in_list_order(definitions, tmp_path, monkeypatch):
    """R-5: one ``jira_add_attachment`` per image, same skill and actor as the single image, all
    before the comment; each call carries its own ref and name."""
    writes = _w1_02_writes(definitions, tmp_path, monkeypatch, "evidence_files_two_images_attached")
    assert [t for t, _ in writes] == ["jira_add_attachment", *W1_02_WRITES]
    sent = [args for name, args in writes if name == "jira_add_attachment"]
    assert [(a["filename"], a["content_base64"].rsplit("/", 1)[1]) for a in sent] == [
        ("promotion-voucher-run_mau.png", "a1-promotion-voucher.png"),
        ("outbound-call-run_mau.png", "a2-outbound-call.png")]
    assert {(a["issue_key"], a["mime"]) for a in sent} == {("FADS-9234", "image/png")}


def test_the_single_image_and_the_list_are_attached_together(definitions, tmp_path, monkeypatch):
    """``evidence_ref`` (INC-08.1) and ``evidence_files`` may come together: the single image
    first, then the list; an exact repeat of an entry is attached once."""
    one = {"ref": EVIDENCE_REF_2, "filename": EVIDENCE_FILE_2}
    writes = _w1_02_writes(definitions, tmp_path, monkeypatch,
                           "evidence_attached_before_any_other_write",
                           inputs={"evidence_files": [one, dict(one)]},
                           expect={"calls.jira-files-write.jira_add_attachment": 2})
    assert [a["filename"] for n, a in writes if n == "jira_add_attachment"] == [
        "payment-evidence-run_mau.png", EVIDENCE_FILE_2]


@pytest.mark.parametrize("files", [
    # two DIFFERENT images under one name: Jira would hold two files the name check can't tell
    [{"ref": EVIDENCE_REF, "filename": EVIDENCE_FILE_2},
     {"ref": EVIDENCE_REF_2, "filename": EVIDENCE_FILE_2}],
    [{"ref": EVIDENCE_REF_2}],                       # no name
    [{"filename": EVIDENCE_FILE_2, "ref": "  "}],    # no ref
    ["minio://agentos-artifacts/x.png"],             # not a {ref, filename} entry
])
def test_a_list_that_cannot_be_attached_as_given_fails_before_any_write(definitions, tmp_path,
                                                                        monkeypatch, files):
    """Fail loud, zero writes: the attachment step refuses the whole list (no image of it is
    sent, the ticket is not touched); never a guessed name or a silently dropped image."""
    writes = _w1_02_writes(definitions, tmp_path, monkeypatch, "evidence_files_two_images_attached",
                           inputs={"evidence_files": files},
                           expect={**STOPPED_AT_ATTACHMENT,
                                   "steps.s04d_evidence_items.status": None})
    assert writes == []


def test_no_list_and_an_empty_list_attach_nothing(definitions, tmp_path, monkeypatch):
    writes = _w1_02_writes(definitions, tmp_path, monkeypatch,
                           "evidence_files_empty_attaches_nothing",
                           inputs={"evidence_files": None})
    assert [t for t, _ in writes] == list(W1_02_WRITES[1:])


def test_the_approval_card_lists_the_attachment_only_when_it_has_a_ref():
    """The card's candidates (``egress_candidates``) reach the new step by the DAG below the
    approval, conditional because guarded; with no ref there is nothing to bind or show."""
    from services.runtime.executor import _resolve_value
    from services.runtime.tools.mcp_egress_bindings import egress_candidates
    from services.tests._golden_fake_engine import compile_workflows

    compiled = compile_workflows(_pack(), TENANT)
    steps = next(c for n, c in compiled.items() if "wf_ams_w1_02" in n).definition["steps"]
    base = {"issue_key": "FADS-1", "s02e_transform": {"rows_derived": [{"fields": {}}]},
            "s04_narrative": {"text": "x"}, "pl": "ICT1",
            "s04c_actor": {"rows_derived": [{"key": "FADS-1", "monitor_email": "m@example.com"}]},
            "s04d_evidence_items": {"skipped": True}}
    # per-item egress candidates (for_each over s04d_evidence_items: one row per due image)
    attach = "s06a_jira_add_attachment[0]"
    items = [{"key": "FADS-1", "monitor_email": "m@example.com", "ref": EVIDENCE_REF,
              "filename": EVIDENCE_FILE},
             {"key": "FADS-1", "monitor_email": "m@example.com", "ref": EVIDENCE_REF_2,
              "filename": EVIDENCE_FILE_2}]
    got = {c["step_id"]: c for c in egress_candidates(
        steps, "s05_approval", {**base, "evidence_ref": EVIDENCE_REF,
                                "evidence_filename": EVIDENCE_FILE,
                                "s04d_evidence_items": {"rows_derived": [
                                    {"evidence_items": items[:1]}]}}, _resolve_value)}
    assert got[attach]["server"] == "jira-files-write" and got[attach]["conditional"] is True
    assert got[attach]["arguments"] == {"issue_key": "FADS-1", "filename": EVIDENCE_FILE,
                                        "mime": "image/png", "content_base64": EVIDENCE_REF}
    two = {c["step_id"]: c for c in egress_candidates(
        steps, "s05_approval", {**base, "evidence_files": [], "s04d_evidence_items": {
            "rows_derived": [{"evidence_items": items}]}}, _resolve_value)}
    assert [two[f"s06a_jira_add_attachment[{i}]"]["arguments"]["filename"] for i in (0, 1)] == [
        EVIDENCE_FILE, EVIDENCE_FILE_2]
    none = {c["step_id"] for c in egress_candidates(steps, "s05_approval", base, _resolve_value)}
    assert attach not in none


ATTACHED_MARK = "ten-tep-rieng-cua-ticket.png"


def _narrative_context(definitions, tmp_path, monkeypatch, case_id: str, *, inputs=None,
                       expect=None) -> dict:
    """The context the drafting model of W1-02 receives, resolved as the engine resolves it. The
    ticket also carries :data:`ATTACHED_MARK`, a name the context must never show."""
    from services.runtime.executor import _resolve_value
    from services.tests import _golden_fake_engine as fe

    seen: dict = {}
    real_model, real_run = base._model, fe.GoldenMocks.run

    def model(vars_, step, spec):
        if step["id"] == W1_02_NARRATIVE:
            seen.update(_resolve_value(step["inputs"]["context"], vars_))
        return real_model(vars_, step, spec)

    def run(self, server, tool, arguments, **kw):
        answer = real_run(self, server, tool, arguments, **kw)
        if tool == "jira_get_issue":
            answer = {**answer, "attachments": [*answer["attachments"], {
                "id": "20002", "filename": ATTACHED_MARK, "mime_type": "image/png", "size": 1}]}
        return answer

    monkeypatch.setattr(base, "_model", model)
    monkeypatch.setattr(fe.GoldenMocks, "run", run)
    lines = (GOLDEN / "wf_ams_w1_02.jsonl").read_text("utf-8").splitlines()
    case = next(c for c in map(json.loads, lines[1:]) if c["id"] == case_id)
    case["trigger"]["inputs"].update(inputs or {})
    case["expect"]["decisions"].update(expect or {})
    golden = tmp_path / "context.jsonl"
    golden.write_text("\n".join([lines[0], json.dumps(case, ensure_ascii=False)]) + "\n", "utf-8")
    rc, scores = _score(definitions, golden, tmp_path / "context_out")
    assert rc == 0, [c for c in scores["cases"] if not c["strict"]]
    assert seen, "the drafting step did not run"
    return seen


@pytest.mark.parametrize(("case", "own", "other"), [
    ("team_ict_uses_team_person_not_pl_person", "ict", "payment"),
    ("team_payment_uses_team_person_not_pl_person", "payment", "ict"),
    ("evidence_attached_before_any_other_write", "payment", "ict")])
def test_a_team_run_never_shows_the_model_another_teams_row(definitions, tmp_path, monkeypatch,
                                                            case, own, other):
    """No team's person or role anywhere in the serialized context — #2335 (R-6, coordinator
    decision): not even the team's own person, the model gets no assignee at all (the person is
    the Jira field); nor the PL person, nor a file name of the ticket."""
    context = _narrative_context(definitions, tmp_path, monkeypatch, case)
    text = json.dumps(context, ensure_ascii=False, default=str)
    rows = {r["team"]: r for r in _table(_pack(), "ams_team_pic")}
    for team in (own, other):
        assert rows[team]["assignee"] not in text and rows[team]["assignee_role"] not in text
    assert "DoanNT19" not in text and ATTACHED_MARK not in text and "evidence-" not in text
    assert "ams_team_pic" not in text and "team_map" not in text


def test_a_no_team_no_evidence_run_adds_nothing_for_the_model(definitions, tmp_path, monkeypatch):
    """#2335 replaces the 1.6.1 / #2241 column lists: the model gets the ticket's own text and
    (on a run with one) the use case's conclusion only — no ``due`` block (PL, due date, assignee, check note), no
    table row of a team, no attachment name. #2241 still holds: no Jira editmeta."""
    context = _narrative_context(definitions, tmp_path, monkeypatch,
                                 "no_team_no_evidence_stays_as_before")
    assert set(context) == {"issue_key", "summary", "description"}  # no conclusion on this run
    text = json.dumps(context, ensure_ascii=False, default=str)
    assert ATTACHED_MARK not in text and "allowed_values" not in text
    assert all(r["assignee"] not in text for r in _table(_pack(), "ams_team_pic") if r["assignee"])


def test_new_inputs_are_declared_optional_advanced_handoff_only():
    from services.runtime.triggers.targets import check_declared_inputs

    wf = next(w for w in _pack()["workflows"] if w["id"] == "wf_ams_w1_02")
    assert wf["version"] == "1.65.0"  # #2934: W1-02 1.65.0; #2535: W1-02 1.51.0 (issue_type_to, INC-21.1 Support Request); #2517: W1-01 1.68.0 / W1-02 1.50.0 (on_no_handback); #2515: W1-02 1.49.0 (PL chỉ phân loại, pl_classify_only); #2494: W1-02 1.48.0 (gắn Monitor không chuyển 1. Confirm); #2503: W1-02 1.47.1 (đọc ams_assignee_by_pl 1.6.0); #2474: W1-02 1.46.0 (lượt có ghi chú: chỉ s04_narrative); #2483: W1-02 1.44.2 (Start Date = ngày chuyển Confirm, chỉ lượt chuyển Confirm); #2477: W1-02 1.44.0 (kết luận không PL đi nhánh kết luận); #2454: W1-02 1.43.2 (reply_greeting); #2443: W1-02 1.43.1 (Start Date + nhãn thẻ, kiểu date); #2411: W1-02 1.42.0 (nhãn tracking chỉ ở lượt kết luận); #2383: W1-02 1.41.0 (team_comment tags the assignee); #2378: W1-02 1.40.0 (nhãn tracking); #2393: W1-02 1.38.0 (UC không giao ai giữ trạng thái); #2366: W1-02 1.35.0 (lane by ticket Monitor); #2361 lát 1: W1-02 1.33.0 (thẻ duyệt gọn); #2360; #2335: W1-02 1.31.0 (K6 comment + card); #2334: reply → W1-04 (s08_reply_handoff / s08k_reply_handoff); #2317: narrative refs optional; #2284: Due date → Thursday after the Wednesday train; #2259: ticket re-read after each card + assign_only_run; #2241; #2226 s05c conclusion card; #2192 PL Yet to be assigned; #2160 PL giữ chỗ + gắn lại Monitor; #2157 monitor_only Assignee = Monitor; #2149 s05r_* reject steps; #2162 monitor_only card line; merge 1.19.0; #2135 s05t transition-only card; #2145 card title carries the ticket summary; #2141 payload.summary carries ticket_note_block; #2120 re-bind of ams_assignee_by_pl 1.3.0 / ams_team_pic 1.2.0; #2062 confirmed/transition_only; #2054 monitor_only (1.12.4: evidence_files, R-5); #2310: W1-02 1.39.0
    names = ("assignee_team", "evidence_ref", "evidence_filename", "evidence_files")
    items = {i["name"]: i for i in wf["definition"]["inputs"] if i["name"] in names}
    assert sorted(items) == sorted(names)
    assert all(i["required"] is False and i["advanced"] is True and i["handoff_only"] is True
               for i in items.values())
    check_declared_inputs(wf["definition"], {"issue_key": "FADS-1", "project_key": "FADS",
                                             "issue_type": "Incident", "pl": "ICT1",
                                             "assignee_team": "ict", "evidence_ref": EVIDENCE_REF,
                                             "evidence_filename": EVIDENCE_FILE,
                                             "evidence_files": [{"ref": EVIDENCE_REF_2,
                                                                 "filename": EVIDENCE_FILE_2}]})


def test_pl_data_on_fads_maps_to_the_data_person_from_the_one_source():
    """#2120 (AMS sheet: PL Data): FADS · Data → the Jira username of the person the sheet names
    (33409 — "ThaoPTT32" is no Jira user), carried from ``ams_assignee_by_pl`` only; the team table
    has no `data` row any more (INC-21.1's Data conclusions hand over a PL, no team); the long_chau
    admin edit of TADS · PL1.1 is carried. The golden case pins the Jira write."""
    pack = _pack()
    assert "ThaoPTT32" not in json.dumps(pack["tables"])  # the wrong username is in no table
    by_pl = next(t for t in pack["tables"] if t["name"] == "ams_assignee_by_pl")
    assert by_pl["version"] == "1.6.0"  # #2503: 1.6.0 drops FADS · ICT5 · VietHQ3; live: fptshop 1.2.0, long_chau admin edit 1.2.1 ⇒ minor
    assignee = {(r["project"], r["pl"]): r["assignee"] for r in by_pl["rows"]}
    assert assignee[("FADS", "Data")] == "33409"
    sms = {r["assignee"] for r in by_pl["rows"] if (r["project"], r["pl"]) == ("TADS", "PL1.1")}
    assert sms == {"DungDV18", "TrungTM7", "KhiemHT"}  # #2139: one row per SM, W1-02 assigns none
    assert "data" not in {r["team"] for r in _table(pack, "ams_team_pic") if r["project"] == "FADS"}
    golden = [json.loads(x) for x in (GOLDEN / "wf_ams_w1_02.jsonl").read_text(
        "utf-8").splitlines()[1:]]
    case = next(c for c in golden if c["id"] == "pl_data_fads_assigns_the_data_person")
    assert case["trigger"]["inputs"]["pl"] == "Data" and case["trigger"]["inputs"]["project_key"] == "FADS"
    assert case["expect"]["decisions"]["outputs.s02e_transform.rows_derived.0.fields"][
        "assignee"] == {"name": "33409"}


def test_team_table_and_write_server_are_declared():
    from services.runtime.workforce_seed.pack_tables import table_problems

    pack = _pack()
    assert table_problems(pack) == []
    table = next(t for t in pack["tables"] if t["name"] == "ams_team_pic")
    assert table["version"] == "1.6.0"  # 1.5.0 carries long_chau admin edit 1.4.1 (loyalty, promotion, notification; #2164); 1.4.0 module rows (#2138); 1.3.0 + TADS payment / rsa_ecom_be; 1.1.0 + FADS data / be_rsa (spec ams-inc-21-1-aegis AD-11); 1.2.0 drops FADS data (#2120: PL Data → ams_assignee_by_pl)
    assert {c["name"] for c in table["columns"]} == {"project", "team", "assignee", "assignee_role"}
    server = next(s for s in pack["mcp_servers"] if s["server_key"] == "jira-files-write")
    assert (server["token_strategy"], server["transport"], server["credential_system"],
            server["credential_headers"], server["delegation_level"], server["allow_tools"]) == (
        "approver_pat", "aegis", "jira", ["X-Jira-Token"], "L3", ["jira_add_attachment"])


def test_w1_02_versions_match_the_authoring_overlay():
    overlay = json.loads((PACK_PATH.parent / "authoring" / PACK_PATH.name).read_text("utf-8"))
    pack = _pack()
    wf = next(w for w in pack["workflows"] if w["id"] == "wf_ams_w1_02")
    assert overlay["workflows"][wf["id"]]["version"] == wf["version"]
    name = "ams_team_pic"
    authors = next(t for t in overlay["pack"]["tables"] if t["name"] == name)
    table = next(t for t in pack["tables"] if t["name"] == name)
    assert authors["version"] == table["version"] and authors["columns"] == table["columns"]


def test_vads_vaccine_team_assigns_its_person_in_the_approved_jira_write():
    from pathlib import Path
    from tempfile import TemporaryDirectory

    from services.tests import _golden_fake_engine as fe

    pack = _pack()
    row = next(r for r in _table(pack, "ams_team_pic")
               if (r["project"], r["team"]) == ("VADS", "rsa_vaccine"))
    assert row["assignee"] == "AnhBLV1"
    assert not any(r["assignee"] == "AnhBLV1" for r in _table(pack, "ams_assignee_by_pl"))
    lines = (GOLDEN / "wf_ams_w1_02.jsonl").read_text("utf-8").splitlines()
    case = next(c for c in map(json.loads, lines[1:]) if c["id"] == "no_team_no_evidence_stays_as_before")
    case["trigger"]["inputs"].update(issue_key="VADS-9398", project_key="VADS", pl="Vaccine",
                                     assignee_team="rsa_vaccine")
    record = case["mock"]["records"]["jira"][0]
    record["key"] = record["outputs"]["jira_get_issue"]["key"] = "VADS-9398"
    case["expect"]["decisions"] = {"calls.jira-write.jira_update_issue": 1, "writes_before_approval": 0}
    real = fe.GoldenMocks.run

    for person in ("AnhBLV1", ""):
        row["assignee"] = person
        seen = []

        def record_write(self, server, tool, arguments, **kw):
            if tool == "jira_update_issue":
                seen.append(arguments["fields"])
            return real(self, server, tool, arguments, **kw)

        with TemporaryDirectory(dir=Path.cwd()) as scratch, pytest.MonkeyPatch.context() as patch:
            path = Path(scratch) / "vads.jsonl"
            path.write_text(lines[0] + "\n" + json.dumps(case, ensure_ascii=False) + "\n", encoding="utf-8")
            patch.setattr(fe.GoldenMocks, "run", record_write)
            rc, scores = _score(fe.compile_workflows(pack, TENANT), path, Path(scratch) / "out")
        assert rc == 0, scores["cases"]
        assert len(seen) == 1
        assert seen[0]["customfield_10530"] == [{"id": "31020"}]
        assert seen[0].get("assignee") == ({"name": person} if person else None)
