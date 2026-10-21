"""Tests for smart_detection.py — login boundary, OTP, date field, download detection."""
import pytest
from services.runtime.smart_detection import detect_phases, suggest_dynamic_params


def _step(action, *, sensitive=False, value=None, selectors=None, url=None):
    return {
        "seq": 0,
        "action": action,
        "selectors": selectors or [],
        "value": value,
        "sensitive": sensitive,
        "dynamic": False,
        "timeout_seconds": 30,
        "description_auto": f"{action} step",
    } | ({"url": url} if url else {})


class TestLoginBoundary:
    def test_inserts_marker_after_sensitive_input_then_navigate(self):
        steps = [
            _step("navigate", url="https://portal.example.com/login"),
            _step("input", sensitive=True, value=None, selectors=[{"strategy": "css", "value": "#password"}]),
            _step("click", selectors=[{"strategy": "text", "value": "Đăng nhập"}]),
            _step("navigate", url="https://portal.example.com/dashboard"),
        ]
        result = detect_phases(steps)
        actions = [s["action"] for s in result]
        assert "__login_phase_end" in actions
        boundary_idx = actions.index("__login_phase_end")
        # Boundary should be before the second navigate
        assert actions[boundary_idx + 1] == "navigate"
        assert result[boundary_idx + 1].get("url") == "https://portal.example.com/dashboard"

    def test_no_boundary_without_sensitive_input(self):
        steps = [
            _step("navigate", url="https://example.com"),
            _step("input", value="hello"),
            _step("navigate", url="https://example.com/page2"),
        ]
        result = detect_phases(steps)
        actions = [s["action"] for s in result]
        assert "__login_phase_end" not in actions

    def test_only_one_boundary_inserted(self):
        steps = [
            _step("input", sensitive=True),
            _step("navigate", url="https://a.com"),
            _step("navigate", url="https://b.com"),
        ]
        result = detect_phases(steps)
        assert sum(1 for s in result if s["action"] == "__login_phase_end") == 1


class TestOTPDetection:
    def test_otp_keyword_in_selector(self):
        steps = [
            _step("input", sensitive=True, selectors=[{"strategy": "css", "value": "input#otp-field"}]),
        ]
        result = detect_phases(steps)
        assert "otp" in result[0]["tags"]

    def test_otp_vietnamese_keyword(self):
        steps = [
            _step("input", sensitive=True, selectors=[{"strategy": "aria-label", "value": "Nhập mã xác nhận"}]),
        ]
        result = detect_phases(steps)
        assert "otp" in result[0]["tags"]

    def test_no_otp_without_sensitive(self):
        steps = [
            _step("input", sensitive=False, selectors=[{"strategy": "css", "value": "input#otp"}]),
        ]
        result = detect_phases(steps)
        assert "otp" not in result[0].get("tags", [])


class TestDateFieldDetection:
    def test_date_dd_mm_yyyy(self):
        steps = [_step("input", value="15/03/2024")]
        result = detect_phases(steps)
        assert "date_field" in result[0]["tags"]
        assert result[0]["dynamic"] is True

    def test_date_yyyy_mm_dd(self):
        steps = [_step("input", value="2024-03-15")]
        result = detect_phases(steps)
        assert "date_field" in result[0]["tags"]

    def test_no_date_for_non_date_value(self):
        steps = [_step("input", value="hello world")]
        result = detect_phases(steps)
        assert "date_field" not in result[0].get("tags", [])

    def test_sensitive_input_not_tagged_date(self):
        steps = [_step("input", sensitive=True, value="15/03/2024")]
        result = detect_phases(steps)
        # sensitive inputs have value=None in practice, but even if value present, sensitive skips date
        # Actually our code checks `not sensitive` — so sensitive=True won't get date_field
        assert "date_field" not in result[0].get("tags", [])


class TestDownloadDetection:
    def test_download_action(self):
        steps = [_step("download")]
        result = detect_phases(steps)
        assert "likely_download" in result[0]["tags"]

    def test_click_with_export_text(self):
        steps = [_step("click", selectors=[{"strategy": "text", "value": "Xuất báo cáo"}])]
        result = detect_phases(steps)
        assert "likely_download" in result[0]["tags"]

    def test_click_with_download_text(self):
        steps = [_step("click", selectors=[{"strategy": "text", "value": "Download file"}])]
        result = detect_phases(steps)
        assert "likely_download" in result[0]["tags"]

    def test_click_without_download_keyword(self):
        steps = [_step("click", selectors=[{"strategy": "text", "value": "Submit form"}])]
        result = detect_phases(steps)
        assert "likely_download" not in result[0].get("tags", [])


class TestSuggestDynamicParams:
    def test_first_date_field_maps_to_date_from(self):
        steps = [
            {"seq": 0, "action": "input", "value": "15/03/2024", "tags": ["date_field"], "dynamic": True},
            {"seq": 1, "action": "click", "value": None, "tags": []},
        ]
        suggestions = suggest_dynamic_params(steps)
        assert len(suggestions) == 1
        assert suggestions[0]["suggested"] == "{{runtime.date_from}}"
        assert suggestions[0]["param"] == "date_from"
        assert suggestions[0]["seq"] == 0

    def test_two_date_fields_map_to_from_then_to_in_order(self):
        steps = [
            {"seq": 0, "action": "input", "value": "01/05/2026", "tags": ["date_field"]},
            {"seq": 1, "action": "click", "value": None, "tags": []},
            {"seq": 2, "action": "input", "value": "29/05/2026", "tags": ["date_field"]},
        ]
        suggestions = suggest_dynamic_params(steps)
        assert [s["param"] for s in suggestions] == ["date_from", "date_to"]
        assert [s["seq"] for s in suggestions] == [0, 2]

    def test_third_date_field_gets_numbered_param(self):
        steps = [{"seq": i, "action": "input", "value": "01/01/2026", "tags": ["date_field"]} for i in range(3)]
        assert [s["param"] for s in suggest_dynamic_params(steps)] == ["date_from", "date_to", "date_3"]

    def test_no_suggestions_without_date_tag(self):
        steps = [{"seq": 0, "action": "input", "value": "hello", "tags": []}]
        assert suggest_dynamic_params(steps) == []


class TestSeqRenumbering:
    def test_seq_renumbered_after_boundary_insert(self):
        steps = [
            _step("input", sensitive=True),
            _step("navigate", url="https://a.com"),
        ]
        result = detect_phases(steps)
        for i, s in enumerate(result):
            assert s["seq"] == i


def _click(desc, sel, strategy="css"):
    return {"seq": 0, "action": "click", "selectors": [{"strategy": strategy, "value": sel}], "value": None,
            "sensitive": False, "dynamic": False, "timeout_seconds": 30, "description_auto": desc}


def _click_multi(desc, selectors):
    """A click with multiple selectors, in the recorder's stable-first order."""
    return {"seq": 0, "action": "click", "selectors": selectors, "value": None,
            "sensitive": False, "dynamic": False, "timeout_seconds": 30, "description_auto": desc}


class TestPickerMechanicCleanup:
    """Effect-based, widget-agnostic removal of date-picker mechanic clicks."""

    def test_drops_calendar_clicks_before_date_value(self):
        steps = [
            _step("navigate", url="https://bi/FAF001.aspx"),
            _click("Mở lịch", "#dpFrom_popupButton"),   # popup open (calendar semantics)
            _click("tháng trước", "a.rpPrev"),            # month nav
            _click("15", "td:nth-of-type(3) > a"),        # day cell (positional)
            _step("input", value="15/06/2026", selectors=[{"value": "#dpFrom_dateInput"}]),
            _step("download", selectors=[{"value": "#btnExport"}]),
        ]
        out = detect_phases(steps)
        assert [s["action"] for s in out] == ["navigate", "input", "download"]
        assert any("date_field" in (s.get("tags") or []) for s in out)

    def test_keeps_legitimate_click_before_date(self):
        steps = [
            _click("Tìm kiếm", "a=Tìm kiếm"),  # stable, non-calendar → keep
            _step("input", value="01/06/2026", selectors=[{"value": "#txt"}]),
        ]
        out = detect_phases(steps)
        assert any(s["action"] == "click" and s["description_auto"] == "Tìm kiếm" for s in out)

    def test_keeps_picker_looking_click_when_no_date_follows(self):
        # A day-cell-looking click that is NOT followed by a captured date is kept —
        # the drop is anchored to an actual date_field (effect-based), not the look alone.
        steps = [_click("15", "td:nth-of-type(3)"), _step("navigate", url="https://x")]
        out = detect_phases(steps)
        assert any(s["action"] == "click" for s in out)

    # ── Adversarial over-drop guards (false-positive bounds) ──────────────────

    def test_keeps_numbered_button_with_stable_id_before_date(self):
        # A real numbered control (e.g. a "15" tab/step button) that HAS a stable id is
        # NOT a calendar cell — it must survive even immediately before a date input.
        steps = [
            _click("15", "#tab-15"),
            _step("input", value="15/06/2026", selectors=[{"value": "#txtFrom"}]),
        ]
        out = detect_phases(steps)
        assert any(s["action"] == "click" and s["description_auto"] == "15" for s in out)

    def test_keeps_pagination_next_with_stable_id_before_date(self):
        # "Next page" pagination with a stable id is a real navigation, not month-nav.
        steps = [
            _click_multi("Next", [{"strategy": "aria-label", "value": "Next page"},
                                  {"strategy": "css", "value": "#pager_next"}]),
            _step("input", value="01/06/2026", selectors=[{"value": "#txtFrom"}]),
        ]
        out = detect_phases(steps)
        assert any(s["action"] == "click" and s["description_auto"] == "Next" for s in out)

    def test_keeps_data_table_row_click_with_testid_before_date(self):
        # Clicking a data-table row that carries a data-testid, then typing a date filter.
        steps = [
            _click_multi("Row 3", [{"strategy": "data-testid", "value": "order-row-3"},
                                   {"strategy": "css", "value": "tr:nth-of-type(3) > td"}]),
            _step("input", value="20/06/2026", selectors=[{"value": "#txtDate"}]),
        ]
        out = detect_phases(steps)
        assert any(s["action"] == "click" and s["description_auto"] == "Row 3" for s in out)

    def test_first_step_date_field_does_not_underflow(self):
        # A date_field as the FIRST step must not crash on the j=-1 backscan.
        steps = [_step("input", value="15/06/2026", selectors=[{"value": "#txtFrom"}])]
        out = detect_phases(steps)
        assert out[0]["action"] == "input"
        assert "date_field" in (out[0].get("tags") or [])

    def test_two_date_fields_from_to_each_clean_their_own_run(self):
        # from-date picker + to-date picker: each date's preceding mechanic run is
        # dropped; the dates and any stable click between them survive.
        steps = [
            _click("tháng sau", "a.rpNext"),
            _click("10", "td:nth-of-type(2) > a"),
            _step("input", value="10/06/2026", selectors=[{"value": "#txtFrom"}]),
            _click("15", "td:nth-of-type(3) > a"),
            _step("input", value="15/06/2026", selectors=[{"value": "#txtTo"}]),
        ]
        out = detect_phases(steps)
        actions = [s["action"] for s in out]
        assert actions == ["input", "input"]
        assert all("date_field" in (s.get("tags") or []) for s in out)

    def test_contiguity_breaks_on_non_mechanic_click(self):
        # A stable click sitting between a mechanic click and the date breaks the run —
        # the mechanic click ABOVE the stable one is NOT dropped (not contiguous).
        steps = [
            _click("tháng trước", "a.rpPrev"),
            _click("Áp dụng", "#btnApply"),  # stable, breaks contiguity
            _step("input", value="01/06/2026", selectors=[{"value": "#txtFrom"}]),
        ]
        out = detect_phases(steps)
        descs = [s.get("description_auto") for s in out if s["action"] == "click"]
        assert "Áp dụng" in descs
        assert "tháng trước" in descs  # preserved: not contiguous with the date

    def test_contiguity_breaks_on_intervening_input(self):
        # A non-date input between the mechanic click and the date breaks contiguity.
        steps = [
            _click("15", "td:nth-of-type(3) > a"),
            _step("input", value="hello", selectors=[{"value": "#keyword"}]),
            _step("input", value="01/06/2026", selectors=[{"value": "#txtFrom"}]),
        ]
        out = detect_phases(steps)
        assert any(s["action"] == "click" for s in out)  # day-cell click kept (not adjacent)

    def test_idempotent_second_pass_is_stable(self):
        # detect_phases re-runs in the library route on already-cleaned steps; a second
        # pass must be a no-op and seq must stay 0..n-1.
        steps = [
            _click("Mở lịch", "#dpFrom_popupButton"),
            _click("15", "td:nth-of-type(3) > a"),
            _step("input", value="15/06/2026", selectors=[{"value": "#txtFrom"}]),
        ]
        once = detect_phases(steps)
        twice = detect_phases(once)
        assert [s["action"] for s in once] == [s["action"] for s in twice]
        assert [s["seq"] for s in twice] == list(range(len(twice)))


def _df(sel, val):
    return {"seq": 0, "action": "input", "value": val, "selectors": [{"value": sel}],
            "sensitive": False, "dynamic": False, "timeout_seconds": 30, "description_auto": "input"}


class TestDateFieldDedup:
    """Same-picker duplicate date fields (visible input + hidden ISO mirror) collapse."""

    def test_collapses_visible_and_hidden_mirror(self):
        steps = [
            _step("navigate", url="https://bi/FAF001.aspx"),
            _df("#ctl00_MainContent_cbo_fromDate_dateInput", "03/06/2026"),  # visible
            _df("#ctl00_MainContent_cbo_fromDate", "2026-06-01"),            # hidden ISO mirror
            _df("#ctl00_MainContent_cbo_toDate_dateInput", "03/06/2026"),
            _df("#ctl00_MainContent_cbo_toDate", "2026-06-01"),
        ]
        out = detect_phases(steps)
        kept = [s for s in out if "date_field" in (s.get("tags") or [])]
        assert len(kept) == 2  # one from, one to
        # the VISIBLE (_dateInput, dd/mm/yyyy) field is kept, the ISO mirror dropped
        assert all(s["selectors"][0]["value"].endswith("_dateInput") for s in kept)

    def test_from_and_to_not_merged(self):
        # Different base ids → distinct pickers → both kept.
        steps = [_df("#x_fromDate_dateInput", "01/06/2026"), _df("#x_toDate_dateInput", "30/06/2026")]
        out = detect_phases(steps)
        kept = [s for s in out if "date_field" in (s.get("tags") or [])]
        assert len(kept) == 2

    def test_prefix_without_separator_not_merged(self):
        # `date1` vs `date10` are different fields (no separator boundary) → not merged.
        steps = [_df("#date1", "01/06/2026"), _df("#date10", "30/06/2026")]
        out = detect_phases(steps)
        kept = [s for s in out if "date_field" in (s.get("tags") or [])]
        assert len(kept) == 2


class TestIdempotence:
    """TD-0217: re-detecting an already-detected recording changes nothing."""

    def test_detect_twice_equals_detect_once(self):
        steps = [
            _step("navigate", url="https://portal.example.com/login"),
            _step("input", sensitive=True, selectors=[{"strategy": "css", "value": "input#otp-field"}]),
            _step("navigate", url="https://portal.example.com/dashboard"),
            _step("input", value="01/09/2026", selectors=[{"strategy": "css", "value": "#from"}]),
            _step("download"),
        ]
        once = detect_phases(steps)
        twice = detect_phases(once)
        assert twice == once
        assert sum(1 for s in twice if s["action"] == "__login_phase_end") == 1
        for s in twice:
            assert len(s["tags"]) == len(set(s["tags"])), s
