"""#3168 — replies are scanned every 3 minutes, and one tracked mail is re-read on every scan.

``track_replies`` re-arms a row at ``now + SCAN_INTERVAL``; if that gap were longer than the
``wf_mail_track_replies`` cron period, scans in between would skip the mail (TADS-68804: the
12:45 scan skipped a row re-armed for 12:51). Red when reverted: either value back to 15 minutes.
"""
from __future__ import annotations

import json
from datetime import timedelta
from pathlib import Path

PACK = Path(__file__).resolve().parents[1] / "runtime/workforce_seed/packs/mail-worker.json"


def _track() -> dict:
    return next(w for w in json.loads(PACK.read_text("utf-8"))["workflows"]
                if w["id"] == "wf_mail_track_replies")


def _cron_minutes(cron: str) -> int:
    minute = cron.split()[0]
    assert minute.startswith("*/"), cron
    return int(minute[2:])


def test_the_track_flow_runs_every_three_minutes():
    (trigger,) = _track()["triggers"]
    assert trigger["kind"] == "schedule" and trigger["time_zone"] == "Asia/Ho_Chi_Minh"
    assert _cron_minutes(trigger["cron"]) == 3


def test_a_tracked_mail_is_due_again_by_the_next_scan():
    from services.runtime.activities.mail_flows import SCAN_INTERVAL

    (trigger,) = _track()["triggers"]
    assert SCAN_INTERVAL == timedelta(minutes=3)
    assert SCAN_INTERVAL <= timedelta(minutes=_cron_minutes(trigger["cron"]))


def test_the_track_flow_version_passes_the_portal_republish_on_dev():
    """#3177: dev EKS already holds a Portal-republished 1.2.0 (cron */15); a pack version that does
    not pass it is skipped by the pack sync (#3050), so the 3-minute schedule never arms."""
    major = int(_track()["version"].split(".")[0])
    assert major >= 2
