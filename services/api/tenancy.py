"""D1-P2 (tk_37e0947a30) thành phần 2 — Dynamic SQLite Connection Router theo
client_id (agentos side): team-chat-<client_id>.db per client trong canonical
dir (P0 pin canonical paths — không orca/orca-dev). Kit-side router là ticket
wakii riêng; seams agentos đọc qua env override đã có."""
from __future__ import annotations

import re
from pathlib import Path

from services.api.harness_watch import _rows


def canonical_dir() -> Path:
    """Dir team-chat canonical (Application Support/wakii/team-chat)."""
    from services.api.chat_workers import _team_chat_db

    db = _team_chat_db()
    return db.parent if db else Path.home() / "Library/Application Support/wakii/team-chat"


def route_client_db(client_id: str) -> Path:
    """team-chat-<client_id>.db cạnh db mặc định. client_id chỉ
    [A-Za-z0-9._-] — chặn path traversal. Client rỗng/'default' → db mặc định."""
    if not client_id or client_id == "default":
        return canonical_dir() / "team-chat.db"
    if not re.fullmatch(r"[A-Za-z0-9._-]+", client_id):
        raise ValueError(f"client_id sai định dạng: '{client_id}'")
    return canonical_dir() / f"team-chat-{client_id}.db"



def client_db_exists(client_id: str) -> bool:
    return route_client_db(client_id).exists()


def onboarded_clients() -> list[str]:
    """Client ids đã onboard — nguồn org_settings (nguồn sự thật duy nhất)."""
    return [r["org_id"] for r in _rows("SELECT org_id FROM org_settings")]
