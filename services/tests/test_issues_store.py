"""T-29 — the report-wrong loop as units: scope, transitions, golden, deep link.

The rules that matter here are the ones a route cannot be trusted to re-check:
who may SEE an issue, which status moves are legal, that "fixed" must name the
version that fixed it, and that a reported case projects deterministically into a
regression ("golden") case.
"""
from __future__ import annotations

import pytest

from services.runtime.issues import (
    OPEN_STATUSES, TRANSITIONS, IssueConflict, IssueNotFound, IssueValidationError,
)
from services.runtime.issues import golden, notify
from services.runtime.issues import store as issues
from services.runtime.issues.wizard import (
    STEP_ORCHESTRATE, STEP_TRIAL, open_in_wizard, target_step,
)

TENANT = "fptshop"
OTHER_TENANT = "long_chau"
OWNER = "finance.lead"
REPORTER = "finance.operator.a"
STRANGER = "finance.auditor"


@pytest.fixture
def seeded(pg_store):
    """A published workflow + one finished run with one step, owned by ``OWNER``."""
    now = pg_store._now()
    definition = {"steps": [{"id": "step_2", "skill_id": "skl_recon"}]}
    with pg_store._conn() as c:
        pg_store._exec(
            c,
            "INSERT INTO workflows (id, name, domain, status, tenant_id, owner_sub, "
            "created_by, definition_json, activated_by_session, created_at, updated_at) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
            ("finance.recon", "Đối soát", "finance", "published", TENANT, OWNER,
             OWNER, pg_store._json(definition), "sess_abc", now, now))
        pg_store._exec(
            c,
            "INSERT INTO workflow_versions (id, workflow_id, tenant_id, version, "
            "definition_json, published_by) VALUES (%s,%s,%s,%s,%s,%s)",
            ("wfv_one", "finance.recon", TENANT, "1.0.0",
             pg_store._json(definition), OWNER))
        pg_store._exec(
            c,
            "INSERT INTO runs (run_id, tenant_id, workflow_id, workflow_version_id, "
            "status, inputs_json, started_at) VALUES (%s,%s,%s,%s,%s,%s,%s)",
            ("run_1", TENANT, "finance.recon", "wfv_one", "succeeded",
             pg_store._json({"file": "s3://in/a.csv"}), now))
        pg_store._exec(
            c,
            "INSERT INTO run_steps (run_id, tenant_id, step_id, step_type, skill_id, "
            "status, inputs_json, outputs_json) VALUES (%s,%s,%s,%s,%s,%s,%s,%s)",
            ("run_1", TENANT, "step_2", "skill", "skl_recon", "succeeded",
             pg_store._json({"rows": 10}), pg_store._json({"matched": 7})))
    return pg_store


def report(store, **over) -> dict:
    body = {"reporter_sub": REPORTER, "kind": "wrong_output",
            "description": "Số khớp chỉ 7/10", "expected": "phải khớp 10/10",
            "targets": {"workflow_id": "finance.recon", "run_id": "run_1",
                        "step_id": "step_2", "workflow_version_id": "wfv_one"}}
    body.update(over)
    return issues.create_issue(store, TENANT, **body)


class TestCreate:
    def test_a_report_carries_the_exact_point_that_produced_it(self, seeded):
        issue = report(seeded)
        assert issue["status"] == "open"
        assert issue["run_id"] == "run_1"
        assert issue["step_id"] == "step_2"
        assert issue["workflow_version_id"] == "wfv_one"
        # R-23: it is routed to the OWNER of the thing, resolved from data.
        assert issue["assignee_sub"] == OWNER

    def test_the_payload_matches_the_contract_issue_keys_exactly(self, seeded):
        """``Issue`` declares ``additionalProperties: false`` — an extra key here
        makes a strict client reject the whole response."""
        assert set(report(seeded)) == {
            "issue_id", "kind", "reporter_sub", "workflow_id", "workflow_version_id",
            "skill_id", "skill_version_id", "run_id", "step_id", "description",
            "expected", "evidence_refs", "status", "assignee_sub", "human_task_id",
            "fixed_in_version_id", "created_at", "updated_at"}

    def test_a_report_with_no_target_is_refused(self, seeded):
        """An issue nobody can route or reproduce defeats the purpose of the row."""
        with pytest.raises(IssueValidationError):
            report(seeded, targets={})

    def test_an_empty_description_is_refused(self, seeded):
        with pytest.raises(IssueValidationError):
            report(seeded, description="   ")

    def test_an_unknown_kind_is_refused_by_the_app_not_the_db(self, seeded):
        """The CHECK would raise a 500; the app turns it into a named 422."""
        with pytest.raises(IssueValidationError) as exc:
            report(seeded, kind="nonsense")
        assert "kind" in str(exc.value)

    def test_a_dangling_target_is_refused(self, seeded):
        with pytest.raises(IssueValidationError):
            report(seeded, targets={"workflow_id": "finance.nope"})
        with pytest.raises(IssueValidationError):
            report(seeded, targets={"workflow_id": "finance.recon",
                                    "run_id": "run_nope"})

    def test_a_version_of_a_different_workflow_is_refused(self, seeded):
        """"this version produced it" must be provable, not merely asserted."""
        with pytest.raises(IssueValidationError):
            report(seeded, targets={"workflow_id": "finance.recon",
                                    "workflow_version_id": "wfv_missing"})

    def test_evidence_refs_must_be_pointers(self, seeded):
        with pytest.raises(IssueValidationError):
            report(seeded, evidence_refs=[{"inline": "the whole wrong file"}])
        issue = report(seeded, evidence_refs=[
            {"object_key": "ev/1.xlsx", "label": "kết quả sai", "bytes": 12},
        ])
        assert issue["evidence_refs"] == [
            {"object_key": "ev/1.xlsx", "label": "kết quả sai", "bytes": 12}]

    def test_an_unresolvable_owner_leaves_the_assignee_empty(self, pg_store):
        """No guessed assignee: an unassigned issue is visible, a misrouted one
        is not."""
        now = pg_store._now()
        with pg_store._conn() as c:
            pg_store._exec(
                c,
                "INSERT INTO workflows (id, name, domain, status, tenant_id, "
                "owner_sub, created_by, created_at, updated_at) "
                "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                ("finance.orphan", "WF", "finance", "published", TENANT, "", "",
                 now, now))
        issue = issues.create_issue(
            pg_store, TENANT, reporter_sub=REPORTER, kind="other",
            description="không rõ chủ", targets={"workflow_id": "finance.orphan"})
        assert issue["assignee_sub"] is None


class TestVisibility:
    def test_the_reporter_the_owner_and_an_admin_can_read_it(self, seeded):
        issue = report(seeded)
        for viewer, admin in ((REPORTER, False), (OWNER, False),
                              ("admin.platform", True)):
            got = issues.read(seeded, TENANT, issue["issue_id"], viewer_sub=viewer,
                              is_admin=admin)
            assert got["issue_id"] == issue["issue_id"]

    def test_a_stranger_in_the_tenant_cannot_read_it(self, seeded):
        issue = report(seeded)
        with pytest.raises(IssueNotFound):
            issues.read(seeded, TENANT, issue["issue_id"], viewer_sub=STRANGER)

    def test_another_tenant_cannot_read_it(self, seeded):
        issue = report(seeded)
        with pytest.raises(IssueNotFound):
            issues.read(seeded, OTHER_TENANT, issue["issue_id"], viewer_sub=REPORTER)

    def test_mine_and_owner_narrow_the_same_visible_set(self, seeded):
        mine = report(seeded)
        theirs = issues.create_issue(
            seeded, TENANT, reporter_sub="someone.else", kind="outdated",
            description="cũ rồi", targets={"workflow_id": "finance.recon"})
        reported, _, _ = issues.list_issues(seeded, TENANT, viewer_sub=REPORTER,
                                            mine=True)
        assert [i["issue_id"] for i in reported] == [mine["issue_id"]]
        owned, _, _ = issues.list_issues(seeded, TENANT, viewer_sub=OWNER, owner=True)
        assert {i["issue_id"] for i in owned} == {mine["issue_id"], theirs["issue_id"]}

    def test_paging_is_keyset_and_never_repeats_a_row(self, seeded):
        made = [report(seeded, description=f"lỗi {n}")["issue_id"] for n in range(5)]
        seen: list[str] = []
        cursor = None
        for _ in range(5):
            page, cursor, more = issues.list_issues(
                seeded, TENANT, viewer_sub=REPORTER, limit=2, cursor=cursor)
            seen.extend(i["issue_id"] for i in page)
            if not more:
                break
        assert sorted(seen) == sorted(made)
        assert len(seen) == len(set(seen))

    def test_a_tampered_cursor_is_a_validation_error_not_page_one(self, seeded):
        with pytest.raises(IssueValidationError):
            issues.list_issues(seeded, TENANT, viewer_sub=REPORTER, cursor="###")

    def test_open_only_uses_the_declared_open_statuses(self, seeded):
        issue = report(seeded)
        issues.patch_issue(seeded, TENANT, issue["issue_id"], actor_sub=OWNER,
                           status="rejected", note="không phải lỗi")
        assert issues.list_issues(seeded, TENANT, viewer_sub=REPORTER,
                                  open_only=True)[0] == []
        assert "rejected" not in OPEN_STATUSES


class TestTransitions:
    def test_only_declared_moves_are_allowed(self, seeded):
        issue = report(seeded)
        with pytest.raises(IssueConflict):
            issues.patch_issue(seeded, TENANT, issue["issue_id"], actor_sub=OWNER,
                               status="fixed", fixed_in_version_id="wfv_one")
        assert "fixed" not in TRANSITIONS["open"]

    def test_fixed_requires_the_version_that_fixed_it(self, seeded):
        issue = report(seeded)
        issues.patch_issue(seeded, TENANT, issue["issue_id"], actor_sub=OWNER,
                           status="fixing")
        with pytest.raises(IssueValidationError) as exc:
            issues.patch_issue(seeded, TENANT, issue["issue_id"], actor_sub=OWNER,
                               status="fixed")
        assert "fixed_in_version_id" in str(exc.value)

    def test_the_fixing_version_must_belong_to_the_workflow(self, seeded):
        issue = report(seeded)
        issues.patch_issue(seeded, TENANT, issue["issue_id"], actor_sub=OWNER,
                           status="fixing")
        with pytest.raises(IssueValidationError):
            issues.patch_issue(seeded, TENANT, issue["issue_id"], actor_sub=OWNER,
                               status="fixed", fixed_in_version_id="wfv_other")

    def test_the_full_happy_path(self, seeded):
        issue = report(seeded)
        for status in ("triaged", "fixing"):
            out = issues.patch_issue(seeded, TENANT, issue["issue_id"],
                                     actor_sub=OWNER, status=status)
            assert out["status"] == status
        out = issues.patch_issue(seeded, TENANT, issue["issue_id"], actor_sub=OWNER,
                                 status="fixed", fixed_in_version_id="wfv_one")
        assert out["status"] == "fixed"
        assert out["fixed_in_version_id"] == "wfv_one"

    def test_a_stranger_cannot_patch(self, seeded):
        issue = report(seeded)
        with pytest.raises(PermissionError):
            issues.patch_issue(seeded, TENANT, issue["issue_id"],
                               actor_sub=STRANGER, status="rejected")

    def test_the_reporter_may_sharpen_the_expectation(self, seeded):
        issue = report(seeded)
        out = issues.patch_issue(seeded, TENANT, issue["issue_id"],
                                 actor_sub=REPORTER, expected="khớp 10/10 theo CQT")
        assert out["expected"] == "khớp 10/10 theo CQT"

    def test_an_empty_patch_is_refused(self, seeded):
        issue = report(seeded)
        with pytest.raises(IssueValidationError):
            issues.patch_issue(seeded, TENANT, issue["issue_id"], actor_sub=OWNER)


class TestGoldenCase:
    def test_a_report_projects_into_a_deterministic_case(self, seeded):
        issue = report(seeded)
        first = golden.golden_case_from_issue(issue, run_inputs={"file": "a"})
        second = golden.golden_case_from_issue(issue, run_inputs={"file": "a"})
        assert first == second, "the projection is not deterministic"
        assert first["case_id"] == issue["issue_id"]
        assert first["source"] == "issue"
        assert first["expected"] == "phải khớp 10/10"
        assert first["observed_on_version_id"] == "wfv_one"
        assert first["proven"] is False
        assert first["replayable"] is True

    def test_a_case_without_inputs_is_not_replayable(self, seeded):
        issue = report(seeded)
        assert golden.golden_case_from_issue(issue)["replayable"] is False

    def test_the_suite_loads_the_run_inputs_and_splits_proven_from_pending(self, seeded):
        a = report(seeded, description="case 1")
        b = report(seeded, description="case 2")
        issues.patch_issue(seeded, TENANT, a["issue_id"], actor_sub=OWNER,
                           status="fixing")
        issues.patch_issue(seeded, TENANT, a["issue_id"], actor_sub=OWNER,
                           status="fixed", fixed_in_version_id="wfv_one")
        suite = golden.regression_suite(seeded, TENANT, "finance.recon")
        assert suite["total"] == 2
        assert [c["case_id"] for c in suite["proven"]] == [a["issue_id"]]
        assert [c["case_id"] for c in suite["pending"]] == [b["issue_id"]]
        assert suite["proven"][0]["inputs"] == {"file": "s3://in/a.csv"}
        assert suite["replayable_pending_count"] == 1

    def test_the_verdict_is_ok_only_when_nothing_is_pending(self, seeded):
        issue = report(seeded)
        assert golden.unresolved_summary(seeded, TENANT, "finance.recon") == {
            "ok": False, "pending_count": 1, "open_count": 1,
            "open_statuses": list(OPEN_STATUSES),
            "pending_case_ids": [issue["issue_id"]]}
        issues.patch_issue(seeded, TENANT, issue["issue_id"], actor_sub=OWNER,
                           status="fixing")
        issues.patch_issue(seeded, TENANT, issue["issue_id"], actor_sub=OWNER,
                           status="fixed", fixed_in_version_id="wfv_one")
        verdict = golden.unresolved_summary(seeded, TENANT, "finance.recon")
        assert verdict["ok"] is True
        assert verdict["pending_case_ids"] == []

    def test_the_suite_is_tenant_scoped(self, seeded):
        report(seeded)
        assert golden.regression_suite(seeded, OTHER_TENANT, "finance.recon")[
            "total"] == 0


class TestWizardDeepLink:
    def test_a_step_level_issue_targets_the_chain_step(self, seeded):
        issue = report(seeded)
        assert target_step(issue) == STEP_ORCHESTRATE

    def test_an_expectation_dispute_targets_the_trial_step(self):
        assert target_step({"expected": "phải ra 10 dòng"}) == STEP_TRIAL

    def test_the_deep_link_uses_the_workflows_own_session(self, seeded):
        issue = report(seeded)
        out = open_in_wizard(seeded, TENANT, issue)
        assert out["session_id"] == "sess_abc"
        assert out["wizard_path"].startswith("/workflows/new/sess_abc?")
        assert f"issue={issue['issue_id']}" in out["wizard_path"]
        assert "step=3" in out["wizard_path"]
        assert out["phase"] == "orchestrate"

    def test_the_deep_link_carries_the_evidence_of_the_failing_step(self, seeded):
        issue = report(seeded, evidence_refs=[{"object_key": "ev/x.xlsx"}])
        out = open_in_wizard(seeded, TENANT, issue)
        assert out["evidence"]["run"]["run_id"] == "run_1"
        assert out["evidence"]["step"]["step_id"] == "step_2"
        assert out["evidence"]["step"]["outputs_json"] == {"matched": 7}
        assert out["evidence"]["refs"] == [{"object_key": "ev/x.xlsx"}]

    def test_a_workflow_without_a_session_falls_back_to_its_detail_page(self, pg_store):
        """No fabricated session id for a workflow the wizard never built."""
        now = pg_store._now()
        with pg_store._conn() as c:
            pg_store._exec(
                c,
                "INSERT INTO workflows (id, name, domain, status, tenant_id, "
                "owner_sub, created_by, created_at, updated_at) "
                "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                ("finance.manual", "WF", "finance", "published", TENANT, OWNER,
                 OWNER, now, now))
        issue = issues.create_issue(
            pg_store, TENANT, reporter_sub=REPORTER, kind="other",
            description="sai", targets={"workflow_id": "finance.manual"})
        out = open_in_wizard(pg_store, TENANT, issue)
        assert out["session_id"] is None
        assert out["wizard_path"].startswith("/workflows/finance.manual?")

    def test_a_foreign_workflow_pointer_does_not_leak_a_link(self, seeded):
        issue = report(seeded)
        with pytest.raises(IssueNotFound):
            open_in_wizard(seeded, OTHER_TENANT, issue)

    def test_the_path_is_ascii_english_kebab_case(self, seeded):
        """rules.md §13.1: identifiers on a URL are ASCII English."""
        out = open_in_wizard(seeded, TENANT, report(seeded))
        path = out["wizard_path"].split("?")[0]
        assert path.isascii()
        assert path.lower() == path


class TestReporterLoop:
    def test_a_notification_is_a_durable_audit_row(self, seeded):
        issue = report(seeded)
        out = notify.notify_reporter(seeded, issue, event="received",
                                     tenant_id=TENANT)
        assert out["recorded"] is True
        assert out["channel"] == "in_app"
        timeline = notify.reporter_notifications(seeded, TENANT, issue["issue_id"])
        assert [n["event"] for n in timeline] == ["received"]
        assert timeline[0]["reporter_sub"] == REPORTER
        assert timeline[0]["at"]

    def test_every_status_the_reporter_cares_about_maps_to_an_event(self):
        for status in ("open", "triaged", "fixing", "fixed", "rejected", "closed"):
            assert notify.event_for_status(status) in notify.REPORTER_EVENTS

    def test_an_unknown_event_is_refused(self, seeded):
        with pytest.raises(ValueError):
            notify.notify_reporter(seeded, report(seeded), event="hmm",
                                   tenant_id=TENANT)

    def test_the_timeline_is_tenant_scoped(self, seeded):
        issue = report(seeded)
        notify.notify_reporter(seeded, issue, event="received", tenant_id=TENANT)
        assert notify.reporter_notifications(seeded, OTHER_TENANT,
                                             issue["issue_id"]) == []
