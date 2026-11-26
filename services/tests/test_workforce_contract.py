"""``/workers`` ↔ OpenAPI contract — read BOTH sides, field by field (T-2, R-2).

The acceptance criterion in R-2 is a "contract test ``/workers`` ↔ schema
OpenAPI". This file is that test: it loads
``contracts/openapi/agentos-core.yaml`` (the source of truth) and the live
FastAPI app, then compares them instead of restating the contract in Python —
so a drift on EITHER side fails here rather than at runtime in the FE.

Checks:
  1. Every ``/workers*`` path + verb in the contract is registered in the app
     (and the app registers no extra verb on those paths).
  2. Routes are declared WITHOUT the ``/api`` prefix (the ingress strips it).
  3. A real ``Worker`` response body validates against the ``Worker`` schema —
     including ``additionalProperties: false``, so a leaked column fails.
  4. A real ``WorkerPage`` body validates against ``WorkerPage`` (``PageMeta``
     allOf + items).
  5. The query parameters the contract declares are all accepted.
  6. Request bodies reject unknown fields, matching
     ``additionalProperties: false`` on ``WorkerCreate`` / ``WorkerPatch``.
  7. The ``WorkerId`` pattern is what the API actually mints.
"""
from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import pytest
import yaml

from services.runtime.workers import org_seed

CONTRACT = Path(__file__).resolve().parents[2] / "contracts/openapi/agentos-core.yaml"


@pytest.fixture(scope="module")
def spec() -> dict:
    return yaml.safe_load(CONTRACT.read_text(encoding="utf-8"))


@pytest.fixture
def client(pg_store):
    from fastapi.testclient import TestClient
    from services.api.auth import make_dev_token

    org_seed.seed_organisation(pg_store)
    with patch("services.api.app._store", pg_store):
        from services.api.app import app

        c = TestClient(app, raise_server_exceptions=False)
        yield c, {"Authorization": f"Bearer {make_dev_token('finance.lead')}"}


def _validator(spec: dict, schema_name: str):
    """A jsonschema validator for one component schema, with ``$ref`` resolution
    against the whole document (``components.schemas``)."""
    import jsonschema

    schema = dict(spec["components"]["schemas"][schema_name])
    schema["components"] = spec["components"]
    return jsonschema.Draft202012Validator(schema)


def _page_validator(spec: dict, schema_name: str):
    """Validator for a ``*Page`` schema with its ``allOf`` branches MERGED.

    Needed because of a contract defect (see
    :func:`test_page_schemas_carry_the_known_additional_properties_defect` and the
    handoff's INTEGRATION REQUEST): every ``*Page`` is
    ``allOf: [PageMeta, {properties: {items}}]`` while ``PageMeta`` declares
    ``additionalProperties: false``. Under JSON Schema each ``allOf`` branch is
    evaluated independently, so ``items`` is an "additional property" to the
    ``PageMeta`` branch and **no instance can ever validate** — the schema is
    unsatisfiable as written.

    This helper validates against the obvious INTENT: the union of both branches'
    properties, with ``additionalProperties: false`` applied to that union — so a
    leaked field still fails the test, and the test keeps passing unchanged once
    the contract is repaired.
    """
    import jsonschema

    raw = spec["components"]["schemas"][schema_name]
    merged: dict = {"type": "object", "properties": {}, "required": [],
                    "additionalProperties": False,
                    "components": spec["components"]}
    for branch in raw.get("allOf", [raw]):
        if "$ref" in branch:
            branch = spec["components"]["schemas"][branch["$ref"].rsplit("/", 1)[-1]]
        merged["properties"].update(branch.get("properties", {}))
        merged["required"].extend(branch.get("required", []))
    merged["required"] = sorted(set(merged["required"]) | set(raw.get("required", [])))
    return jsonschema.Draft202012Validator(merged)


def _worker_paths(spec: dict) -> dict[str, set[str]]:
    return {
        path: {v for v in verbs if v in
               {"get", "post", "patch", "put", "delete"}}
        for path, verbs in spec["paths"].items() if path.startswith("/workers")
    }


# ── 1 + 2. Paths and verbs ───────────────────────────────────────────────────

def test_every_contract_path_and_verb_is_registered(client, spec):
    c, _ = client
    registered: dict[str, set[str]] = {}
    for route in c.app.routes:
        path = getattr(route, "path", None)
        if path and path.startswith("/workers"):
            registered.setdefault(path, set()).update(
                m.lower() for m in getattr(route, "methods", set())
                if m.lower() != "head")
    for path, verbs in _worker_paths(spec).items():
        assert path in registered, f"{path} is in the contract but not registered"
        missing = verbs - registered[path]
        assert not missing, f"{path}: contract verbs not registered: {sorted(missing)}"


def test_no_route_is_declared_with_the_api_prefix(client):
    """§5.6: the ingress rewrites ``/api(/|$)(.*)`` → ``/$2``, so a decorator that
    carries ``/api/`` would be unreachable in the cluster."""
    c, _ = client
    for route in c.app.routes:
        path = getattr(route, "path", "") or ""
        if "worker" in path:
            assert not path.startswith("/api/"), path


def test_the_retired_v2_verbs_are_not_registered(client, spec):
    """``PUT /workers/{id}``, ``DELETE /workers/{id}`` and ``PUT …/config`` are not
    in the contract; they must not exist in the app either."""
    c, _ = client
    registered = {
        (getattr(r, "path", ""), m.lower())
        for r in c.app.routes for m in getattr(r, "methods", set())
    }
    assert ("/workers/{worker_id}", "put") not in registered
    assert ("/workers/{worker_id}", "delete") not in registered
    assert not any(p.endswith("/config") and "worker" in p for p, _m in registered)


# ── 3 + 4. Response bodies validate against the schemas ──────────────────────

def _create(c, headers, **body):
    return c.post("/workers", json={"display_name": "An Hợp Đồng"} | body,
                  headers=headers)


def test_created_worker_validates_against_the_worker_schema(client, spec, pg_store):
    c, headers = client
    with pg_store._conn() as conn:
        unit = dict(pg_store._fetchone(
            conn, "SELECT id FROM org_units WHERE tenant_id=%s AND slug=%s",
            ("fptshop", "finance-tax")))["id"]
        role = dict(pg_store._fetchone(
            conn, "SELECT id FROM job_roles WHERE tenant_id=%s AND name=%s",
            ("fptshop", "Chuyên viên thuế")))["id"]
    r = _create(c, headers, org_unit_id=unit, job_role_id=role,
                manager_sub="the.manager")
    assert r.status_code == 201, r.text
    _validator(spec, "Worker").validate(r.json())


def test_minimal_worker_validates_against_the_worker_schema(client, spec):
    """A worker with no job role / no org unit must still satisfy the schema
    (``job_role``/``org_unit`` are ``oneOf [ref, null]``)."""
    c, headers = client
    r = _create(c, headers)
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["job_role"] is None and body["org_unit"] is None
    _validator(spec, "Worker").validate(body)


def test_list_validates_against_the_worker_page_schema(client, spec):
    c, headers = client
    _create(c, headers)
    body = c.get("/workers", headers=headers).json()
    _page_validator(spec, "WorkerPage").validate(body)


def test_archive_validates_against_the_lifecycle_ack_schema(client, spec):
    c, headers = client
    wid = _create(c, headers).json()["worker_id"]
    body = c.post(f"/workers/{wid}/archive", headers=headers).json()
    _validator(spec, "WorkerLifecycleAck").validate(body)


def test_patch_and_transfer_return_a_valid_worker(client, spec):
    c, headers = client
    wid = _create(c, headers).json()["worker_id"]
    patched = c.patch(f"/workers/{wid}", json={"workplace": "any"},
                      headers=headers)
    _validator(spec, "Worker").validate(patched.json())
    moved = c.post(f"/workers/{wid}/transfer", json={"to_sub": "next.owner"},
                   headers=headers)
    _validator(spec, "Worker").validate(moved.json())


def test_page_schemas_carry_the_known_additional_properties_defect(spec):
    """Pin the contract defect the INTEGRATION REQUEST must fix.

    ``PageMeta.additionalProperties = false`` combined with
    ``*Page: allOf [PageMeta, {items}]`` is unsatisfiable (see
    :func:`_page_validator`). It affects EVERY paginated surface in this wave, so
    the fix belongs in the contract, not in six routers. This test states the
    facts the fix must change; it is the evidence behind the request, and the two
    assertions below tell the integration stage exactly which knob moved.
    """
    page_names = [
        name for name, schema in spec["components"]["schemas"].items()
        if isinstance(schema, dict) and any(
            b.get("$ref", "").endswith("/PageMeta")
            for b in schema.get("allOf", []) if isinstance(b, dict))
    ]
    # FeedbackPage joined in ecc3d137 (feedback channel, #1809) — same allOf shape.
    assert set(page_names) == {"WorkerPage", "SkillPage", "RunPage", "DevicePage",
                               "IssuePage", "CatalogPage", "FeedbackPage"}, page_names
    meta_closed = spec["components"]["schemas"]["PageMeta"].get("additionalProperties")
    if meta_closed is False:
        pytest.skip(
            "known contract defect: PageMeta is closed while every *Page composes it "
            "via allOf + items — unsatisfiable. See the workforce INTEGRATION "
            "REQUEST; this test turns into a real assertion once it is fixed.")
    # After the fix: the page schema must validate a real body directly.
    assert meta_closed is None or meta_closed is True


def test_worker_schema_forbids_extra_properties(spec):
    """Guard the guard: if the contract ever drops ``additionalProperties: false``,
    the leak tests above stop meaning anything."""
    assert spec["components"]["schemas"]["Worker"]["additionalProperties"] is False
    for name in ("WorkerCreate", "WorkerPatch", "OwnerTransfer"):
        assert spec["components"]["schemas"][name]["additionalProperties"] is False


# ── 5. Query parameters ──────────────────────────────────────────────────────

def test_every_declared_query_parameter_is_accepted(client, spec):
    c, headers = client
    names: list[str] = []
    for param in spec["paths"]["/workers"]["get"]["parameters"]:
        if "$ref" in param:
            ref = param["$ref"].rsplit("/", 1)[-1]
            names.append(spec["components"]["parameters"][ref]["name"])
        else:
            names.append(param["name"])
    assert set(names) == {"org_unit", "visibility", "status", "q", "cursor", "limit"}
    sample = {"org_unit": "finance-tax", "visibility": "personal",
              "status": "active", "q": "An", "limit": 10}
    r = c.get("/workers", params=sample, headers=headers)
    assert r.status_code == 200, r.text
    _page_validator(spec, "WorkerPage").validate(r.json())


def test_limit_bounds_match_the_contract(client, spec):
    c, headers = client
    limit = spec["components"]["parameters"]["Limit"]["schema"]
    assert c.get("/workers", params={"limit": limit["maximum"]},
                 headers=headers).status_code == 200
    assert c.get("/workers", params={"limit": limit["maximum"] + 1},
                 headers=headers).status_code == 422
    assert c.get("/workers", params={"limit": 0}, headers=headers).status_code == 422


# ── 6 + 7. Request bodies and the id pattern ─────────────────────────────────

def test_request_bodies_reject_unknown_fields(client):
    c, headers = client
    assert _create(c, headers, nope=1).status_code == 422
    wid = _create(c, headers).json()["worker_id"]
    assert c.patch(f"/workers/{wid}", json={"nope": 1},
                   headers=headers).status_code == 422
    assert c.post(f"/workers/{wid}/transfer", json={"to_sub": "x", "nope": 1},
                  headers=headers).status_code == 422


def test_minted_ids_match_the_worker_id_pattern(client, spec):
    import re

    c, headers = client
    pattern = spec["components"]["schemas"]["WorkerId"]["pattern"]
    wid = _create(c, headers).json()["worker_id"]
    assert re.fullmatch(pattern, wid), f"{wid} violates {pattern}"


def test_visibility_and_status_enums_match_the_ddl_vocabulary(spec):
    """Contract ↔ database CHECK sets must agree, or a lawful API value becomes a
    Postgres constraint violation at write time."""
    from services.runtime.migrations._status_vocab import VOCAB
    from services.runtime.workers import roster_store

    assert set(spec["components"]["schemas"]["Visibility"]["enum"]) == set(
        VOCAB["workers"]["visibility"].values)
    assert set(spec["components"]["schemas"]["WorkerStatus"]["enum"]) == set(
        VOCAB["workers"]["status"].values)
    assert set(spec["components"]["schemas"]["Workplace"]["enum"]) == set(
        VOCAB["workers"]["workplace"].values)
    # …and the store validates exactly those sets (no third copy drifting).
    assert set(roster_store.VISIBILITIES) == set(
        spec["components"]["schemas"]["Visibility"]["enum"])
    assert set(roster_store.STATUSES) == set(
        spec["components"]["schemas"]["WorkerStatus"]["enum"])
    assert set(roster_store.WORKPLACES) == set(
        spec["components"]["schemas"]["Workplace"]["enum"])
