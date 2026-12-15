"""Mọi bảng của mọi pack phải khai cột đúng chuẩn ``{"name", "type"}`` (#3185).

Ngày 14/12/2026 bảng ``ams_tcqg_error_rules`` (SR-11.1 2.1.0, #3173) khai cột bằng
**tên trần** — ``["check_id", "pattern", …]`` thay vì
``[{"name": "check_id", "type": "string"}, …]``. ``assert_tables`` chặn ở cửa loader nên
**cả pack W5 bị bỏ qua khi seed**: 11 WF đứng bản cũ gần một ngày, kéo theo cả thay đổi
của người khác (SR-01.2 2.3.5 ``max_bytes``/``max_px``, #2746) không lên được CI.

Lỗi lọt vì ``scripts/pack_lint.py`` (nơi gọi ``table_problems``) **không nằm trong
pre-commit cũng không nằm trong pipeline** — mục ``[I] PACKS`` của hook chỉ kiểm version.
Test này là cổng rẻ nhất bắt đúng lớp lỗi đó, cho mọi pack chứ không riêng W5.

Offline, no DB.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from services.runtime.workforce_seed.pack_tables import table_problems

PACKS = Path(__file__).resolve().parents[1] / "runtime/workforce_seed/packs"
PACK_FILES = sorted(p for p in PACKS.rglob("*.json") if p.is_file())


def _load(path: Path) -> dict | list:
    return json.loads(path.read_text(encoding="utf-8"))


def test_there_are_packs_to_check() -> None:
    assert len(PACK_FILES) > 10, "không tìm thấy pack nào — đường dẫn sai?"


@pytest.mark.parametrize("path", PACK_FILES, ids=lambda p: p.name)
def test_every_pack_declares_its_table_columns_with_a_name_and_a_type(path: Path) -> None:
    pack = _load(path)
    if not isinstance(pack, dict):
        pytest.skip(f"{path.name} không phải object pack")
    problems = table_problems(pack)
    assert problems == [], f"{path.relative_to(PACKS)}: " + "; ".join(problems)


def test_the_w5_table_that_broke_the_seed_is_well_formed() -> None:
    """Ca cụ thể của #3185 — đỏ nếu ai đó viết lại cột bằng tên trần."""
    pack = _load(PACKS / "ams-w5-customer-vaccination-data.json")
    table = next(t for t in pack["tables"] if t["name"] == "ams_tcqg_error_rules")
    assert all(isinstance(c, dict) and c.get("name") and c.get("type") == "string"
               for c in table["columns"])
    assert [c["name"] for c in table["columns"]] == [
        "check_id", "pattern", "cause", "action", "team", "assignee", "epic", "reply"]
    assert set(table["rows"][0]) == {c["name"] for c in table["columns"]}
