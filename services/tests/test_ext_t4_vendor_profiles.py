"""mcp-external-gateway T-4 — vendor_profiles store: JSON Schema + semantic validation,
versioned append-only history, soft retire/restore, seed, host gaps vs mcp_endpoints.
Real PostgreSQL clone (``pg_conn``). A fictitious vendor (``acme-social``) only."""
from __future__ import annotations

import copy
import json

import pytest

from services.runtime.tools import mcp_endpoints as reg
from services.runtime.tools import vendor_profiles as vp

SK = "acme-social"
API_HOST = "graph.acme-social.example"
AUTH_HOST = "auth.acme-social.example"


def _profile(**over) -> dict:
    doc = {
        "server_key": SK,
        "display_name": "Acme Social",
        "kind": "vendor_rest",
        "api_version": "v1",
        "base_url_by_env": {"ci": f"https://{API_HOST}"},
        "auth": {
            "scheme": "oauth2_bearer",
            "oauth": {"authorize_url_by_env": {"ci": f"https://{AUTH_HOST}/authorize"},
                      "token_url_by_env": {"ci": f"https://{AUTH_HOST}/token"},
                      "pkce": True, "scopes": ["pages_read", "pages_manage"],
                      "refresh": "rotating", "token_ttl_hint_s": 3600},
            "app_ref_by_env": {"ci": vp.app_vault_ref(SK, "ci")},
        },
        "account_kinds": ["page"],
        "rate_limit": {"requests_per_s": 5, "burst": 20, "retry_after_header": "Retry-After"},
        "tools": {
            "list_comments": {"method": "GET", "path": "/{api_version}/{post_id}/comments",
                              "returns": {"comments": "$.data"}, "audience": "none",
                              "egress_classes": [], "idempotency": "none"},
            "reply_comment": {"method": "POST", "path": "/{api_version}/{comment_id}/comments",
                              "body": {"message": "$.text"}, "returns": {"reply_id": "$.id"},
                              "audience": "public", "egress_classes": ["marketing_public"],
                              "idempotency": "required"},
        },
    }
    doc.update(over)
    return doc


def _refusal(doc) -> vp.VendorProfileRefused:
    with pytest.raises(vp.VendorProfileRefused) as exc:
        vp.validate_profile(doc)
    return exc.value


def test_schema_file_is_a_valid_draft_2020_12_schema():
    from jsonschema import Draft202012Validator

    Draft202012Validator.check_schema(json.loads(vp.SCHEMA_PATH.read_text()))
    assert vp.validate_profile(_profile())["server_key"] == SK


@pytest.mark.parametrize("mutate, code", [
    (lambda d: d.update(server_key="acme_social"), "schema"),
    (lambda d: d.update(extra=1), "schema"),
    (lambda d: d.update(status="active"), "schema"),        # status lives in the row only
    (lambda d: d.pop("base_url_by_env"), "kind_shape"),
    (lambda d: d["tools"]["reply_comment"].update(host="evil.example"), "schema"),
    (lambda d: d["auth"].update(app_secret="x"), "schema"),
    # R-11: ci may only reference the ci app
    (lambda d: d["auth"]["app_ref_by_env"].update(ci="vault:mcp-ext/acme-social/app/prod"),
     "schema"),
    (lambda d: d["auth"]["app_ref_by_env"].update(ci="vault:mcp-ext/other/app/ci"),
     "app_ref_mismatch"),
    (lambda d: d["auth"].pop("oauth"), "oauth_required"),
    (lambda d: d.update(mcp_url_by_env={"ci": "https://mcp.acme.example"}), "kind_shape"),
    (lambda d: d["tools"]["reply_comment"].update(path="/v1/../admin"), "invalid_path"),
    (lambda d: d["tools"]["reply_comment"].update(path="//evil.example/x"), "invalid_path"),
    (lambda d: d["tools"]["reply_comment"].update(path="/v1/{Bad-Name}"), "invalid_path"),
    (lambda d: d["tools"]["reply_comment"].update(idempotency="none"),
     "write_needs_idempotency"),
    (lambda d: d["tools"]["reply_comment"].update(egress_classes=["fund_report"]),
     "egress_class_forbidden"),
    (lambda d: d["tools"]["reply_comment"].update(egress_classes=["customer_personal_data"]),
     "egress_class_forbidden"),
    (lambda d: d["tools"]["reply_comment"].update(audience="direct",
                                                  egress_classes=["national_id"]),
     "egress_class_forbidden"),
    (lambda d: d["tools"]["reply_comment"].update(audience="direct",
                                                  egress_classes=["unreviewed_class"]),
     "egress_class_forbidden"),
    (lambda d: d["tools"]["reply_comment"].update(egress_classes=[]),
     "egress_classes_required"),
    (lambda d: d["tools"]["list_comments"].update(method="DELETE"),
     "write_needs_idempotency"),
    (lambda d: d.update(base_url_by_env={"ci": "http://graph.acme-social.example"}),
     "insecure_scheme"),
    (lambda d: d["auth"]["oauth"]["token_url_by_env"].update(ci="http://auth.acme.example/t"),
     "insecure_scheme"),
    (lambda d: d["auth"]["oauth"]["token_url_by_env"].update(ci="https://169.254.169.254/t"),
     "blocked_host"),
    (lambda d: d["auth"]["oauth"]["token_url_by_env"].update(
        ci="http://agentos-api.agentos.svc.cluster.local/t"), "internal_host"),
    (lambda d: d["tools"]["reply_comment"].update(
        query={"access_token": "ghp_" + "A1b2C3d4E5f6G7h8I9j0K1l2M3n4O5p6Q7r8"}),
     "looks_like_secret"),
])
def test_refusals(mutate, code):
    doc = copy.deepcopy(_profile())
    mutate(doc)
    assert _refusal(doc).code == code


def test_direct_audience_may_carry_the_recipients_reviewed_personal_data():
    doc = _profile()
    doc["tools"]["reply_comment"].update(audience="direct",
                                         egress_classes=["customer_reference"],
                                         recipient_arg="comment_id")   # T-13 C8
    vp.validate_profile(doc)


def test_post_read_tool_may_skip_idempotency():
    doc = _profile()
    doc["tools"]["search_posts"] = {"method": "POST", "path": "/{api_version}/search",
                                    "body": {"q": "$.q"}, "audience": "none"}
    vp.validate_profile(doc)


def test_in_zone_mock_url_may_be_http():
    doc = _profile()
    doc["auth"]["oauth"]["token_url_by_env"]["ci"] = (
        "http://agentos-mcp-ext-mock.agentos-external.svc.cluster.local/token")
    vp.validate_profile(doc)


def test_vendor_mcp_shape():
    doc = _profile(kind="vendor_mcp", mcp_url_by_env={"ci": f"https://mcp.{API_HOST}/mcp"})
    with pytest.raises(vp.VendorProfileRefused):
        vp.validate_profile(doc)  # still has tools
    del doc["tools"]
    with pytest.raises(vp.VendorProfileRefused):
        vp.validate_profile(doc)  # still has base_url_by_env
    del doc["base_url_by_env"]
    assert vp.validate_profile(doc)["kind"] == "vendor_mcp"


def test_upsert_versions_and_history(pg_conn):
    first = vp.upsert_profile(pg_conn, _profile(), actor="admin.platform", reason="đợt đầu")
    assert first["changed"] and first["row"]["version"] == 1
    again = vp.upsert_profile(pg_conn, _profile(), actor="admin.platform")
    assert not again["changed"] and again["row"]["version"] == 1   # idempotent
    changed = _profile()
    changed["rate_limit"]["burst"] = 10
    second = vp.upsert_profile(pg_conn, changed, actor="admin.b")
    assert second["changed"] and second["row"]["version"] == 2
    assert second["row"]["profile"]["rate_limit"]["burst"] == 10
    hist = vp.list_versions(pg_conn, SK)
    assert [(h["version"], h["action"], h["actor"]) for h in hist] == [
        (1, "create", "admin.platform"), (2, "update", "admin.b")]
    assert hist[0]["reason"] == "đợt đầu" and hist[1]["profile_hash"] == vp.profile_hash(changed)


def test_invalid_profile_writes_nothing(pg_conn):
    bad = _profile()
    bad["tools"]["reply_comment"]["idempotency"] = "none"
    with pytest.raises(vp.VendorProfileRefused):
        vp.upsert_profile(pg_conn, bad, actor="admin")
    assert vp.get_profile(pg_conn, SK) is None and vp.list_versions(pg_conn, SK) == []
    with pytest.raises(vp.VendorProfileRefused) as exc:
        vp.upsert_profile(pg_conn, _profile(), actor="  ")
    assert exc.value.code == "actor_required"


def test_retire_and_restore_are_soft_and_audited(pg_conn):
    vp.upsert_profile(pg_conn, _profile(), actor="admin")
    with pytest.raises(vp.VendorProfileRefused) as exc:
        vp.retire_profile(pg_conn, SK, actor="admin", reason="")
    assert exc.value.code == "reason_required"
    row = vp.retire_profile(pg_conn, SK, actor="admin", reason="Hãng ngừng hợp tác")
    assert row["status"] == "retired" and row["retired_by"] == "admin" and row["version"] == 2
    assert vp.active_profiles(pg_conn) == []
    with pytest.raises(vp.VendorProfileRefused) as exc:
        vp.upsert_profile(pg_conn, _profile(), actor="seed", source="seed")
    assert exc.value.code == "retired"           # a re-seed never silently revives it
    back = vp.restore_profile(pg_conn, SK, actor="admin")
    assert back["status"] == "active" and back["retired_at"] is None
    assert [h["action"] for h in vp.list_versions(pg_conn, SK)] == [
        "create", "retire", "restore"]


def test_seed_is_all_or_nothing(pg_conn, tmp_path):
    (tmp_path / f"{SK}.json").write_text(json.dumps(_profile()))
    other = _profile(server_key="beta-shop")
    other["auth"]["app_ref_by_env"] = {"ci": vp.app_vault_ref("beta-shop", "ci")}
    other["tools"]["reply_comment"]["egress_classes"] = ["payroll"]
    (tmp_path / "beta-shop.json").write_text(json.dumps(other))
    with pytest.raises(vp.VendorProfileRefused) as exc:
        vp.seed_profiles(pg_conn, tmp_path)
    assert exc.value.code == "seed_invalid"
    assert vp.list_profiles(pg_conn) == []
    (tmp_path / "beta-shop.json").unlink()
    (tmp_path / "wrong-name.json").write_text(json.dumps(_profile()))
    with pytest.raises(vp.VendorProfileRefused) as exc:
        vp.seed_profiles(pg_conn, tmp_path)
    assert exc.value.code == "seed_name_mismatch"
    (tmp_path / "wrong-name.json").unlink()
    out = vp.seed_profiles(pg_conn, tmp_path)
    assert [o["row"]["source"] for o in out] == ["seed"]
    assert vp.seed_profiles(pg_conn, tmp_path)[0]["changed"] is False


def test_profile_host_gaps_against_the_endpoint_allow_list(pg_conn, monkeypatch):
    monkeypatch.setattr(reg, "known_server_keys", lambda conn: {SK})
    vp.upsert_profile(pg_conn, _profile(), actor="admin")
    assert {g["host"] for g in vp.profile_host_gaps(pg_conn, "ci")} == {AUTH_HOST, API_HOST}
    reg.upsert_endpoint(pg_conn, server_key=SK, environment="ci", actor="admin",
                        fields={"zone": "external", "base_url": f"https://{API_HOST}",
                                "auth_method": "client_credentials",
                                "allowed_hosts": [API_HOST, AUTH_HOST]})
    assert vp.profile_host_gaps(pg_conn, "ci") == []
    assert vp.profile_host_gaps(pg_conn, "prod") == []   # no prod URL in this profile
