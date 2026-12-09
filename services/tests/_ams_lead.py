"""The AMS sheet row 5 / 6 sentence that opens every comment W1-02 posts to the project team (#2934).

Tests of the text AFTER it (summary, team text, note) strip it first; the sentence itself is pinned
by ``test_the_comment_opens_with_the_ams_sheet_sentence`` and ``test_the_run_posts_the_ams_sheet_
sentence_first`` (test_ams_2360_w1_02_team_comment).
"""
from __future__ import annotations

import re

AMS_LEAD = re.compile(
    r"^Nhờ (?:team dự án(?: của \[~[^\]]+\])? kiểm tra và xử lý giúp AMS case này ạ\."
    r"|(?:\[~[^\]]+\]|team dự án) hỗ trợ yêu cầu này giúp AMS ạ\.)\n\n")


def strip_ams_lead(text: str) -> str:
    return AMS_LEAD.sub("", text, count=1)
