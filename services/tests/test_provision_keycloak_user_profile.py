"""PROD Keycloak provisioner must set the user-profile unmanaged-attribute policy (TD-0425)
to ADMIN_EDIT (TD-0628: ENABLED let end users edit their own ``chain`` attribute), and
must provision the human tenant source: ``/chains/<tenant>`` groups + a full-path
``groups`` mapper (TD-0628).

Keycloak 26 reads the user profile from the ``declarative-user-profile`` component, not
from the realm attribute ``kc.user.profile.config`` both realm files carry. Without an
explicit ``PUT /admin/realms/{realm}/users/profile`` the effective policy stays at its
default and Keycloak silently drops ``chain`` / ``departments`` → tokens without ``chain``
→ every request 403 ``NO_TENANT``. The local seeder fixed this; ``provision-keycloak.sh``
(the PROD path) did not.

Offline: the script is SOURCED (its ``main`` only runs when executed) and ``kc_api`` is
replaced by a file-backed fake of the ``/users/profile`` resource. No Keycloak is touched.
"""
from __future__ import annotations

import importlib.util
import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "infra" / "keycloak" / "provision-keycloak.sh"

pytestmark = pytest.mark.skipif(shutil.which("jq") is None, reason="jq is not installed")

_FAKE = r"""
set -euo pipefail
source "$SCRIPT"
KC_REALM=agentos
kc_api() {
  local method="$1" path="$2" body="${3:-}"
  case "${method} ${path}" in
    "GET /admin/realms/agentos/users/profile") cat "$STATE" ;;
    "PUT /admin/realms/agentos/users/profile")
      echo put >> "$PUTS"
      if [ "${STICKY:-1}" = "1" ]; then cp "$body" "$STATE"; fi ;;
    *) echo "unexpected kc_api ${method} ${path}" >&2; exit 97 ;;
  esac
}
"$@"
"""


def _run(tmp_path: Path, profile: dict, *cmd: str, sticky: bool = True):
    state = tmp_path / "profile.json"
    state.write_text(json.dumps(profile))
    puts = tmp_path / "puts"
    puts.write_text("")
    result = subprocess.run(
        ["bash", "-c", _FAKE, "fake", *cmd],
        capture_output=True,
        text=True,
        env={
            "PATH": "/usr/bin:/bin:/usr/local/bin:/opt/homebrew/bin",
            "SCRIPT": str(SCRIPT),
            "STATE": str(state),
            "PUTS": str(puts),
            "STICKY": "1" if sticky else "0",
        },
    )
    return result, json.loads(state.read_text()), puts.read_text().count("put")


_DEFAULT_PROFILE = {
    "attributes": [{"name": "username"}, {"name": "email"}],
    "groups": [{"name": "user-metadata"}],
}


def test_absent_policy_is_set_and_managed_definitions_are_kept(tmp_path: Path) -> None:
    result, state, puts = _run(tmp_path, _DEFAULT_PROFILE, "ensure_user_profile_policy")
    assert result.returncode == 0, result.stderr
    assert puts == 1
    assert state["unmanagedAttributePolicy"] == "ADMIN_EDIT"
    assert state["attributes"] == _DEFAULT_PROFILE["attributes"]
    assert state["groups"] == _DEFAULT_PROFILE["groups"]


def test_already_enabled_is_a_no_op(tmp_path: Path) -> None:
    profile = {**_DEFAULT_PROFILE, "unmanagedAttributePolicy": "ADMIN_EDIT"}
    result, _, puts = _run(tmp_path, profile, "ensure_user_profile_policy")
    assert result.returncode == 0, result.stderr
    assert puts == 0


def test_a_put_that_does_not_stick_fails_closed(tmp_path: Path) -> None:
    result, _, _ = _run(tmp_path, _DEFAULT_PROFILE, "ensure_user_profile_policy", sticky=False)
    assert result.returncode != 0
    assert "unmanagedAttributePolicy is '<absent>' after PUT" in result.stderr


@pytest.mark.parametrize("policy", [None, "ADMIN_VIEW", "ENABLED"])
def test_verify_rejects_a_wrong_effective_policy(tmp_path: Path, policy: str | None) -> None:
    profile = dict(_DEFAULT_PROFILE)
    if policy:
        profile["unmanagedAttributePolicy"] = policy
    result, _, _ = _run(tmp_path, profile, "verify_user_profile_policy")
    assert result.returncode != 0
    assert "verify: user-profile unmanagedAttributePolicy" in result.stderr


def test_verify_accepts_admin_edit(tmp_path: Path) -> None:
    profile = {**_DEFAULT_PROFILE, "unmanagedAttributePolicy": "ADMIN_EDIT"}
    result, _, _ = _run(tmp_path, profile, "verify_user_profile_policy")
    assert result.returncode == 0, result.stderr


def test_main_reconciles_the_policy_before_verify(tmp_path: Path) -> None:
    result = subprocess.run(
        ["bash", "-c", 'source "$1"; declare -f main; declare -f verify', "x", str(SCRIPT)],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr
    body = result.stdout
    main_body = body.split("verify ()")[0]
    assert "ensure_user_profile_policy" in main_body
    assert main_body.index("ensure_user_profile_policy") < main_body.rindex("verify")
    assert "verify_user_profile_policy" in body.split("verify ()", 1)[1]


# ── TD-0628: /chains/<tenant> groups + full-path groups mapper ──────────────────

_FAKE_GROUPS = r"""
set -euo pipefail
source "$SCRIPT"
KC_REALM=agentos
kc_api() {
  local method="$1" path="$2" body="${3:-}"
  echo "${method} ${path}" >> "$CALLS"
  case "${method} ${path}" in
    "GET /admin/realms/agentos/groups?search=chains") cat "$GROUPS" ;;
    "GET /admin/realms/agentos/groups/G1/children?max=500") cat "$KIDS" ;;
    "POST /admin/realms/agentos/groups/G1/children") cat "$body" >> "$POSTED" ;;
    "GET /admin/realms/agentos/clients/C1/protocol-mappers/models") cat "$MAPPERS" ;;
    "POST /admin/realms/agentos/clients/C1/protocol-mappers/models") cat "$body" >> "$POSTED" ;;
    *) echo "unexpected kc_api ${method} ${path}" >&2; exit 97 ;;
  esac
}
"$@"
"""

_GROUPS_MAPPER = {
    "name": "chain-groups", "protocolMapper": "oidc-group-membership-mapper",
    "config": {"claim.name": "groups", "full.path": "true", "access.token.claim": "true"},
}


def _run_groups(tmp_path: Path, *cmd: str, groups=None, kids=None, mappers=None):
    files = {"GROUPS": groups if groups is not None else [{"id": "G1", "path": "/chains"}],
             "KIDS": kids if kids is not None else [],
             "MAPPERS": mappers if mappers is not None else []}
    env = {"PATH": "/usr/bin:/bin:/usr/local/bin:/opt/homebrew/bin", "SCRIPT": str(SCRIPT)}
    for key, value in files.items():
        f = tmp_path / key.lower()
        f.write_text(json.dumps(value))
        env[key] = str(f)
    for key in ("CALLS", "POSTED"):
        (tmp_path / key.lower()).write_text("")
        env[key] = str(tmp_path / key.lower())
    result = subprocess.run(["bash", "-c", _FAKE_GROUPS, "fake", *cmd],
                            capture_output=True, text=True, env=env)
    return result, (tmp_path / "posted").read_text()


def test_template_declares_chain_groups_and_full_path_mapper() -> None:
    realm = json.loads((ROOT / "infra" / "keycloak" / "agentos-realm.template.json").read_text())
    chains = [g for g in realm["groups"] if g["name"] == "chains"]
    assert chains and {c["name"] for c in chains[0]["subGroups"]} >= {"fptshop", "long_chau"}
    for client_id in ("agentos-web", "rai-cowork"):
        client = next(c for c in realm["clients"] if c["clientId"] == client_id)
        mapper = next(m for m in client["protocolMappers"] if m["name"] == "chain-groups")
        assert mapper["protocolMapper"] == "oidc-group-membership-mapper"
        assert mapper["config"]["full.path"] == "true"
        assert mapper["config"]["claim.name"] == "groups"
    assert json.loads(realm["attributes"]["kc.user.profile.config"]) == {
        "unmanagedAttributePolicy": "ADMIN_EDIT"}


def test_upsert_subgroups_creates_only_missing_children(tmp_path: Path) -> None:
    rep = json.dumps({"name": "chains", "subGroups": [{"name": "fptshop"}, {"name": "long_chau"}]})
    result, posted = _run_groups(tmp_path, "upsert_subgroups", "G1", rep,
                                 kids=[{"id": "K1", "name": "fptshop"}])
    assert result.returncode == 0, result.stderr
    assert '"long_chau"' in posted and '"fptshop"' not in posted


def test_add_missing_mappers_adds_chain_groups_to_existing_client(tmp_path: Path) -> None:
    crep = json.dumps({"clientId": "agentos-web",
                       "protocolMappers": [{"name": "chain-tenant"}, _GROUPS_MAPPER]})
    result, posted = _run_groups(tmp_path, "add_missing_mappers", "C1", crep,
                                 mappers=[{"name": "chain-tenant"}])
    assert result.returncode == 0, result.stderr
    assert '"chain-groups"' in posted and '"chain-tenant"' not in posted


@pytest.mark.parametrize("mappers,kids,error", [
    ([], [{"id": "K1", "name": "fptshop"}], "full-path 'chain-groups' groups mapper"),
    ([{**_GROUPS_MAPPER, "config": {**_GROUPS_MAPPER["config"], "full.path": "false"}}],
     [{"id": "K1", "name": "fptshop"}], "full-path 'chain-groups' groups mapper"),
    ([_GROUPS_MAPPER], [], "no /chains/<tenant> group"),
])
def test_verify_chain_groups_fails_closed(tmp_path: Path, mappers, kids, error) -> None:
    result, _ = _run_groups(tmp_path, "verify_chain_groups", json.dumps(mappers), kids=kids)
    assert result.returncode != 0
    assert error in result.stderr


def test_verify_chain_groups_accepts_complete_setup(tmp_path: Path) -> None:
    result, _ = _run_groups(tmp_path, "verify_chain_groups", json.dumps([_GROUPS_MAPPER]),
                            kids=[{"id": "K1", "name": "fptshop"}])
    assert result.returncode == 0, result.stderr


# ── TD-0628: local seeder helpers (infra/keycloak/_chain_groups.py) ─────────────

def _chain_groups_module():
    spec = importlib.util.spec_from_file_location(
        "_chain_groups", ROOT / "infra" / "keycloak" / "_chain_groups.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class _FakeKC:
    def __init__(self, user_groups):
        self.user_groups, self.calls = user_groups, []

    def get(self, path):
        return self.user_groups

    def req(self, method, path, body=None):
        self.calls.append((method, path))


def _boom(msg):
    raise SystemExit(msg)


def test_sync_user_chain_leaves_every_other_chain_and_joins_the_attribute_chain() -> None:
    cg = _chain_groups_module()
    kc = _FakeKC([{"id": "LC", "path": "/chains/long_chau"},
                  {"id": "R", "path": "/finance.operator"}])
    cg.sync_user_chain(kc, "agentos", "U1", "fptshop", {"fptshop": "FS", "long_chau": "LC"})
    assert ("DELETE", "/admin/realms/agentos/users/U1/groups/LC") in kc.calls
    assert ("PUT", "/admin/realms/agentos/users/U1/groups/FS") in kc.calls
    assert not any(path.endswith("/groups/R") for _, path in kc.calls)  # role groups kept


@pytest.mark.parametrize("attrs", [{}, {"chain": []}, {"chain": ["fptshop", "long_chau"]}])
def test_chain_of_requires_exactly_one_chain(attrs) -> None:
    cg = _chain_groups_module()
    with pytest.raises(SystemExit):
        cg.chain_of({"username": "u", "attributes": attrs}, _boom)
    assert cg.chain_of({"username": "u", "attributes": {"chain": ["fptshop"]}}, _boom) == "fptshop"


def test_seeder_and_cowork_share_the_one_groups_mapper_definition() -> None:
    seed = (ROOT / "infra" / "keycloak" / "seed-local-users.py").read_text()
    cowork = (ROOT / "infra" / "keycloak" / "provision-rai-cowork.py").read_text()
    assert 'UNMANAGED_POLICY = "ADMIN_EDIT"' in seed
    assert "ensure_groups_mapper" in seed and "sync_user_chain" in seed
    assert "CHAIN_GROUPS_MAPPER" in cowork


def test_human_clients_drop_legacy_agentos_web() -> None:
    """spec prod-readiness R-10: agentos-web is not managed; a prod realm has none, so the
    groups-mapper owners must not require it (provision-kb-groups fails on a missing one)."""
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        "_chain_groups", ROOT / "infra" / "keycloak" / "_chain_groups.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert "agentos-web" not in mod.HUMAN_CLIENTS
    assert set(mod.HUMAN_CLIENTS) == {"agentos-bff", "rai-cowork"}
