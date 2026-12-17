"""#3311 (spec ams-inc-21-2-aegis AD-14, T-12) — mốc ngày giờ của ICT Promotion KHÔNG có offset là giờ Việt Nam.

Bằng chứng thật 16/12 (run_6a89aad785e84cfd): ``creationTime`` 11:29:05 của KM-1226-0068 khớp lúc AMS bàn giao mã (11:29 giờ VN),
``fromDate`` / ``toDate`` 00:00:00 với ``fromHour`` 00:00 / ``toHour`` 23:59 là cửa sổ cả ngày theo giờ VN. Trước đây ``s05b_dates_vn``
coi mốc không offset là UTC rồi cộng 7 giờ, và ``ct`` (giờ tạo ticket để so ``fromHour`` / ``toHour``) lấy theo UTC.

Mỗi nhóm lỗi có ca golden ĐỎ khi bản sửa bị gỡ ra (G4.3): (1) mốc không offset bị cộng 7 giờ; (2) khung giờ so với giờ UTC của ticket.
Quy ước nền tảng ``parse_iso8601_utc`` (không offset = UTC) không đổi: cờ ``aware`` ở ``s05a_dates`` chỉ tách mốc có offset.
"""
from __future__ import annotations

import copy
import re

import pytest

from services.runtime.datetime_util import ISO_OFFSET_RE
from services.tests.test_ams_3068_inc212_pack import _golden_with_cases, _pack, _run, _steps

# Biểu thức của origin/ci trước #3311 (bản bị gỡ bản sửa để chứng minh ca đỏ).
OLD_VN_A = "dt_text(dt_in_zone(col['iso'], run_zone), 'yyyy-MM-dd HH:mm:ss') if not_null(col['iso']) else ''"
OLD_CT = "dt_text(col['created'], 'HH:mm') if not_null(col['created']) else ''"

DATE_CASES = ["c07_offsetless_end_is_vn_local_so_ended", "c21_ends_on_ticket_day_midnight_local",
              "c22_starts_at_midnight_ticket_at_3am_local", "h6_promo_created_3h_before_boom_update_local",
              "h7_edge_promo_created_at_boom_update_local"]
HOUR_CASES = ["c16_edge_hour_window_end", "c18_hours_are_vn_window_in", "c20_hours_are_vn_window_in_2"]


def _derivation(pack: dict, step: str, name: str) -> dict:
    return next(d for d in _steps(pack)[step]["params"]["derivations"] if d["as"] == name)


def _run_cases(tmp_path, tag: str, ids: list[str], pack: dict) -> tuple[int, list[dict]]:
    code, scores = _run(_golden_with_cases(tmp_path, ids), tmp_path / tag, pack)
    return code, scores["cases"]


def test_offsetless_ict_dates_are_vietnam_time_and_the_cases_are_red_when_reverted(tmp_path):
    """Mốc không offset giữ nguyên giờ: CTKM kết thúc ngày D (00:00) vẫn hiệu lực lúc 15:00 ngày D, CTKM bắt đầu 00:00 ngày D
    hiệu lực lúc 03:00 ngày D, cơ cấu tạo trước lần cập nhật boom 3 giờ (giờ VN) KHÔNG là ``boom_data_stale``."""
    code, cases = _run_cases(tmp_path, "shipped", DATE_CASES, _pack())
    assert code == 0 and all(c["strict"] for c in cases), cases
    pack = copy.deepcopy(_pack())
    _derivation(pack, "s05b_dates_vn", "vn_a")["expr"] = OLD_VN_A
    code, cases = _run_cases(tmp_path, "reverted", DATE_CASES, pack)
    assert code == 1 and all(not c["strict"] for c in cases), [(c["id"], c["strict"]) for c in cases]


def test_the_hour_window_is_compared_with_the_ticket_time_in_vietnam_and_is_red_when_reverted(tmp_path):
    """``fromHour`` / ``toHour`` là giờ VN nên so với giờ VN tạo ticket (10:00), không phải giờ UTC (03:00); giờ khung in ra như đã ghi."""
    code, cases = _run_cases(tmp_path, "shipped", HOUR_CASES, _pack())
    assert code == 0 and all(c["strict"] for c in cases), cases
    pack = copy.deepcopy(_pack())
    _derivation(pack, "s05a_dates", "ct")["expr"] = OLD_CT
    code, cases = _run_cases(tmp_path, "reverted", HOUR_CASES, pack)
    assert code == 1 and all(not c["strict"] for c in cases), [(c["id"], c["strict"]) for c in cases]


def test_no_step_reads_the_old_utc_offset_any_more():
    """``vn_off`` (UTC → VN, cộng 7 giờ cho khung giờ) không còn: không biểu thức, đầu vào, cột mang nào nhắc tới."""
    text = repr(_steps(_pack()))
    assert "vn_off" not in text


AWARE_SAMPLES = ["2026-12-06T13:05:00Z", "2026-12-07T10:00:00+07:00", "2026-12-07T10:00:00+0700", "2026-12-07T10:00:00+07",
                 "2026-12-07T10:00:00-05:30", "2026-12-07 10:00:00 +07:00", "2026-12-07T10:00:00.123456Z", "2026-12-07T10:00:00z",
                 "2026-12-07T10:00:00", "2026-12-07T10:00", "2026-12-07T00:00:00.000", "2026-12-07", "đầu tháng 12", "0001-01-01T00:00:00"]


@pytest.mark.parametrize("text", AWARE_SAMPLES)
def test_the_aware_flag_pattern_is_the_platform_offset_pattern(text):
    """Cờ ``aware`` ở ``s05a_dates`` dùng đúng mẫu ``datetime_util.ISO_OFFSET_RE`` (một mẫu, không mẫu thứ hai): ``Z`` hoặc
    ``±hh[:mm]`` sau phần giờ; ngày trần và ngày giờ không offset không bị nhận nhầm là có offset."""
    expr = _derivation(_pack(), "s05a_dates", "date_rows")["expr"]
    found = re.search(r"'aware': 1 if regex_match\(t, '(.+?)'\) else 0", expr)
    assert found, expr
    assert bool(re.search(found.group(1), text)) == bool(ISO_OFFSET_RE.search(text.strip()))
