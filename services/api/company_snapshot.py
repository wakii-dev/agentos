"""GET /company/snapshot — dữ liệu bản đồ công ty (bắt đầu đọc THẬT).

Nguồn: bảng `teams` (DB-first, Phase 3) + bot placeholder theo team (Lô 2 sẽ
thay bằng binding bot_repo thật từ orca RPC). DB trống → fallback dữ liệu mô
phỏng (`source: "mock"`) để bản đồ không trắng khi mới cài.
Metrics: agentos_company_teams/bots gauge + snapshot fetch counter.
"""
from __future__ import annotations

import json
import time

import psycopg
from fastapi import APIRouter, Request
from fastapi.concurrency import run_in_threadpool
from prometheus_client import Counter, Gauge

from services.api.config import get_db_url

router = APIRouter(prefix="/company", tags=["company"])

SNAPSHOT_FETCHES = Counter("agentos_company_snapshot_fetches_total", "Snapshot fetches")
SNAPSHOT_TEAMS = Gauge("agentos_company_teams", "Teams trong DB")
SNAPSHOT_BOTS = Gauge("agentos_company_bots", "Bot đang hiển thị trên map")


def _load_teams() -> list[dict]:
    with psycopg.connect(get_db_url()) as conn, conn.cursor() as cur:
        cur.execute("SELECT id, name, project FROM teams ORDER BY created_at")
        return [{"id": r[0], "name": r[1], "project": r[2]} for r in cur.fetchall()]


def _snapshot_from_db(teams: list[dict]) -> dict:
    """Snapshot thật: mỗi project 1 nhóm, mỗi team 1 captain placeholder.

    Captain placeholder = công bằng với trạng thái binding hiện tại (Lô 2 chưa
    làm): team có tồn tại thật, bot thật sẽ vào map khi gắn bot_repo.
    """
    projects = sorted({tm["project"] for tm in teams if tm["project"]})
    bots = []
    for tm in teams:
        bot_id = f"{tm['id']}.captain"
        bots.append({
            "id": bot_id, "name": "Captain", "role": "captain",
            "status": "working", "projectId": tm["project"], "teamId": tm["id"],
            "since": int(time.time() * 1000) - 3_600_000,
        })
    return {
        "ts": int(time.time() * 1000),
        "source": "db",
        "projects": [{"id": p, "name": p} for p in projects],
        "teams": [{"id": tm["id"], "name": tm["name"], "projectId": tm["project"]} for tm in teams],
        "bots": bots,
        "flows": [],
        "gates": [],
    }


MOCK = {
    "projects": [
        {"id": "wakii", "name": "Wakii"},
        {"id": "agentos", "name": "AgentOS"},
        {"id": "vinext", "name": "ViNext"},
    ],
    "teams": [
        {"id": "wakii.alpha", "name": "Alpha", "projectId": "wakii"},
        {"id": "wakii.beta", "name": "Beta", "projectId": "wakii"},
        {"id": "agentos.core", "name": "Core", "projectId": "agentos"},
        {"id": "vinext.main", "name": "Main", "projectId": "vinext"},
    ],
    "bots": [
        {"id": "wakii.alpha.captain", "name": "Captain", "role": "captain", "projectId": "wakii", "teamId": "wakii.alpha", "status": "working", "since": 0, "currentTicket": {"id": "440", "title": "Sửa phiếu dời chỗ"}},
        {"id": "wakii.weaver", "name": "Weaver", "role": "worker", "projectId": "wakii", "teamId": "wakii.alpha", "status": "done", "since": 0, "currentTicket": {"id": "440", "title": "Sửa phiếu dời chỗ"}},
        {"id": "wakii.scout", "name": "Scout", "role": "worker", "projectId": "wakii", "teamId": "wakii.alpha", "status": "working", "since": 0, "currentTicket": {"id": "312", "title": "Badge nguồn dữ liệu"}},
        {"id": "wakii.mason", "name": "Mason", "role": "worker", "projectId": "wakii", "teamId": "wakii.alpha", "status": "blocked", "since": 0, "currentTicket": {"id": "77", "title": "Phân tích lưu lượng SSE"}},
        {"id": "wakii.beta.captain", "name": "Captain", "role": "captain", "projectId": "wakii", "teamId": "wakii.beta", "status": "waiting", "since": 0},
        {"id": "wakii.smith", "name": "Smith", "role": "worker", "projectId": "wakii", "teamId": "wakii.beta", "status": "working", "since": 0, "currentTicket": {"id": "41", "title": "Refactor chat"}},
        {"id": "wakii.warden", "name": "Warden", "role": "reviewer", "projectId": "wakii", "teamId": "wakii.beta", "status": "blocked", "since": 0},
        {"id": "agentos.captain", "name": "Captain", "role": "captain", "projectId": "agentos", "teamId": "agentos.core", "status": "waiting", "since": 0},
        {"id": "agentos.forge", "name": "Forge", "role": "worker", "projectId": "agentos", "teamId": "agentos.core", "status": "working", "since": 0, "currentTicket": {"id": "901", "title": "Snapshot API"}},
        {"id": "agentos.ba", "name": "BA", "role": "worker", "projectId": "agentos", "teamId": "agentos.core", "status": "waiting", "since": 0},
        {"id": "vinext.captain", "name": "Captain", "role": "captain", "projectId": "vinext", "teamId": "vinext.main", "status": "working", "since": 0},
        {"id": "vinext.dev1", "name": "Dev 1", "role": "worker", "projectId": "vinext", "teamId": "vinext.main", "status": "done", "since": 0},
    ],
    "flows": [],
    "gates": [],
}


@router.get("/snapshot")
async def snapshot(request: Request) -> dict:
    SNAPSHOT_FETCHES.inc()
    try:
        teams = await run_in_threadpool(_load_teams)
    except psycopg.OperationalError:
        teams = []
    if teams:
        snap = _snapshot_from_db(teams)
    else:
        # B 2026-12-24 — hết mock: DB teams trống → bots thật từ runtime (chat-able,
        # lọc zombie như /company/live). Runtime là nguồn sự thật, bộ MOCK hệ
        # team cũ retired không còn vẽ lên map.
        try:
            from services.api.company_live import (  # naming-ignore: tên method/key RPC của runtime
                _fetch_agents, _group_bots, _known_sessions,  # naming-ignore: tên method/key RPC của runtime
            )

            bots = _group_bots(await _fetch_agents(), _known_sessions())  # naming-ignore: tên method/key RPC của runtime
            snap = {"ts": int(time.time() * 1000), "source": "orca",
                    "projects": [], "teams": [], "bots": bots, "flows": [], "gates": []}
        except Exception:  # naming-ignore: tên method/key RPC của runtime
            snap = {"ts": int(time.time() * 1000), "source": "orca",
                    "projects": [], "teams": [], "bots": [], "flows": [], "gates": []}
    SNAPSHOT_TEAMS.set(len(snap["teams"]))
    SNAPSHOT_BOTS.set(len(snap["bots"]))
    return json.loads(json.dumps(snap))
