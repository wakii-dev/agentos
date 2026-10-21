"""TD-0527: every recording writer accepts only an absolute http(s) ``target_url``.

One validated type (``_recording_shared.HttpTargetUrl``) is shared by the browser
recording start body and the device-recording upload body, so a ``javascript:`` /
``file:`` URL is a 422 at the boundary and is never stored.
"""
from __future__ import annotations

import pytest
from pydantic import ValidationError

from services.api._recording_shared import RecordingStartBody
from services.api.routes_device_recordings import DeviceRecordingCreateBody

BAD = ["javascript:alert(1)", "JAVASCRIPT:alert(1)", "file:///etc/passwd",
       "data:text/html,<b>x</b>", "ftp://portal.example.vn", "portal.example.vn",
       "https://", "   "]
GOOD = ["https://portal.example.vn/login", "http://10.0.0.5:8080/app", "HTTPS://A.VN"]


def _start(url):
    return RecordingStartBody(target_url=url)


def _device(url):
    return DeviceRecordingCreateBody(steps=[{"op": "goto"}], target_url=url)


@pytest.mark.parametrize("build", [_start, _device])
@pytest.mark.parametrize("url", BAD)
def test_a_non_http_target_url_is_refused(build, url):
    with pytest.raises(ValidationError):
        build(url)


@pytest.mark.parametrize("build", [_start, _device])
@pytest.mark.parametrize("url", GOOD)
def test_an_http_target_url_is_accepted(build, url):
    assert build(url).target_url == url


def test_the_device_body_still_allows_no_target_url():
    assert DeviceRecordingCreateBody(steps=[{"op": "goto"}]).target_url is None
