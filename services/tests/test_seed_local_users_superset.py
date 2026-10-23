"""TD-1146: ``seed-local-users.py`` verify checks a SUPERSET of the seed.

The local kind cluster is shared: other branches and the v2→v3 ETL add their own users
to realm ``agentos``. An exact user count made ``install-all.sh`` stop at the seed step
(17 users vs 10). The verify must pass when every seed user is correct and extra
accounts exist, and must still fail when a seed user is wrong.
"""
from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


def _seed_module(monkeypatch):
    # The script imports its sibling `_chain_groups` the way it runs: from infra/keycloak.
    monkeypatch.syspath_prepend(str(ROOT / "infra" / "keycloak"))
    spec = importlib.util.spec_from_file_location(
        "seed_local_users", ROOT / "infra" / "keycloak" / "seed-local-users.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


SPEC = {
    "username": "finance.lead",
    "realmRoles": ["finance.operator"],
    "groups": ["finance.operator"],
    "attributes": {"chain": ["fptshop"]},
}


class _FakeKC:
    """Realm with the seed user (correct) plus ``extra`` unrelated accounts."""

    def __init__(self, extra: int, roles=("finance.operator",)):
        self.extra, self.roles = extra, list(roles)

    def get(self, path: str):
        if "users?username=" in path:
            return [{"id": "U1", "username": "finance.lead", "enabled": True,
                     "firstName": "F", "lastName": "L",
                     "attributes": {"chain": ["fptshop"]}}]
        if path.endswith("/role-mappings/realm"):
            return [{"name": r} for r in self.roles]
        if path.endswith("/groups"):
            return [{"name": "finance.operator", "path": "/finance.operator"},
                    {"name": "fptshop", "path": "/chains/fptshop"}]
        if "users?max=" in path:
            return [{"id": "U1"}] + [{"id": "X%d" % i} for i in range(self.extra)]
        raise AssertionError("unexpected path " + path)


def test_extra_accounts_in_a_shared_realm_do_not_fail_the_seed_verify(capsys, monkeypatch):
    # RED when the exact-count check comes back: 1 seed user + 7 other accounts.
    mod = _seed_module(monkeypatch)
    mod.verify(_FakeKC(extra=7), "agentos", [SPEC])
    assert "7 other account(s)" in capsys.readouterr().out


def test_a_wrong_seed_user_still_fails_the_verify(monkeypatch):
    mod = _seed_module(monkeypatch)
    with pytest.raises(SystemExit):
        mod.verify(_FakeKC(extra=7, roles=()), "agentos", [SPEC])
