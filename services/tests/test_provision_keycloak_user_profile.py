"""PROD Keycloak provisioner must set the user-profile unmanaged-attribute policy (TD-0425).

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
    assert state["unmanagedAttributePolicy"] == "ENABLED"
    assert state["attributes"] == _DEFAULT_PROFILE["attributes"]
    assert state["groups"] == _DEFAULT_PROFILE["groups"]


def test_already_enabled_is_a_no_op(tmp_path: Path) -> None:
    profile = {**_DEFAULT_PROFILE, "unmanagedAttributePolicy": "ENABLED"}
    result, _, puts = _run(tmp_path, profile, "ensure_user_profile_policy")
    assert result.returncode == 0, result.stderr
    assert puts == 0


def test_a_put_that_does_not_stick_fails_closed(tmp_path: Path) -> None:
    result, _, _ = _run(tmp_path, _DEFAULT_PROFILE, "ensure_user_profile_policy", sticky=False)
    assert result.returncode != 0
    assert "unmanagedAttributePolicy is '<absent>' after PUT" in result.stderr


@pytest.mark.parametrize("policy", [None, "ADMIN_VIEW"])
def test_verify_rejects_a_wrong_effective_policy(tmp_path: Path, policy: str | None) -> None:
    profile = dict(_DEFAULT_PROFILE)
    if policy:
        profile["unmanagedAttributePolicy"] = policy
    result, _, _ = _run(tmp_path, profile, "verify_user_profile_policy")
    assert result.returncode != 0
    assert "verify: user-profile unmanagedAttributePolicy" in result.stderr


def test_verify_accepts_enabled(tmp_path: Path) -> None:
    profile = {**_DEFAULT_PROFILE, "unmanagedAttributePolicy": "ENABLED"}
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
