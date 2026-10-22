"""Lane-found (T-11, ``teach_recorded``): the login check opens the page the replay opens.

R-13 / D-11: a probe opens a page in the right profile and runs ``detectLogin``. It opened
the recording's ``target_url`` — for a recording made from the sign-in page, the sign-in
page itself — which ALWAYS looks like "login required" (password field, ``/login`` path).
Every live session was reported expired, every row got a notice and a sign-in window. The
probe now opens the first page after the person's sign-in phase (``__login_phase_end``),
exactly where the replay starts.
"""
from __future__ import annotations

from services.runtime.devices.session_probe import _site
from services.tests._de_support import TENANT
from services.tests._teach_rec_device_support import seed_recording

SIGN_IN_THEN_WORK = [
    {"seq": 0, "action": "navigate", "url": "https://portal.example.test/login"},
    {"seq": 1, "action": "input", "value": "a", "selectors": [{"strategy": "css", "value": "#u"}]},
    {"seq": 2, "action": "__login_phase_end"},
    {"seq": 3, "action": "navigate", "url": "https://portal.example.test/documents"},
    {"seq": 4, "action": "click", "selectors": [{"strategy": "css", "value": "#dl"}]},
]


def test_the_probe_opens_the_first_page_after_the_sign_in_phase(pg_store):
    seed_recording(pg_store, recording_id="rec_probe_url", steps=SIGN_IN_THEN_WORK, config=[],
                   target_url="https://portal.example.test/login")
    with pg_store._conn() as c:
        assert _site(pg_store, c, tenant_id=TENANT, recording_id="rec_probe_url") == (
            "https://portal.example.test", "https://portal.example.test/documents")


def test_without_a_sign_in_phase_the_recording_page_is_used(pg_store):
    seed_recording(pg_store, recording_id="rec_probe_plain", config=[],
                   steps=[{"seq": 0, "action": "navigate",
                           "url": "https://bi.example.test/report"}],
                   target_url="https://bi.example.test/report")
    with pg_store._conn() as c:
        assert _site(pg_store, c, tenant_id=TENANT, recording_id="rec_probe_plain")[1] == \
            "https://bi.example.test/report"
