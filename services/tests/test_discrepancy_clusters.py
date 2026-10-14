"""ER-1 generic discrepancy-cluster unit and HTTP contract tests."""
from __future__ import annotations

import math
import json
from pathlib import Path
from string import Formatter

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from services.api.config_validation import DiscrepancyClusterPolicy
from services.api.discrepancy_clusters import classify_discrepancies


@pytest.fixture(autouse=True)
def _http_env(monkeypatch, tmp_path):
    monkeypatch.setenv("LLM_MOCK", "1")
    monkeypatch.setenv("AGENTOPS_DEV_AUTH", "1")
    monkeypatch.setenv("TEAMS_UPLOAD_DIR", str(tmp_path / "uploads"))
    monkeypatch.setenv("AGENT_TYPE_PROPOSALS_PATH", str(tmp_path / "proposals.json"))


@pytest.fixture
def client():
    from services.api.routes_teams import _reset_directive_history, _reset_rate_limits
    from services.api.teams_session_store import reset_store
    import services.api.app as app_mod

    reset_store()
    _reset_rate_limits()
    _reset_directive_history()
    with TestClient(app_mod.app, raise_server_exceptions=False) as test_client:
        yield test_client
    reset_store()
    _reset_rate_limits()
    _reset_directive_history()


@pytest.fixture
def auth_headers(client: TestClient) -> dict:
    response = client.post(
        "/auth/login", json={"username": "finance.lead", "password": "demo"}
    )
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


@pytest.fixture
def flag_on(monkeypatch):
    import services.api.routes_intake as routes_intake

    monkeypatch.setattr(routes_intake, "_intake_structured_enabled", lambda tenant_id: True)


def _golden(*rows: tuple[object, object], tolerance: float = 0.01) -> dict:
    return {
        "match_pct": 0.0,
        "missing": [],
        "extra": [],
        "value_differs": [
            {"key": {"id": f"k{i}"}, "col": "amount", "actual": actual, "expected": expected}
            for i, (actual, expected) in enumerate(rows)
        ],
        "tolerance": tolerance,
        "truncated": False,
    }


@pytest.mark.parametrize(
    "rows,column",
    [
        ([(99, 100), (198, 200), (297, 300)], "amount"),
        ([(49.5, 50), (69.3, 70), (89.1, 90)], "duration"),
    ],
)
def test_systematic_ratio_is_generic_across_domains(rows, column):
    golden = _golden(*rows)
    for row in golden["value_differs"]:
        row["col"] = column
    out = classify_discrepancies(golden)
    cluster = out["clusters"][0]
    assert cluster["reason_code"] == "systematic_ratio"
    assert cluster["evidence"]["ratio"] == pytest.approx(0.99)
    assert cluster["suggested_fix"] == {
        "op": "derive", "params": {}, "requires_user_input": True,
    }
    assert out["unclassified_count"] == 0
    assert out["classification_complete"] is True


def test_ratio_needs_minimum_observations_and_effect():
    assert classify_discrepancies(_golden((99, 100), (198, 200)))["clusters"] == []
    near_one = _golden((100.05, 100), (200.1, 200), (300.15, 300), tolerance=0.01)
    assert classify_discrepancies(near_one)["clusters"] == []


def test_unmatched_keys_are_not_fuzzy_paired_or_given_a_fake_crosswalk_op():
    golden = _golden()
    golden["missing"] = [{"id": "customer-a"}]
    golden["extra"] = [{"id": "customer-b"}]
    out = classify_discrepancies(golden)
    cluster = out["clusters"][0]
    assert cluster["reason_code"] == "unmatched_key"
    assert cluster["evidence"]["deterministic_pairing"] is False
    assert cluster["suggested_fix"]["op"] == "derive"
    assert cluster["suggested_fix"]["requires_user_input"] is True
    assert [row["bucket"] for row in cluster["rows"]] == ["missing", "extra"]


def test_tolerance_cluster_is_bounded_and_uses_reconcile_patch():
    golden = _golden((10.15, 10), (20.12, 20), (30.18, 30), tolerance=0.1)
    out = classify_discrepancies(golden)
    cluster = out["clusters"][0]
    assert cluster["reason_code"] == "tolerance"
    assert cluster["suggested_fix"]["op"] == "reconcile"
    assert cluster["suggested_fix"]["params"]["tolerance"] == pytest.approx(0.18)


def test_tolerance_zero_large_delta_and_single_row_stay_unclassified():
    assert classify_discrepancies(_golden((1, 2), (3, 4), (5, 6), tolerance=0))["clusters"] == []
    assert classify_discrepancies(_golden((11, 10), (21, 20), (31, 30), tolerance=0.1))["clusters"] == []
    assert classify_discrepancies(_golden((10.15, 10), tolerance=0.1))["clusters"] == []


@pytest.mark.parametrize("weak_field,weak_value", [("truncated", True), ("key_error", "bad key")])
def test_weak_oracle_degrades_without_classification(weak_field, weak_value):
    golden = _golden((99, 100), (198, 200), (297, 300))
    golden[weak_field] = weak_value
    out = classify_discrepancies(golden)
    assert out == {
        "clusters": [],
        "unclassified_count": 3,
        "classification_complete": False,
    }


def test_non_finite_and_non_numeric_values_are_never_strong_evidence():
    out = classify_discrepancies(
        _golden((math.inf, 1), (math.nan, 2), (10**400, 3), ("99", 100))
    )
    assert out["clusters"] == []
    assert out["unclassified_count"] == 4


def test_order_and_cluster_ids_are_deterministic_and_pii_free():
    golden = _golden((99, 100), (198, 200), (297, 300))
    golden["missing"] = [{"customer_email": "private@example.invalid"}]
    first = classify_discrepancies(golden)
    second = classify_discrepancies(golden)
    assert first == second
    assert [c["cluster_id"] for c in first["clusters"]] == [
        "systematic_ratio:000", "unmatched_key:000",
    ]
    assert "private" not in " ".join(c["cluster_id"] for c in first["clusters"])


def test_reason_priority_assigns_each_discrepancy_once():
    out = classify_discrepancies(_golden((99, 100), (198, 200), (297, 300)))
    assert [cluster["reason_code"] for cluster in out["clusters"]] == ["systematic_ratio"]
    assert sum(len(cluster["rows"]) for cluster in out["clusters"]) == 3
    assert out["unclassified_count"] == 0


def test_bounded_golden_contract_remains_bounded_after_classification():
    golden = _golden(*[(99, 100)] * 200)
    golden["missing"] = [{"id": f"m{i}"} for i in range(200)]
    golden["extra"] = [{"id": f"e{i}"} for i in range(200)]
    out = classify_discrepancies(golden)
    assert sum(len(cluster["rows"]) for cluster in out["clusters"]) == 600
    assert out["unclassified_count"] == 0


def test_message_catalog_placeholders_match_evidence_contract():
    root = Path(__file__).parents[1] / "ui" / "src" / "i18n"
    catalogs = [json.loads((root / f"{locale}.json").read_text(encoding="utf-8"))
                for locale in ("en", "vi")]
    ratio_and_unmatched = _golden((99, 100), (198, 200), (297, 300))
    ratio_and_unmatched["missing"] = [{"id": "missing"}]
    clusters = classify_discrepancies(ratio_and_unmatched)["clusters"]
    clusters += classify_discrepancies(
        _golden((10.15, 10), (20.12, 20), (30.18, 30), tolerance=0.1)
    )["clusters"]
    assert {cluster["reason_code"] for cluster in clusters} == {
        "systematic_ratio", "unmatched_key", "tolerance",
    }
    for cluster in clusters:
        placeholders = {
            field_name
            for _, field_name, _, _ in Formatter().parse(catalogs[0][cluster["message_key"]])
            if field_name
        }
        assert placeholders == set(cluster["evidence"]) & placeholders
        assert all(
            {
                field_name
                for _, field_name, _, _ in Formatter().parse(catalog[cluster["message_key"]])
                if field_name
            } == placeholders
            for catalog in catalogs[1:]
        )


def test_default_wrapper_does_not_call_classifier_or_change_shape(monkeypatch):
    import services.api._intake_dry_run_clusters as wrapper

    original = {"ok": True, "preview": {"golden": _golden((1, 2))}}
    monkeypatch.setattr(wrapper, "dry_run_for_session", lambda *args: original)

    def unexpected_classifier(golden):
        raise AssertionError("classifier must not run without explicit opt-in")

    monkeypatch.setattr(wrapper, "classify_discrepancies", unexpected_classifier)
    out = wrapper.dry_run_for_session_with_clusters(None, "tenant", "team", [])
    assert out is original
    assert "clusters" not in out["preview"]["golden"]


def test_policy_is_typed_and_frozen():
    policy = DiscrepancyClusterPolicy()
    with pytest.raises(ValidationError):
        DiscrepancyClusterPolicy(ratio_min_coverage=1.1)
    with pytest.raises(ValidationError):
        policy.ratio_epsilon = 0.5


def test_http_opt_in_adds_clusters_without_changing_default_contract(
    client, auth_headers, flag_on,
):
    from services.tests.test_routes_intake import (
        _golden_part,
        _join_definition,
        _new_session,
        _seed_definition,
        _two_samples,
    )

    session_id = _new_session(client, auth_headers)
    _seed_definition(session_id, _join_definition(["key"]))
    base_files = _two_samples(
        {"key": ["k1", "k2", "k3"], "amt": [99, 198, 297]},
        {"key": ["k1", "k2", "k3"], "qty": [1, 2, 3]},
    )["files"]
    expected = _golden_part({
        "key": ["k1", "k2", "k3"], "amt": [100, 200, 300], "qty": [1, 2, 3],
    })
    without_flag = client.post(
        f"/v1/teams/{session_id}/intake/dry-run",
        files=base_files + [expected], headers=auth_headers,
    )
    assert without_flag.status_code == 200, without_flag.text
    assert "clusters" not in without_flag.json()["data"]["preview"]["golden"]

    with_flag = client.post(
        f"/v1/teams/{session_id}/intake/dry-run",
        files=base_files + [expected], data={"include_clusters": "true"}, headers=auth_headers,
    )
    assert with_flag.status_code == 200, with_flag.text
    golden = with_flag.json()["data"]["preview"]["golden"]
    assert golden["classification_complete"] is True
    assert golden["clusters"][0]["reason_code"] == "systematic_ratio"
