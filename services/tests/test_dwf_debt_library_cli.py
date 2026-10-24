"""TD-1956 / TD-1957 — the maintainer flow of a library pack, from the command line.

PG-only; the CLIs open the test store (their ``Store`` / DB-URL seams are pointed at
it). Flow: seed CLI ``--owner-sub`` installs draft rows → maintainer CLI ``trial`` runs
the contract trial on the MCP mock and records ``mark_tested`` → seed CLI
``--maintainer-sub`` publishes them through the maintainer review.
"""
from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

from services.runtime.workforce_seed.skill_library import library_row_id

ROOT = Path(__file__).resolve().parents[2]
PACK = "library-ssc"  # two definitions (one failing after a passing one is testable)
MAINTAINER = "maint.sub-cli"
TENANTS = ("fptshop", "long_chau")


@pytest.fixture
def seed_cli():
    spec = importlib.util.spec_from_file_location("seed_worker_pack_cli",
                                                  ROOT / "scripts" / "seed_worker_pack.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.main


@pytest.fixture
def db(pg_store, monkeypatch):
    from services.api import config
    from services.runtime import store as store_mod

    monkeypatch.setattr(config, "get_db_url", lambda: "postgresql://test/agentos")
    monkeypatch.setattr(store_mod, "Store", lambda: pg_store)
    return pg_store


def _trial(*args: str) -> int:
    from services.runtime.skills.maintainer_cli import main

    return main(["trial", "--pack", PACK, *args])


def _rows(store) -> list[dict]:
    from services.runtime.workforce_seed import load_pack

    ids = [library_row_id(e["skill_id"], t) for e in load_pack(PACK)["skills"]
           for t in TENANTS]
    with store._conn() as conn:
        return [dict(r) for r in store._fetchall(
            conn, "SELECT id, status, owner_sub FROM skills WHERE id = ANY(%s) ORDER BY id",
            (ids,))]


def test_seed_cli_installs_a_library_pack_as_the_given_owner(db, seed_cli, capsys):
    assert seed_cli(["--pack", PACK, "--owner-sub", MAINTAINER]) == 0
    rows = _rows(db)
    assert rows and {(r["status"], r["owner_sub"]) for r in rows} == {("draft", MAINTAINER)}
    assert len(rows) == 2 * len({r["id"].rsplit(".", 1)[0] for r in rows})  # both tenants
    # an untested definition is never published by the review
    assert seed_cli(["--pack", PACK, "--maintainer-sub", MAINTAINER]) == 0
    assert {r["status"] for r in _rows(db)} == {"draft"}


def test_seed_cli_refuses_a_library_pack_without_a_subject(db, seed_cli, capsys):
    assert seed_cli(["--pack", PACK]) == 2
    assert "carries no owner" in capsys.readouterr().err
    assert _rows(db) == []


def test_seed_cli_refuses_a_subject_on_a_worker_pack(db, seed_cli, capsys):
    assert seed_cli(["--pack", "hr-leave-request", "--owner-sub", MAINTAINER,
                     "--dry-run"]) == 2
    assert "library pack only" in capsys.readouterr().err


def test_trial_then_review_publishes_the_pack(db, seed_cli, capsys):
    assert seed_cli(["--pack", PACK, "--owner-sub", MAINTAINER]) == 0
    assert _trial("--maintainer-sub", MAINTAINER) == 0
    assert {r["status"] for r in _rows(db)} == {"tested"}
    assert seed_cli(["--pack", PACK, "--maintainer-sub", MAINTAINER]) == 0
    assert {r["status"] for r in _rows(db)} == {"published"}


def test_trial_dry_run_records_nothing_and_needs_no_db(pg_store, monkeypatch, capsys):
    from services.runtime import store as store_mod

    def no_store():
        raise AssertionError("a dry-run must not open the store")

    monkeypatch.setattr(store_mod, "Store", no_store)
    assert _trial("--maintainer-sub", MAINTAINER, "--dry-run") == 0
    assert "dry-run: nothing recorded" in capsys.readouterr().out


def test_only_the_row_owner_may_record_the_trial(db, seed_cli, capsys):
    assert seed_cli(["--pack", PACK, "--owner-sub", MAINTAINER]) == 0
    assert _trial("--maintainer-sub", "someone.else") == 1
    assert "REFUSED" in capsys.readouterr().err
    assert {r["status"] for r in _rows(db)} == {"draft"}


def test_a_failing_definition_records_nothing_for_the_pack(db, seed_cli, monkeypatch,
                                                           capsys):
    from services.runtime.skills import contract_trial

    assert seed_cli(["--pack", PACK, "--owner-sub", MAINTAINER]) == 0
    real, seen = contract_trial.trial, []

    def second_fails(mock, entry):
        seen.append(entry["skill_id"])
        if len(seen) == 2:
            raise contract_trial.ContractTrialError(f"{entry['skill_id']}: drifted")
        return real(mock, entry)

    monkeypatch.setattr(contract_trial, "trial", second_fails)
    assert _trial("--maintainer-sub", MAINTAINER) == 2
    assert "TRIAL FAILED" in capsys.readouterr().err
    assert {r["status"] for r in _rows(db)} == {"draft"}
