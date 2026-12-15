"""#3211 (spec ams-sr-16-1, B 2026-12-15) - SR-16.1 bắt biến thể gõ sai / viết tắt của «update account tiêm chủng quốc gia».

VADS-35701 «Updatea account tiêm chủng quốc gia» hoà 1-1 với SR-01.1 vì cụm trọng số 3 cần «update» + khoảng trắng.
Sửa ở tầng chung (một mẫu của SR-16.1, không `if` theo ticket): cụm nhận «updatea / updt / up date», «cập nhật (lại)»,
«cap nhat», «acc / acct / account», «tcqg» hoặc «tiêm chủng quốc gia» (có hoặc không dấu). Không đổi dòng nào của UC khác:
điểm của mọi UC khác SR-16.1 trên bộ ticket mẫu SR-18.1 / lân cận phải y hệt trước khi sửa.

Red when reverted: trả mẫu cũ ⇒ các ca gõ sai hoà điểm hoặc mất điểm. SYNTHETIC codes only.
"""
from __future__ import annotations

import json

import pytest

from services.tests.test_ams_2652_sr181_w1 import SAMPLES, _route, _rows

UC = "SR-16.1"
OLD = "(?i)(?:update|cập\\s+nhật)\\s+account\\s+tiêm\\s+chủng\\s+quốc\\s+gia"
TYPOS = [
    "Updatea account tiêm chủng quốc gia",
    "Update account tiêm chủng quốc gia cho shop 58911",
    "Up date account tiêm chủng quốc gia",
    "Updt acc tiêm chủng quốc gia shop 58911",
    "update acc TCQG shop 58911",
    "Cập nhật lại account TCQG của shop",
    "cap nhat account tiem chung quoc gia",
]
#: phrasing that must NOT be taken by SR-16.1 (no account word / no TCQG phrase) - SR-18.1 and neighbours
NEGATIVE = [
    "Gỡ mã TCQG khỏi profile KH",
    "Gỡ mã 123456789012345 trên profile",
    "Cập nhật thông tin khách tiêm sang mã LP123",
    "Cập nhật profile khách, mã TCQG sai",
    "updated profile KH",
]
MOBILE = "Update account tiêm chủng quốc gia cho shop lưu động 58911, đẩy lên cổng TCQG"
#: scores of every use case other than SR-16.1 measured on the unchanged table (ci 1.48.0) - must stay identical
UNCHANGED_OTHER = {
    "Gỡ mã TCQG khỏi profile KH": {"SR-01.1": 2.0, "SR-18.1": 3.0},
    "Gỡ mã 123456789012345 trên profile": {"SR-01.1": 1.5, "SR-18.1": 3.0},
    "Cập nhật thông tin khách tiêm sang mã LP123": {"SR-18.1": 3.0},
}


def _others(scores):
    return {k: v for k, v in scores.items() if k != UC}


def _old_rows():
    return [dict(r, all_of=[OLD]) if r["use_case"] == UC and r["weight"] == 3 else r for r in _rows("ams_use_case_keywords")]


@pytest.mark.parametrize("text", TYPOS)
def test_typo_and_abbreviation_variants_route_to_sr161_with_margin(text):
    use_case, scores = _route(text)
    assert use_case == UC, scores
    assert scores[UC] - max(_others(scores).values(), default=0) >= 2, scores


def test_red_with_the_old_pattern_the_updatea_ticket_ties_with_sr011():
    use_case, scores = _route(TYPOS[0], _old_rows())
    assert use_case != UC and scores.get(UC) == scores.get("SR-01.1"), scores


@pytest.mark.parametrize("text", NEGATIVE)
def test_the_wider_pattern_adds_nothing_to_sr161_for_other_use_case_tickets(text):
    _, scores = _route(text)
    assert scores.get(UC, 0) <= 0.25, scores


@pytest.mark.parametrize("text,expected", list(UNCHANGED_OTHER.items()))
def test_other_use_case_scores_equal_the_baseline(text, expected):
    assert _others(_route(text)[1]) == expected


@pytest.mark.parametrize("key", sorted(SAMPLES))
def test_sr181_sample_tickets_route_and_score_the_same_as_with_the_old_pattern(key):
    summary, desc = SAMPLES[key]
    text = summary + "\n" + desc
    assert _route(text) == _route(text, _old_rows())


def test_a_mobile_vaccination_ticket_is_still_not_routed_to_sr161():
    use_case, scores = _route(MOBILE)
    assert use_case != UC and UC not in scores, scores


def test_only_the_weight_3_row_of_sr161_changed_and_no_other_row_differs_from_the_old_table():
    new, old = _rows("ams_use_case_keywords"), _old_rows()
    assert [r for r in new if r not in old] == [r for r in new if r["use_case"] == UC and r["weight"] == 3]
    assert len(new) == len(old) and json.dumps(sorted(r["use_case"] for r in new)) == json.dumps(sorted(r["use_case"] for r in old))
