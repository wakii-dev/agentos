"""D1-P2 (tk_37e0947a30) thành phần 4 — Destructive Guard 3 bước NỀN CHUNG.

Bước 1: dry-run=True luôn được phép (không track state đã dry-run — caller
tự chịu trách nhiệm chạy dry-run trước). Bước 2: snapshot/manifest tự động.
Bước 3: decided_by = id người thật — clean thật thiếu decided_by → CHẶN
(RuntimeError). Module dùng chung: tk_845d625c0e pipeline demo THAM
CHIẾU — không dựng bản 2 (ranh giới chốt Wakii msg_2dfbdc47b74a)."""
from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

MANIFEST_DIR = Path.home() / ".local" / "state" / "agentos" / "guard"


def guard_action(name: str, *, dry_run: bool, decided_by: str) -> None:
    """Chặn lệnh destructive thiếu decided_by (người thật) hoặc chưa dry-run.
    dry_run=True luôn được phép (bước 1). dry_run=False PHẢI có decided_by."""
    if dry_run:
        return
    if not decided_by or not decided_by.strip():
        raise RuntimeError(
            f"destructive action '{name}' bị CHẶN: thiếu decided_by (id người thật) — "
            "chạy dry-run trước rồi gọi lại với decided_by theo guard 3 bước D1-P2"
        )


def write_snapshot(name: str, decided_by: str, payload: dict[str, Any]) -> Path:
    """Bước 2 — snapshot/manifest tự động, audit trail đầy đủ."""
    MANIFEST_DIR.mkdir(parents=True, exist_ok=True)
    ts = int(time.time() * 1000)
    path = MANIFEST_DIR / f"{name}-{time.strftime('%Y%m%d-%H%M%S', time.gmtime(ts / 1000))}.json"
    path.write_text(json.dumps({
        "ts": ts, "action": name, "decidedBy": decided_by, "snapshot": payload,
    }, ensure_ascii=False, indent=2))
    return path
