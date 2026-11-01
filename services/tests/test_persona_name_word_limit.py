"""GitLab #1710: the persona rule allows ``"An "`` + up to ``MAX_WORDS`` (6) words.

A Vietnamese word is one syllable, so the old limit of 3 made the pack generator glue the
rest of a role into CamelCase ("An Phân Tích NhânSựHRBP"). Offline (no DB). Red when the
limit goes back to 3: the 4..6-word names below are refused and the seed packs fail.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from services.runtime.workers.persona_name import (
    MAX_WORDS,
    is_valid_persona_name,
    normalise_persona_name,
)

PACKS = Path(__file__).resolve().parents[2] / "services" / "runtime" / "workforce_seed" / "packs"


def _glued(word: str) -> bool:
    """A lower-case letter directly followed by an upper-case one = two words glued.
    (str methods, not a regex range: Vietnamese precomposed letters interleave cases.)"""
    return any(a.islower() and b.isupper() for a, b in zip(word, word[1:]))


def test_the_limit_is_six_words():
    assert MAX_WORDS == 6


@pytest.mark.parametrize("name", [
    "An Phân Tích Nhân Sự HRBP",
    "An Điều Tra Đơn Hàng Thanh Toán",
    "An Quản Trị Truy Cập Cấu Hình",
])
def test_names_up_to_six_words_are_valid_and_kept_as_written(name):
    assert is_valid_persona_name(name)
    assert normalise_persona_name(name) == name


def test_a_seventh_word_is_refused_and_the_normaliser_glues_only_the_overflow():
    seven = "An Hỗ Trợ Dữ Liệu Khách Hàng Tiêm"
    assert not is_valid_persona_name(seven)
    assert normalise_persona_name(seven) == "An Hỗ Trợ Dữ Liệu Khách HàngTiêm"


def test_the_normaliser_no_longer_glues_a_short_role():
    assert normalise_persona_name("Phân tích nhân sự HRBP") == "An Phân Tích Nhân Sự HRBP"


def _pack_workers():
    for path in sorted(PACKS.rglob("*.json")):
        worker = json.loads(path.read_text(encoding="utf-8")).get("worker") or {}
        if worker.get("display_name"):
            yield str(path.relative_to(PACKS)), worker["display_name"]


def test_every_seed_worker_name_is_valid_and_spelled_with_spaces():
    names = list(_pack_workers())
    assert names
    bad = [(f, n) for f, n in names
           if not is_valid_persona_name(n) or any(_glued(w) for w in n.split())]
    assert bad == []
