from contextlib import nullcontext

from services.api._teams_coverage_policy import coverage_policy_issues


class _Store:
    def __init__(self, row):
        self.row = row

    def _conn(self):
        return nullcontext(object())

    def _fetchone(self, _connection, _sql, _params):
        return self.row


def _definition(mode: str) -> dict:
    return {
        "steps": [
            {
                "id": "source", "config": {"skill_spec": {"operations": [{
                    "kind": "fetch",
                    "params": {"source": "recording", "recording_id": "rec-1"},
                }]}},
            },
            {
                "id": "sink", "activity": "dataset_store", "depends_on": ["source"],
                "config": {"coverage_mode": mode},
            },
        ],
    }


def test_readiness_rejects_missing_recording():
    issues = coverage_policy_issues(_definition("previous_day"), _Store(None), "tenant-a")
    assert [issue["code"] for issue in issues] == ["SOURCE_COVERAGE_UNDEFINED"]


def test_readiness_accepts_previous_day_without_date_control():
    assert coverage_policy_issues(
        _definition("previous_day"), _Store({"recorded_steps": []}), "tenant-a",
    ) == []


def test_readiness_rejects_runtime_mode_mismatch():
    issues = coverage_policy_issues(
        _definition("run_input_range"), _Store({"recorded_steps": []}), "tenant-a",
    )
    assert [issue["code"] for issue in issues] == ["SOURCE_DATE_MODE_MISMATCH"]
