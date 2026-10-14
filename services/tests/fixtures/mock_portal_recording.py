"""Recorded browser steps that drive the mock portal end-to-end.

These steps mirror the shape the recorder (``recording_engine.py``) captures for
a real e-invoice portal and conform to ``RECORDED_STEP_SCHEMA``
(``services/runtime/agent_types/_schemas.py``):

    navigate  → /login                 (load the form)
    input     → username field
    input     → password field
    click     → submit  (POST /login → Set-Cookie + 302 /dashboard)
    navigate  → /dashboard             (land on the authed page)
    download  → click "Export CSV" → GET /export.csv (attachment)

Portal URLs are parameterised with ``{{runtime.base_url}}`` placeholders so the
same recording works against whatever loopback port the mock portal binds — the
E2E supplies ``dynamic_params={"base_url": portal.base_url}``. The download step
carries a real trigger selector so ``replay()`` drives it through Playwright's
``page.expect_download()`` (the production capture path), not a queued event.
"""
from __future__ import annotations

from services.tests.fixtures.mock_portal import PORTAL_PASSWORD, PORTAL_USERNAME


def build_recorded_steps() -> list[dict]:
    """Return the recorded_steps list targeting the mock portal."""
    return [
        {
            "seq": 0,
            "action": "navigate",
            "url": "{{runtime.base_url}}/login",
            "timeout_seconds": 30,
            "description_auto": "Open portal login page",
        },
        {
            "seq": 1,
            "action": "input",
            "selectors": [
                {"strategy": "css", "value": "#username"},
                {"strategy": "aria-label", "value": "username"},
            ],
            "value": PORTAL_USERNAME,
            "timeout_seconds": 30,
            "description_auto": "Fill username",
        },
        {
            "seq": 2,
            "action": "input",
            "selectors": [
                {"strategy": "css", "value": "#password"},
                {"strategy": "aria-label", "value": "password"},
            ],
            "value": PORTAL_PASSWORD,
            "sensitive": True,
            "timeout_seconds": 30,
            "description_auto": "Fill password",
        },
        {
            "seq": 3,
            "action": "click",
            "selectors": [
                {"strategy": "css", "value": "#login-btn"},
                {"strategy": "role-name", "value": "button=Sign in"},
            ],
            "timeout_seconds": 30,
            "description_auto": "Submit login",
        },
        {
            "seq": 4,
            "action": "navigate",
            "url": "{{runtime.base_url}}/dashboard",
            "timeout_seconds": 30,
            "description_auto": "Open dashboard",
        },
        {
            "seq": 5,
            "action": "download",
            "selectors": [
                {"strategy": "css", "value": "#export-link"},
                {"strategy": "text", "value": "Export CSV"},
            ],
            "filename_pattern": r"export.*\.csv",
            "timeout_seconds": 60,
            "description_auto": "Export CSV download",
        },
    ]
