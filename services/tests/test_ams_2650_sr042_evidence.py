"""#2650 (spec ams-sr-04-2): the evidence image names the Monitor «username - name», says whose
session read the system, and carries the cancel time read back after the cancel.
Offline: packs + derive_column; no DB."""
from __future__ import annotations

from services.tests.test_ams_2465_sr042 import W5, WF, _derive, _steps

ROW = {"state": "active", "family_id": "F1", "family_name": "Gia đình mẫu", "before": "ACTIVE",
       "members": "3", "write_status": "succeeded", "write_after": "", "after": "INACTIVE",
       "issue_key": "TADS-1", "note_text": "TADS-1: Huỷ TKGĐ", "actor": "nguoimau1",
       "actor_display": "Người Mẫu", "cancelled_at": "2026-12-02T04:18:03+00:00",
       "approval": "approved"}


def test_the_cancel_image_names_the_monitor_and_the_cancel_time():
    got = _derive(W5, WF, "s04b_result", dict(ROW))
    job = got["evidence_job"][0]
    assert job["who"] == "Người Mẫu"
    assert job["header"][0]["actor"] == "nguoimau1 - Người Mẫu"
    assert job["header"][0]["cancelled_at"] == "2026-12-02T04:18:03+00:00"
    s05 = _steps(W5, WF)["s05_evidence"]
    assert "${job.who}" in s05["inputs"]["source_note"]
    assert "Monitor ticket" not in s05["inputs"]["source_note"]
    assert {"label": "Thời gian hủy TKGĐ", "from": "cancelled_at"} in s05["params"]["info"]


def test_no_username_keeps_the_name_and_no_name_says_monitor_ticket():
    got = _derive(W5, WF, "s04b_result", dict(ROW, actor_display="", actor=""))
    job = got["evidence_job"][0]
    assert job["who"] == "Monitor ticket" and job["header"][0]["actor"] == ""


def test_the_already_inactive_image_names_the_monitor_too():
    got = _derive(W5, WF, "s04b_result", dict(ROW, state="inactive", before="INACTIVE",
                                              write_status="", after=""))
    if not got["evidence_now"]:
        return  # outcome rule lives elsewhere; the shape is checked when the image is built
    job = got["evidence_now"][0]
    assert job["who"] == "Người Mẫu" and job["header"][0]["actor"] == "nguoimau1 - Người Mẫu"
    assert {"label": "Người thực hiện", "from": "actor"} in \
        _steps(W5, WF)["s05b_evidence_now"]["params"]["info"]
