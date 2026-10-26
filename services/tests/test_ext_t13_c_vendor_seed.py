"""mcp-external-gateway T-13 C1/C3 — the boot seed of vendor profiles and the R-11
allow-list ⇄ dialed-host check, against PostgreSQL (``pg_conn`` / ``pg_store``).

C1 ownership rule (``vendor_profiles.seed_profiles``): absent ⇒ insert (seed); seed row with
another hash ⇒ shipped upgrade; admin-edited row ⇒ kept + reported as drift; retired ⇒
never revived; second run = no change. The boot path ``seed_registries`` calls it.
C3: an allowed host no active profile dials (except reserved ``.test`` placeholders) is
reported and the external-gateway render refuses."""
from __future__ import annotations

import copy
import importlib.util
import json
import logging
from pathlib import Path

import pytest

from services.runtime.tools import mcp_endpoints as reg
from services.runtime.tools import vendor_profiles as vp

ROOT = Path(__file__).resolve().parents[2]
SHIPPED = sorted(p.stem for p in vp.SHIPPED_DIR.glob("*.json"))


def _versions(conn) -> int:
    with conn.cursor() as cur:
        cur.execute("SELECT count(*) AS n FROM vendor_profile_versions")
        return cur.fetchone()["n"]


# ── C1: seed ownership ──────────────────────────────────────────────────────────────────

def test_fresh_db_gets_exactly_the_six_shipped_profiles_and_a_rerun_changes_nothing(pg_conn):
    first = vp.seed_profiles(pg_conn, vp.SHIPPED_DIR)
    assert [o["outcome"] for o in first] == ["inserted"] * 6
    rows = vp.active_profiles(pg_conn)
    assert sorted(r["server_key"] for r in rows) == SHIPPED and len(SHIPPED) == 6
    assert "acme-social" not in {r["server_key"] for r in vp.list_profiles(pg_conn)}
    assert {r["source"] for r in rows} == {"seed"}
    n = _versions(pg_conn)
    again = vp.seed_profiles(pg_conn, vp.SHIPPED_DIR)
    assert [o["outcome"] for o in again] == ["unchanged"] * 6
    assert not any(o["changed"] for o in again) and _versions(pg_conn) == n


def _copy_dir(tmp_path: Path, key: str, doc: dict) -> Path:
    (tmp_path / f"{key}.json").write_text(json.dumps(doc), encoding="utf-8")
    return tmp_path


def _shipped(key: str) -> dict:
    return json.loads((vp.SHIPPED_DIR / f"{key}.json").read_text(encoding="utf-8"))


def test_a_shipped_upgrade_updates_a_seed_row(pg_conn, tmp_path):
    vp.seed_profiles(pg_conn, vp.SHIPPED_DIR)
    newer = _shipped("zalo-oa")
    newer["timeout_s"] = newer["timeout_s"] + 1
    (out,) = vp.seed_profiles(pg_conn, _copy_dir(tmp_path, "zalo-oa", newer))
    assert out["outcome"] == "updated" and out["row"]["version"] == 2
    assert vp.get_profile(pg_conn, "zalo-oa")["profile"]["timeout_s"] == newer["timeout_s"]


def test_an_admin_edited_row_is_kept_and_reported_as_drift(pg_conn, tmp_path):
    vp.seed_profiles(pg_conn, vp.SHIPPED_DIR)
    edited = _shipped("meta-pages")
    edited["timeout_s"] = 7
    vp.upsert_profile(pg_conn, edited, actor="admin.portal", reason="tune timeout")
    newer = _shipped("meta-pages")
    newer["timeout_s"] = 9
    (out,) = vp.seed_profiles(pg_conn, _copy_dir(tmp_path, "meta-pages", newer))
    assert out["outcome"] == "admin_drift" and out["changed"] is False
    row = vp.get_profile(pg_conn, "meta-pages")
    assert row["source"] == "admin" and row["profile"]["timeout_s"] == 7
    (same,) = vp.seed_profiles(pg_conn, _copy_dir(tmp_path, "meta-pages", edited))
    assert same["outcome"] == "unchanged"


def test_a_retired_row_is_never_revived_by_the_seed(pg_conn):
    vp.seed_profiles(pg_conn, vp.SHIPPED_DIR)
    vp.retire_profile(pg_conn, "tiktok-ads", actor="admin.portal", reason="contract ended")
    out = {o["row"]["server_key"]: o for o in vp.seed_profiles(pg_conn, vp.SHIPPED_DIR)}
    assert out["tiktok-ads"]["outcome"] == "retired"
    assert vp.get_profile(pg_conn, "tiktok-ads")["status"] == "retired"


def test_the_boot_path_seeds_the_vendor_profiles(pg_store, caplog):
    """``seed_registries`` (the canonical boot seed) → ``seed_vendor_profiles``: red if the
    call is removed from the boot path."""
    from services.api import _app_bootstrap as boot

    boot.seed_registries(pg_store)
    with pg_store._conn() as conn:  # noqa: SLF001 — the canonical pooled door
        assert sorted(r["server_key"] for r in vp.active_profiles(conn)) == SHIPPED
    assert boot.seed_vendor_profiles(pg_store) == {"unchanged": 6}


def test_a_refused_seed_logs_error_and_never_crashes_boot(pg_store, monkeypatch, tmp_path,
                                                         caplog):
    from services.api import _app_bootstrap as boot

    bad = _shipped("zalo-oa")
    bad["tools"]["send_cs_message"].pop("recipient_arg")
    monkeypatch.setattr(vp, "SHIPPED_DIR", _copy_dir(tmp_path, "zalo-oa", bad))
    with caplog.at_level(logging.ERROR, logger="agentos.api"):
        assert boot.seed_vendor_profiles(pg_store) is None
    assert "seed_invalid" in caplog.text and "recipient_arg" in caplog.text


# ── C3: allowed_hosts ⇄ dialed hosts ────────────────────────────────────────────────────

def _endpoint(conn, key: str, hosts: list[str], env: str = "uat",
              base_url: str = "https://openapi.zalo.me") -> None:
    reg.upsert_endpoint(conn, server_key=key, environment=env, actor="test.t13",
                        fields={"zone": "external", "base_url": base_url,
                                "auth_method": "client_credentials", "allowed_hosts": hosts})


def test_a_host_no_profile_dials_is_surplus_and_placeholders_are_exempt(pg_conn):
    vp.seed_profiles(pg_conn, vp.SHIPPED_DIR)
    _endpoint(pg_conn, "zalo-oa", ["openapi.zalo.me", "oauth.zaloapp.com"])
    assert vp.allowed_host_surplus(pg_conn, "uat") == []
    _endpoint(pg_conn, "zalo-oa", ["openapi.zalo.me", "oauth.zaloapp.com", "graph.facebook.com",
                                   "api.zalo-oa.test"])
    assert vp.allowed_host_surplus(pg_conn, "uat") == [
        {"server_key": "zalo-oa", "host": "graph.facebook.com"}]
    assert vp.allowed_host_surplus(pg_conn, "ci") == []      # another environment


def test_a_ci_row_listing_a_real_host_is_surplus(pg_conn):
    vp.seed_profiles(pg_conn, vp.SHIPPED_DIR)
    _endpoint(pg_conn, "tiktok-ads", ["business-api.tiktok.com"], env="ci",
              base_url="http://vendor-mock.agentos-external.svc.cluster.local:8000/tiktok-ads")
    assert vp.allowed_host_surplus(pg_conn, "ci") == [
        {"server_key": "tiktok-ads", "host": "business-api.tiktok.com"}]


def test_render_refuses_a_surplus_host(pg_conn):
    spec = importlib.util.spec_from_file_location(
        "render_ext_t13c", ROOT / "scripts" / "render_external_gateway_values.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    vp.seed_profiles(pg_conn, vp.SHIPPED_DIR)
    doc = json.loads((ROOT / "infra/helm/agentos-mcp-external-gateway/registry-local.json")
                     .read_text(encoding="utf-8"))
    for key, row in doc["rows"].items():
        if key in SHIPPED:
            reg.upsert_endpoint(pg_conn, server_key=key, environment="ci", actor="test.t13",
                                fields={**doc["common"], **row})
    assert mod.render_overlay(pg_conn, "ci")["environment"] == "ci"
    row = copy.deepcopy(doc["rows"]["zalo-oa"])
    row["allowed_hosts"] = [*row["allowed_hosts"], "openapi.zalo.me"]
    reg.upsert_endpoint(pg_conn, server_key="zalo-oa", environment="ci", actor="test.t13",
                        fields={**doc["common"], **row})
    with pytest.raises(mod.RenderRefused, match="zalo-oa=openapi.zalo.me"):
        mod.render_overlay(pg_conn, "ci")
