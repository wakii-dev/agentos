"""The test runs of a source draft, and the publish gate's answer about them (spec
``workflow-create-api`` R-10; review #3320 P1-4; harness **Validation**).

A draft may be published when one of its test runs passed: a run pinned to a draft row
with the draft's definition hash, ``succeeded``, and ``completed`` or ``rejected`` by an
approver (``run_outcome``: a person's "no" is a recorded decision, not a failure — and the
only clean test of a draft whose steps after the approval write to a real system). When
none passed, the refusal says what the draft's runs are and the ONE thing to do next.
"""

from __future__ import annotations

from .errors import AppException, workflow_problem

#: outcomes of a ``succeeded`` run that make it a passing test run of its draft
PASSING_OUTCOMES = ("completed", "rejected")
#: a run in one of these will not move again (``store._RUN_TERMINAL_STATUSES``)
RUN_ENDED = ("succeeded", "partially_failed", "failed", "cancelled", "degraded")
#: how many of the draft's test runs a refusal lists (newest first)
REFUSAL_RUNS = 20


def draft_test_runs(cur, wf_id: str, dhash: str) -> list[dict]:
    """``[{run_id, status, outcome}]`` of every test run of a definition with hash
    ``dhash`` (grants stripped): the runs pinned to a draft row of ``wf_id``."""
    from services.runtime.dataset_read_access import strip_authorization_grants
    from services.runtime.workflow_versions import SNAPSHOT_PUBLISHED_BY, definition_hash
    from services.runtime.workflow_versions._common import coerce_definition, rowval

    cur.execute(
        "SELECT r.run_id, r.status, r.outcome, v.definition_json FROM runs r "
        "JOIN workflow_versions v ON v.id = r.workflow_version_id WHERE v.workflow_id=%s "
        "AND v.published_by=%s ORDER BY r.run_id",
        (wf_id, SNAPSHOT_PUBLISHED_BY),
    )
    return [
        {
            "run_id": rowval(r, "run_id", 0),
            "status": rowval(r, "status", 1),
            "outcome": rowval(r, "outcome", 2),
        }
        for r in cur.fetchall() or []
        if definition_hash(
            strip_authorization_grants(coerce_definition(rowval(r, "definition_json", 3)))
        )
        == dhash
    ]


def passes(run: dict) -> bool:
    return run["status"] == "succeeded" and run["outcome"] in PASSING_OUTCOMES


def passing_test_runs(cur, wf_id: str, dhash: str) -> list[str]:
    """Run ids of the passing test runs of a definition with hash ``dhash``: ``succeeded``
    and ``completed`` or ``rejected`` by an approver (module docstring)."""
    return [r["run_id"] for r in draft_test_runs(cur, wf_id, dhash) if passes(r)]


def next_for(runs: list[dict]) -> tuple[str, str, str, str, str]:
    """``(next, detail vi, detail en, resolution vi, resolution en)`` of a refused publish,
    from the draft's test runs: the ONE thing to do now. Pure."""
    states = [str(r.get("status") or "") for r in runs]
    if "awaiting_approval" in states:
        n = states.count("awaiting_approval")
        return (
            "decide_approval",
            f"{n} lượt chạy thử đang chờ người duyệt.",
            f"{n} test run(s) wait for an approver.",
            "Duyệt hoặc từ chối phiếu của lượt chạy thử trên Portal, rồi publish lại. Một "
            "lượt bị từ chối cũng là lượt chạy thử đạt.",
            "Approve or reject the test run's approval in the Portal, then publish again. "
            "A rejected run is a passing test run too.",
        )
    if any(s not in RUN_ENDED for s in states):
        return (
            "wait",
            "Lượt chạy thử chưa xong.",
            "A test run has not finished.",
            "Chờ lượt chạy xong (GET /runs/{run_id}) rồi publish lại.",
            "Wait for the run to finish (GET /runs/{run_id}), then publish again.",
        )
    if runs:
        return (
            "fix_and_rerun",
            "Mọi lượt chạy thử của bản nháp đều không đạt.",
            "Every test run of the draft failed.",
            "Xem bước lỗi ở GET /runs/{run_id}, sửa bản nháp (source-edits, publish: "
            "false) rồi chạy thử lại; không thử được trên CI thì gửi lại với force=true "
            "và reason.",
            "Read the failed step in GET /runs/{run_id}, fix the draft (source-edits, "
            "publish: false) and test it again; when it cannot be tested on CI resend "
            "with force=true and a reason.",
        )
    return (
        "start_test_run",
        "Chưa có lượt chạy thử nào.",
        "No test run yet.",
        "Chạy thử bằng POST /runs với workflow_version_id của bản nháp; không thử được "
        "trên CI thì gửi lại với force=true và reason.",
        "Test it with POST /runs and the draft's workflow_version_id; when it cannot be "
        "tested on CI resend with force=true and a reason.",
    )


def no_test_run(wf_id: str, draft: dict, runs: list[dict]) -> AppException:
    step, vi, en, fix_vi, fix_en = next_for(runs)
    return workflow_problem(
        "RESOURCE_CONFLICT",
        scope="workflow",
        resource_id=wf_id,
        detail=f"Bản nháp {draft['version']} chưa có lượt chạy thử nào đạt (succeeded; "
        f"completed hoặc bị người duyệt từ chối). {vi}",
        detail_en=f"Draft {draft['version']} has no passing test run (succeeded; completed "
        f"or rejected by an approver). {en}",
        resolution=fix_vi,
        resolution_en=fix_en,
        extensions={
            "reason": "no_passing_test_run",
            "version_id": draft["id"],
            "next": step,
            "test_runs": runs[-REFUSAL_RUNS:][::-1],
        },
    )


__all__ = [
    "PASSING_OUTCOMES",
    "draft_test_runs",
    "next_for",
    "no_test_run",
    "passes",
    "passing_test_runs",
]
