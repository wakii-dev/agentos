"""digital-worker-factory S1e — TD-1975: ``rule_table_decision@1.1.0`` takes ``conditions[]``
only (detect ``check_form``), W3 moves to it through the generator, and the superseded
1.0.0 (+ ``rule_check_summary@1.0.0``) is deprecated PER VERSION through
``skills.lifecycle.deprecate_version`` — only once no published workflow pins it.
"""
from __future__ import annotations

import copy
import glob
import json
from pathlib import Path

import pytest

from services.runtime.skills import SkillConflict
from services.runtime.skills.contract_trial_cases import case_for, case_trial
from services.runtime.workforce_seed import PackValidationError, load_pack, seed_worker_pack
from services.runtime.workforce_seed.skill_library import library_row_id
from services.tests._dwf_wire_support import store  # noqa: F401 - PG fixture

ROOT = Path(__file__).resolve().parents[2]
PACKS = ROOT / "services/runtime/workforce_seed/packs"
MAINTAINER, OWNER, TENANT = "lib.maintainer", "finance.lead", "long_chau"
SUPERSEDED = (("rule_table_decision", "1.0.0"), ("rule_check_summary", "1.0.0"))


def _entry(skill_id: str, version: str) -> dict:
    return next(e for e in load_pack("library-rules")["skills"]
                if (e["skill_id"], e["version"]) == (skill_id, version))


def _pins(paths) -> set[tuple[str, str]]:
    out = set()
    for path in paths:
        for wf in json.loads(Path(path).read_text(encoding="utf-8")).get("workflows") or []:
            for step in (wf.get("definition") or {}).get("steps") or []:
                ref = step.get("skill_ref") or {}
                out.add((ref.get("skill_id"), ref.get("version")))
    return out


def test_the_new_version_judges_by_conditions_and_refuses_a_predicate():
    entry = _entry("rule_table_decision", "1.1.0")
    assert entry["spec"]["operations"][0]["params"]["check_form"] == "conditions"
    assert case_trial(entry, case_for(entry))  # incl. the refuse cases (predicate → bind error)
    broken = copy.deepcopy(entry)
    broken["spec"]["operations"][0]["params"].pop("check_form")
    with pytest.raises(Exception, match="refuse|accepted|must"):
        case_trial(broken, case_for(entry))


def test_w3_pins_the_new_version_and_no_shipped_pack_pins_a_superseded_one():
    w3 = _pins([PACKS / "ams-w3-finance-reconciliation.json"])
    assert ("rule_table_decision", "1.1.0") in w3
    finished = sorted(glob.glob(str(PACKS / "ams-*.json"))) + [str(PACKS / "hr-leave-request.json")]
    drafts = sorted(glob.glob(str(PACKS / "drafts" / "*.json")))
    assert not set(SUPERSEDED) & _pins(finished + drafts)


# ── real PostgreSQL: per-version deprecation ──────────────────────────────────


@pytest.fixture
def db(store, monkeypatch):  # noqa: F811
    from services.api import config
    from services.runtime import store as store_mod

    monkeypatch.setattr(config, "get_db_url", lambda: "postgresql://test/agentos")
    monkeypatch.setattr(store_mod, "Store", lambda: store)
    from services.runtime.skills.maintainer_cli import main as maintainer_cli

    seed_worker_pack(store, "library-rules", owner_sub=MAINTAINER, tenant_id=TENANT)
    assert maintainer_cli(["trial", "--pack", "library-rules", "--maintainer-sub",
                           MAINTAINER, "--tenant", TENANT]) == 0
    seed_worker_pack(store, "library-rules", maintainer_sub=MAINTAINER, tenant_id=TENANT)
    return store


def _worker(version: str, wf_id: str = "wf_s1e_rules", pack_version: str = "1.0.0") -> dict:
    """A one-workflow worker pack (shape of the W3 pack) whose only step pins ``version``."""
    w3 = load_pack("ams-w3-finance-reconciliation")
    step = {"id": "s01_decide", "depends_on": [], "type": "ai_generated",
            "title": "Kết luận theo bảng luật",
            "skill_ref": {"skill_id": "rule_table_decision", "version": version},
            "inputs": {"facts": "${facts}"},
            "params": {"rules": [{"id": "differs", "severity": "info",
                                  "conditions": [{"column": "_match", "op": "!=",
                                                  "value": "match"}]}]}}
    wf = {k: v for k, v in w3["workflows"][1].items() if k not in ("golden", "source_ref")}
    wf.update(id=wf_id, version=pack_version, triggers=[{"kind": "chat"}], definition={
        "workflow_id": wf_id, "name": "S1e rule table", "domain": "ams", "steps": [step],
        "inputs": [{"name": "facts", "type": "table", "label": "Dữ kiện", "required": True}]})
    return {"pack_id": "ams-w9-s1e", "pack_version": pack_version, "schema": 2,
            "deployment": {"kind": "ho_shared", "tenants": [TENANT]},
            "worker": {**w3["worker"], "worker_id": "wk_s1e"},
            "intent_labels": [f"workflow:{wf_id}"], "workflows": [wf]}


def _publish(db, wf_id: str) -> None:
    from services.runtime.workflow_versions import set_published

    with db._conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT current_version_id FROM workflows WHERE id = %s", (wf_id,))
            version_id = dict(cur.fetchone())["current_version_id"]
            set_published(cur, wf_id, tenant_id=TENANT, version_id=version_id, actor=OWNER,
                          source="test")
        conn.commit()


def _deprecate(db, skill_id: str, version: str):
    from services.runtime.skills.lifecycle import deprecate_version

    return deprecate_version(db, TENANT, library_row_id(skill_id, TENANT), version=version,
                             reason="superseded by the conditions-only version",
                             actor_sub=MAINTAINER)


def test_a_pinned_version_is_not_deprecated_until_its_workflows_move(db):
    seed_worker_pack(db, _worker("1.0.0"), owner_sub=OWNER)
    _publish(db, f"wf_s1e_rules.{TENANT}")
    with pytest.raises(SkillConflict, match="still pinned"):
        _deprecate(db, "rule_table_decision", "1.0.0")
    with pytest.raises(SkillConflict, match="current version"):
        _deprecate(db, "rule_table_decision", "1.1.0")
    # the owner moves the workflow (a new version pinning 1.1.0), then the pin is gone
    seed_worker_pack(db, _worker("1.1.0", pack_version="1.1.0"), owner_sub=OWNER)
    _publish(db, f"wf_s1e_rules.{TENANT}")
    out = _deprecate(db, "rule_table_decision", "1.0.0")
    assert (out["status"], out["replaced_by_version"], out["already"]) == \
        ("deprecated", "1.1.0", False)
    assert _deprecate(db, "rule_table_decision", "1.0.0")["already"] is True


def test_a_deprecated_version_refuses_new_use_and_the_current_one_still_installs(db):
    for skill_id, version in SUPERSEDED:  # no pin anywhere ⇒ both deprecate
        assert _deprecate(db, skill_id, version)["status"] == "deprecated"
    with pytest.raises(PackValidationError, match="deprecated definition"):
        seed_worker_pack(db, _worker("1.0.0", "wf_s1e_new"), owner_sub=OWNER)
    seed_worker_pack(db, _worker("1.1.0", "wf_s1e_new"), owner_sub=OWNER)


def test_the_maintainer_cli_deprecates_a_version(db, capsys):
    from services.runtime.skills.maintainer_cli import main as maintainer_cli

    args = ["deprecate-version", "--pack", "library-rules", "--skill", "rule_check_summary",
            "--version", "1.0.0", "--reason", "superseded", "--maintainer-sub", MAINTAINER,
            "--tenant", TENANT]
    assert maintainer_cli(args) == 0 and '"deprecated"' in capsys.readouterr().out
    assert maintainer_cli([*args[:6], "1.1.0", *args[7:]]) == 1  # the current version
