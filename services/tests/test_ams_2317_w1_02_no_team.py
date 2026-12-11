"""#2317 — W1-02 ``s04_narrative`` must not fail a hand-over that names no team (regression of #2241).

#2241 handed the narrative 13 named columns of ``s02e_transform`` as REQUIRED references. ``team_person``
(``… or None``) is empty whenever the calling workflow passes no ``assignee_team`` — SR-22.2 (PL only), the
Bước 8 branches of INC-07.1 / INC-19.1, INC-13.1 ``missing_fields`` — so the run failed with
``UNRESOLVED_REFERENCE`` before writing anything (E2E CI 2026-11-19, run_5e0ebf59e9d746bd). The context
feeds a text draft: an empty value only drops its line.

Red when reverted: test 2 (the executor's fail-loud resolver raises on the empty ``team_person``).
#2335: the context no longer reads s02e at all; both tests pin that (red on the old context).
"""
from __future__ import annotations

import json
import re
from pathlib import Path

PACKS = Path(__file__).resolve().parents[1] / "runtime/workforce_seed/packs"
W1 = PACKS / "ams-w1-ticket-coordination.json"
OVERLAY = PACKS / "authoring" / "ams-w1-ticket-coordination.json"
_REF = re.compile(r"^\$\{(?P<body>[^}]*)\}$")


def _w1_02() -> dict:
    return next(w for w in json.loads(W1.read_text("utf-8"))["workflows"] if w["id"] == "wf_ams_w1_02")


def _narrative() -> dict:
    return next(s for s in _w1_02()["definition"]["steps"] if s["id"] == "s04_narrative")


def test_the_narrative_reads_no_transform_column_in_the_pack_and_the_overlay():
    """#2335 (spec ams-use-case-contract R-6, coordinator decision) supersedes the #2317 fix: the
    context no longer reads ANY ``s02e_transform`` column (the class that failed on an empty
    ``team_person``); its hand-off values are optional references."""
    overlay = json.loads(OVERLAY.read_text("utf-8"))["workflows"]["wf_ams_w1_02"]
    assert _w1_02()["version"] == overlay["version"] == "1.67.0"  # #2934: W1-02 1.65.0 (and earlier bumps); #2535: W1-02 1.51.0 (issue_type_to, INC-21.1 Support Request); #2517: W1-01 1.68.0 / W1-02 1.50.0 (on_no_handback); #2515: W1-02 1.49.0 (PL chỉ phân loại, pl_classify_only); #2494: W1-02 1.48.0 (gắn Monitor không chuyển 1. Confirm); #2503: W1-02 1.47.1 (đọc ams_assignee_by_pl 1.6.0); #2474: W1-02 1.46.0 (lượt có ghi chú: chỉ s04_narrative); #2483: W1-02 1.44.2 (Start Date = ngày chuyển Confirm, chỉ lượt chuyển Confirm); #2477: W1-02 1.44.0 (kết luận không PL đi nhánh kết luận); #2454: W1-02 1.43.2 (reply_greeting); #2443: W1-02 1.43.1 (Start Date + nhãn thẻ, kiểu date); #2411: W1-02 1.42.0; #2383: W1-02 1.41.0 (team_comment tags the assignee); #2378: W1-02 1.40.0 (nhãn tracking); #2310: W1-02 1.38.0 (card title without ticket summary; s02g_card_title removed); #2361 lát 1: W1-02 1.33.0 (thẻ duyệt gọn); #2360; #2335: W1-02 1.31.0 (K6 comment + card); #2334: reply → W1-04; #2310: W1-02 1.39.0
    with_conclusion = next(s for s in _w1_02()["definition"]["steps"]
                           if s["id"] == "s04k_conclusion_narrative")["inputs"]["context"]
    for ctx in (_narrative()["inputs"]["context"],
                overlay["steps"]["s04_narrative"]["inputs"]["context"], with_conclusion):
        text = json.dumps(ctx, ensure_ascii=False)
        assert "s02e_transform" not in text and "s01_mapping" not in text, text
    for value in with_conclusion["conclusion"].values():
        assert _REF.match(value).group("body").endswith("?"), value


def test_a_hand_over_without_a_team_or_a_reply_resolves_the_narrative_context():
    from services.runtime.executor import _resolve_value

    vars_ = {
        "issue_key": "TADS-1",
        "s02a_jira_get_issue": {"description": "mô tả", "summary": "tiêu đề", "priority": "High"},
        "s02e_transform": {"rows_derived": [{"team_person": None}]},  # no assignee_team
    }
    ctx = _resolve_value(_narrative()["inputs"], vars_, fail_loud=True)["context"]
    assert ctx == {"issue_key": "TADS-1", "summary": "tiêu đề", "description": "mô tả"}
