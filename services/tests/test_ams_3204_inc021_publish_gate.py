"""#3204 hotfix (spec ams-inc-02-1-aegis AD-34): 1.7.3 could not publish — s00j read pictures with
``mcp_jira_files_jira_get_attachment@1.1.0``, a mandatory ``skill_owner_secret`` usage of ``jira-files``
the owner had not bound, so W1-01 saw INC-02.1 as ``tested`` and refused every hand-off. 1.7.4 pins
1.2.0 (= 1.1.0 + ``on_tool_error = degrade``): the usage is optional for the readiness doors."""
from __future__ import annotations

import copy

from services.runtime.tools.mcp_credentials_resolve import definition_usages
from services.runtime.tools.mcp_soft_read import mandatory_usages
from services.runtime.workforce_seed import load_pack
from services.tests._golden_fake_engine import compile_workflows

PACK_ID = "ams-w4-channel-integration-check"
TENANT = "fptshop"


def _usages(pack: dict, canonical: str) -> list[dict]:
    compiled = next(c for c in compile_workflows(pack, TENANT).values() if c.canonical == canonical)
    return definition_usages(compiled.definition)


def test_the_picture_download_is_an_optional_usage_so_inc021_publishes_unbound():
    usages = _usages(load_pack(PACK_ID), "wf_ams_inc_02_1")
    pictures = [u for u in usages if u["usage_id"] == "s00j_get_attachment"]
    assert pictures and all(u["server_key"] == "jira-files" and u["optional"] for u in pictures)
    assert not [u for u in mandatory_usages(usages) if u["server_key"] == "jira-files"]


def test_the_gate_is_red_without_the_degrade_pin():
    pack = copy.deepcopy(load_pack(PACK_ID))
    wf = next(w for w in pack["workflows"] if w["id"] == "wf_ams_inc_02_1")
    step = next(s for s in wf["definition"]["steps"] if s["id"] == "s00j_get_attachment")
    step["skill_ref"]["version"] = "1.1.0"
    left = [u for u in mandatory_usages(_usages(pack, "wf_ams_inc_02_1"))
            if u["usage_id"] == "s00j_get_attachment"]
    assert left, "1.1.0 has no degrade ⇒ the usage stays mandatory"


def test_inc021_asks_the_owner_for_no_secret_it_had_not_bound_before_3204():
    """INC-02.1 has no mandatory owner-secret usage left: the requester's ticket read is a soft
    read (get_issue 1.1.0) and the picture download added by #3204 is one too (get_attachment 1.2.0)."""
    pack = load_pack(PACK_ID)
    wf = next(w for w in pack["workflows"] if w["id"] == "wf_ams_inc_02_1")
    strategies = wf["definition"]["mcp_server_strategies"]
    asked = {u["server_key"] for u in mandatory_usages(_usages(pack, "wf_ams_inc_02_1"))
             if strategies.get(u["server_key"]) == "skill_owner_secret"}
    assert asked == set()


def test_s00l_names_a_degraded_download_like_a_failed_one_and_keeps_a_refusal_apart():
    """get_attachment@1.2.0 degrades: the for_each report row is ``status: degraded`` with only the
    reason in ``tool_error`` (no ``code``). A failed row still carries code / error text."""
    from services.tests.test_ams_2321_inc021_monitor import _derive

    images = [{"filename": f"{n}.png"} for n in ("a", "b", "c", "d")]
    fetch = [{"index": 0, "status": "degraded", "tool_error": "http"},
             {"index": 1, "status": "degraded", "tool_error": "schema"},      # aegis 422 image_*
             {"index": 2, "status": "failed", "code": "invalid_arguments"},   # as before 1.7.4
             {"index": 3, "status": "succeeded"}]
    row = {"fetch": fetch, "images": images, "ocr": [], "ocr_report": [], "shots": []}
    got = _derive("s00l_image_text", row)
    assert list(got["failed_idx"]) == [0]                                # the degraded download
    assert list(got["refused_idx"]) == [1, 2]                            # refusals stay apart
    assert [d["file"] for d in got["download_failed"]] == ["a.png"]
