"""tk_9b24ee448f/V4 — chat_workers presence: live/stall/ended + lọc org repos.
Fake team-chat.db (tmp sqlite) qua monkeypatch _team_chat_db — không đụng db thật."""

from __future__ import annotations

import sqlite3
import time

import pytest
from fastapi.testclient import TestClient

from services.api import chat_workers


def make_tc_db(tmp_path, repos=("agentos",)):
    db = tmp_path / "team-chat.db"
    con = sqlite3.connect(db)
    con.execute(
        "CREATE TABLE rooms (id TEXT PRIMARY KEY, status TEXT, worktree TEXT, "
        "feature TEXT, repo TEXT, meta TEXT DEFAULT '{}', created_at INTEGER, "
        "captain_session_id TEXT)")
    con.execute(
        "CREATE TABLE messages (id INTEGER PRIMARY KEY AUTOINCREMENT, room TEXT, "
        "sender TEXT, role TEXT, kind TEXT, payload TEXT, ts INTEGER)")
    con.execute(
        "CREATE TABLE workers (pane TEXT PRIMARY KEY, name TEXT, room TEXT, "
        "provider TEXT, agent TEXT, worktree TEXT, task TEXT, run TEXT, "  # naming-ignore: cột `agent` là schema thật bảng workers của kit
        "dispatch TEXT, hired_at INTEGER, ended_at INTEGER, meta TEXT)")
    now = int(time.time() * 1000)
    fresh = now - 60_000  # 1ph trước — live
    stale = now - 20 * 60_000  # 20ph trước — quá ngưỡng stall 15ph
    con.execute("INSERT INTO rooms VALUES ('epic-a','open','/wt/a','Feature A','agentos','{}',1,NULL)")
    con.execute("INSERT INTO rooms VALUES ('epic-stale','open','/wt/s','Feature Stale','agentos','{}',1,NULL)")
    if "wakii" in repos:
        con.execute("INSERT INTO rooms VALUES ('epic-b','open','/wt/b','Feature B','wakii','{}',1,NULL)")
    con.execute("INSERT INTO messages (room,sender,role,kind,payload,ts) VALUES ('epic-a','w1','worker','text','{}',?)", (stale,))
    con.execute("INSERT INTO messages (room,sender,role,kind,payload,ts) VALUES ('epic-a','w2','worker','text','{}',?)", (fresh,))
    con.execute("INSERT INTO workers VALUES ('term_live','w-live','epic-a','claude',NULL,'/wt/a','task',NULL,NULL,?,NULL,'{}')", (fresh,))
    con.execute("INSERT INTO workers VALUES ('term_stall','w-stall','epic-stale','claude',NULL,'/wt/s','task',NULL,NULL,?,NULL,'{}')", (stale,))
    con.execute("INSERT INTO messages (room,sender,role,kind,payload,ts) VALUES ('epic-stale','w-s','worker','text','{}',?)", (stale,))
    con.execute("INSERT INTO workers VALUES ('term_gone','w-gone','epic-a','claude',NULL,'/wt/a','task',NULL,NULL,?,?,'{}')", (stale, stale))
    if "wakii" in repos:
        con.execute("INSERT INTO workers VALUES ('term_other','w-other','epic-b','claude',NULL,'/wt/b','t',NULL,NULL,?,NULL,'{}')", (fresh,))
    con.commit()
    con.close()
    return db


@pytest.fixture()
def client(monkeypatch: pytest.MonkeyPatch, tmp_path) -> TestClient:
    from services.api import app as app_mod, auth_routes
    from services.api.auth_local import hash_password  # noqa: PLC0415 — fixture-scoped

    db = make_tc_db(tmp_path)
    monkeypatch.setattr(chat_workers, "_team_chat_db", lambda: db)
    auth_routes._login_attempts.clear()
    fetched = {"email": "a@x.local", "password_hash": hash_password("pw"),
               "display_name": "a", "role": "admin"}
    monkeypatch.setattr(auth_routes, "_fetch_user",
                        lambda email: fetched if email == "a@x.local" else None)
    c = TestClient(app_mod.app)
    r = c.post("/auth/login", json={"email": "a@x.local", "password": "pw"})
    assert r.status_code == 200, r.text
    return c


ORG = "org_test"


def _org(client: TestClient, repos) -> None:
    from services.api import orgs
    orgs._exec("INSERT INTO organizations (id, name, run_id) VALUES (%s,%s,'run_t') ON CONFLICT (id) DO NOTHING", (ORG, ORG))
    orgs._exec("INSERT INTO org_members (org_id, email, org_role) VALUES (%s,'owner@x.local','owner') ON CONFLICT (org_id, email) DO NOTHING", (ORG,))
    for r in repos:
        orgs._exec("INSERT INTO repos (id, name) VALUES (%s,%s) ON CONFLICT (id) DO NOTHING", (f"r_{r}", r))
        orgs._exec("INSERT INTO org_repos (org_id, repo_id) VALUES (%s,%s) ON CONFLICT (org_id, repo_id) DO NOTHING", (ORG, f"r_{r}"))


def test_seats_live_stall_ended(client: TestClient) -> None:
    _org(client, ["agentos"])
    r = client.get(f"/orgs/{ORG}/chat/workers")
    assert r.status_code == 200, r.text
    seats = {s["pane"]: s for s in r.json()["seats"]}
    assert seats["term_live"]["status"] == "live"      # room có activity 1ph trước
    assert seats["term_stall"]["status"] == "stall"    # activity cũ nhất 20ph > ngưỡng 15ph
    assert seats["term_gone"]["status"] == "ended"
    assert seats["term_live"]["lastActivityAt"]


def test_seat_ngoai_org_repos_bị_lọc(client: TestClient, monkeypatch: pytest.MonkeyPatch, tmp_path) -> None:
    _org(client, ["agentos"])  # org chỉ có repo agentos — room wakii bị lọc
    r = client.get(f"/orgs/{ORG}/chat/workers")
    seats = {s["pane"] for s in r.json()["seats"]}
    assert "term_other" not in seats


def test_db_thiếu_trả_rỗng_không_văng(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    _org(client, ["agentos"])
    monkeypatch.setattr(chat_workers, "_team_chat_db", lambda: None)
    r = client.get(f"/orgs/{ORG}/chat/workers")
    assert r.status_code == 200
    assert r.json()["seats"] == []
