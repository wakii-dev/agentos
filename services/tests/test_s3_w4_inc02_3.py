"""INC-02.3 on the real FPTShop product page + CMS image fields through aegis (spec
ams-inc-02-3-aegis R-1…R-9, AD-1…AD-12). Offline, on the shared golden engine: the golden
pins the end-to-end behaviour, this file pins the rules themselves (which file names count as an
image or clip, the guards, what each of the four conclusions hands over, read-only and no owner
credential) and that each piece is red when reverted."""
from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from services.runtime.workforce_seed import load_pack
from services.tests import _golden_fake_engine as _fake
from services.runtime.executor import _resolve_value
from services.tests._golden_fake_engine import compile_workflows


def _ui_model(vars_, step, spec):
    """The vision double for ``ui_issue_check`` (#2895): the ticket text carries the verdict the
    case wants: ``[ui:no]`` / ``[ui:unclear]``; anything else is an error the page shows."""
    kinds = {op["kind"] for op in spec["operations"]}
    assert kinds == {"ui_issue_check"}, kinds
    text = _resolve_value(step["inputs"], vars_, fail_loud=True)["description"]
    found = "no" if "[ui:no]" in text else "unclear" if "[ui:unclear]" in text else "yes"
    return {"verdict": {"found": found, "reason": "mẫu", "evidence": "", "images": 1}}


def run_golden(*args, **kw):
    return _fake.run_golden(*args, model=_ui_model, **kw)

GOLDEN = Path(__file__).parent / "fixtures" / "workflow_golden"
PACK_ID = "ams-w4-channel-integration-check"
WF = "wf_ams_inc_02_3"
TENANT = "fptshop"
HAS_MEDIA = "s00b_media_check.rows_derived.0.has_media"
NO_MEDIA = ("inc023_no_attachments_asks_for_media", "inc023_only_pdf_and_xlsx_asks_for_media",
            "inc023_lookalike_names_ask_for_media")
CONCLUSIONS = {"product_unresolved", "web_image_missing", "cms_not_published", "data_ok", "ui_not_seen",
               "ui_page_error"}


def _lines(name: str) -> list[dict]:
    return [json.loads(x) for x in (GOLDEN / name).read_text(encoding="utf-8").splitlines() if x]


def _cases() -> dict[str, dict]:
    return {c["id"]: c for c in _lines(f"{WF}.jsonl")[1:]}


def _steps(pack: dict) -> dict[str, dict]:
    wf = next(w for w in pack["workflows"] if w["id"] == WF)
    return {s["id"]: s for s in wf["definition"]["steps"]}


def _run_golden(tmp_path, mutate=None):
    pack = copy.deepcopy(load_pack(PACK_ID))
    if mutate:
        mutate(_steps(pack))
    code, scores, engine = run_golden(GOLDEN / f"{WF}.jsonl", tmp_path,
                                      compile_workflows(pack, TENANT), tenant=TENANT)
    return code, {c["id"] for c in scores["cases"] if not c["strict"]}, engine


def _run_with_attachments(tmp_path, *filenames: str) -> dict:
    """One run of the first golden case whose ticket carries exactly ``filenames``."""
    head, *cases = _lines(f"{WF}.jsonl")
    case = copy.deepcopy(cases[0])
    (record,) = case["mock"]["records"]["jira-requester-read"]
    record["outputs"]["jira_get_issue"]["attachments"] = [
        {"id": str(i + 1), "filename": n, "mime_type": "application/octet-stream", "size": 1}
        for i, n in enumerate(filenames)]
    case["mock"]["records"].pop("jira-files", None)
    files = [{"attachment_id": str(i + 1), "outputs": {"jira_get_attachment": {
        "attachment_id": str(i + 1), "base64": f"minio://agentos/tenants/fptshop/mcp/jira-files/ingest/run/run_mock/f{i}.png",
        "encoding": "base64", "filename": n, "mime_type": "image/png", "size_bytes": 1, "text": None, "truncated": False}}}
        for i, n in enumerate(filenames) if n.lower().endswith((".png", ".jpg", ".jpeg"))
        and not n.startswith("product-")]
    if files:
        case["mock"]["records"]["jira-files"] = files
    one = tmp_path / "one.jsonl"
    one.write_text("".join(json.dumps(x, ensure_ascii=False) + "\n" for x in (head, case)),
                   encoding="utf-8")
    _code, _scores, engine = run_golden(one, tmp_path / "run", compile_workflows(
        load_pack(PACK_ID), TENANT), tenant=TENANT)
    (run,) = engine.runs.values()
    return run


# ── the golden ───────────────────────────────────────────────────────────────────────────────


def test_the_golden_is_synthetic_names_the_new_servers_and_covers_every_conclusion():
    wf = next(w for w in load_pack(PACK_ID)["workflows"] if w["id"] == WF)
    assert wf["golden"] == f"services/tests/fixtures/workflow_golden/{WF}.jsonl"
    for name in (WF, f"{WF}_broken"):
        config = _lines(f"{name}.jsonl")[0]["golden_config"]
        assert config["workflow_id"] == f"{WF}.{TENANT}" and config["synthetic"] is True
        assert set(config["mock_servers"]) == {"ict-product-read", "ict-product-search", "jira-files",
                                               "jira-requester-read", "web-page-shot"}
    cases = _cases()
    assert len(cases) == 25 and len(_lines(f"{WF}_broken.jsonl")) == 2
    seen = {c["expect"]["decisions"]["outputs.s03a_detect.decisions"][0]["check_id"]
            for c in cases.values() if "outputs.s03a_detect.decisions" in c["expect"]["decisions"]}
    assert seen == CONCLUSIONS
    assert {c["kind"] for c in cases.values()} == CONCLUSIONS | {"no_media", "no_monitor", "read_error"}


def test_every_case_seeds_a_ticket_of_its_own_with_or_without_media():
    import re

    media = re.compile(r"(?i)\.(jpe?g|png|heic|webp|mp4|mov)$")
    for cid, case in _cases().items():
        (record,) = case["mock"]["records"]["jira-requester-read"]
        assert record["key"] == case["trigger"]["inputs"]["issue_key"], cid
        names = [a["filename"] for a in record["outputs"]["jira_get_issue"]["attachments"]]
        assert any(media.search(n) for n in names) is (cid not in NO_MEDIA), (cid, names)


def test_every_conclusion_goes_to_wf_w1_02():
    """#2423: every conclusion (data_ok too) goes to WF-W1-02, which then replies to the requester with the
    conclusion's own result / cause; the PL stays blank (AMS chooses it, spec AD-3)."""
    for cid, case in _cases().items():
        d = case["expect"]["decisions"]
        check = (d.get("outputs.s03a_detect.decisions") or [{}])[0].get("check_id")
        if check:
            assert d["outputs.s03e_handoff.target_workflow"] == "wf_ams_w1_02", cid
        else:
            assert d["steps.s03e_handoff.status"] == "skipped", cid
        assert d["writes"] == 0, cid


def test_the_conclusion_text_never_claims_the_ui_matches():
    """R-9: nothing here compares the web with the CMS images, so no reason says it matches."""
    steps = _steps(load_pack(PACK_ID))
    rules = steps["s03a_detect"]["params"]["rules"]
    assert {r["id"] for r in rules} == CONCLUSIONS
    assert all("khớp" not in r["reason"] for r in rules)
    assert "keyed_reconcile" not in json.dumps(steps)


# ── the entry check: an image or a clip on the ticket (R-7, AD-1) ─────────────────────────────


@pytest.mark.parametrize(("filenames", "media"), [
    ((), False),
    (("bien-ban.pdf",), False),
    (("bien-ban.pdf", "bao-cao.xlsx"), False),
    (("anh-loi-jpg",), False),
    (("png",), False),
    (("ghi-chu.jpg.txt",), False),
    (("nhac.mp3", "hinh.gif", "ban-ve.svg"), False),
    (("ANH-LOI.JPG",), True),
    (("anh.jpeg",), True),
    (("anh.HEIC",), True),
    (("anh.webp",), True),
    (("clip.MOV",), True),
    (("bien-ban.pdf", "clip.mp4"), True),
    # the evidence images WF-W1-02 attached by an earlier run are ours, not the requester's error media
    (("product-web-run_1a2b.png", "product-cms-run_1a2b.png"), False),
    (("product-web-run_1a2b.png", "loi.png"), True),
    (("ảnh lỗi trang sản phẩm.png",), True),
])
def test_only_an_image_or_clip_extension_counts_as_media(tmp_path, filenames, media):
    run = _run_with_attachments(tmp_path, *filenames)
    check = run["outputs"]["s00b_media_check"]["rows_derived"]["records"][0]["has_media"]
    assert check is media
    steps = {s["step_id"]: s["status"] for s in run["steps"]}
    assert steps["s00a_jira_get_issue"] == "succeeded"
    assert run["status"] == ("succeeded" if media else "degraded"), run["error"]
    # without media nothing is read and nothing is handed over, whatever the product is
    assert (steps["s03a_detect"], steps["s02b_facts"]) == (
        ("succeeded", "succeeded") if media else ("skipped", "skipped"))
    assert steps["s03e_handoff"] == "skipped" or media
    assert run["approvals"] == []


@pytest.mark.parametrize("case_id", NO_MEDIA)
def test_no_media_runs_read_no_product_hand_nothing_over_and_say_one_reason(tmp_path, case_id):
    _code, _failed, engine = _run_golden(tmp_path)
    index = list(_cases()).index(case_id)
    run = list(engine.runs.values())[index]
    ref = _cases()[case_id]["trigger"]["inputs"]["product_ref"]
    assert run["status"] == "degraded" and ref in run["error"] and " · " not in run["error"]
    # the sign-in sentence of s03a (AD-20) is skipped by its `unless`: no media gives ONLY the media reason
    assert "đăng nhập" not in run["error"] and "ảnh" in run["error"]
    done = {s["step_id"]: s["status"] for s in run["steps"]}
    assert done["s00a_jira_get_issue"] == done["s00b_media_check"] == "succeeded"
    # no media: the reads either skip or run nothing (no tool call: the golden pins calls.* == 0)
    reads = ("s01a", "s01b", "s01c", "s02a", "s02c")
    assert all(done[s] in ("skipped", "succeeded") for s in done if s[:4] in reads)
    assert all(done[s] == "skipped" for s in done if s[:3] in ("s02", "s03") and s[:4] not in reads)


# ── what the workflow may call (R-1, R-2, AD-9, AD-12) ────────────────────────────────────────


def test_the_workflow_is_read_only_runs_on_aegis_and_needs_no_owner_credential():
    from services.runtime.tools.mcp_credentials_resolve import definition_usages

    pack = load_pack(PACK_ID)
    compiled = compile_workflows(pack, TENANT)[f"{WF}.{TENANT}"].definition
    assert all(s.get("type") != "approval" for s in compiled["steps"])
    calls = [s["inputs"] for s in compiled["steps"] if s.get("activity") == "mcp_call"]
    assert {c["compiled_effects"] for c in calls} == {"read"}
    servers = {s["server_key"]: s for s in pack["mcp_servers"]}
    used = {u["server_key"] for u in definition_usages(compiled)}
    assert used == {"jira-requester-read", "ict-product-search", "ict-product-read", "jira-files"}
    assert {servers[k]["token_strategy"] for k in used} == {"runner_pat", "user"}
    assert {servers[k]["transport"] for k in used} == {"aegis"}
    assert {"getProductDescription", "getProductImages", "getProductVariant"} <= set(
        servers["ict-product-read"]["allow_tools"]
    )
    assert servers["ict-product-search"]["allow_tools"] == ["getProductsBySkus"]
    assert all(servers[k]["delegation_level"] == "L0" for k in used)
    # the planned mocks fptshop-web / cms left the pack with INC-02.2 1.1.0 (#2389, spec ams-inc-02-2-aegis AD-12)
    assert not {"fptshop-web", "cms"} & set(servers) and not {"fptshop-web", "cms"} & used


def test_the_servers_are_not_planned_so_the_workflow_is_not_held():
    import importlib.util

    root = Path(__file__).resolve().parents[2]
    spec = importlib.util.spec_from_file_location("dwf_catalog", root / "docs/specs/_tools/dwf_catalog.py")
    cat = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(cat)
    assert not {"ict-product-read", "ict-product-search"} & set(cat.PLANNED)
    assert {"fptshop-web", "cms"} & set(cat.PLANNED) == {"fptshop-web"}  # INC-02.1 / 02.2 untouched
    assert cat.TOOL_EFFECT[("ict-product-read", "getProductDescription")] == "read"


def test_the_other_w4_workflows_do_not_call_the_new_servers_and_kept_their_tools():
    pack = load_pack(PACK_ID)
    for wf in pack["workflows"]:
        if wf["id"] in (WF, "wf_ams_inc_02_1", "wf_ams_inc_02_2"):
            continue
        text = json.dumps(wf["definition"]["steps"])
        assert "ict-product" not in text and "ict_product" not in text, wf["id"]
    # #2389: INC-02.2 reads the product page spec table on aegis too (no planned fptshop-web tool)
    steps_02_2 = json.dumps(next(w for w in pack["workflows"] if w["id"] == "wf_ams_inc_02_2"))
    assert "mcp_ict_product_read_get_product_attributes" in steps_02_2
    assert "mcp_fptshop_web_get_product_page" not in steps_02_2


# ── the guards (R-5, R-7) and red-on-revert ───────────────────────────────────────────────────


def test_the_guard_chain():
    s = _steps(load_pack(PACK_ID))
    assert s["s00b_media_check"]["depends_on"] == ["s00a_jira_get_issue"]
    assert s["s01a_get_products_by_skus"]["guard"] == (
        f"{HAS_MEDIA} and s00c_product_ref.rows_derived.0.need_lookup")
    assert s["s01c_get_product_images"]["guard"] == s["s02a_get_product_description"]["guard"] == (
        "s01b_get_product_variant.items.0.code and s01b_get_product_variant.items.0.slug")
    assert s["s02b_facts"]["guard"] == HAS_MEDIA
    # s03a also waits for a readable page: a refused company sign-in must not read as "product not found"
    assert s["s03a_detect"]["guard"] == (f"{HAS_MEDIA} and s00c_product_ref.rows_derived.0.has_monitor "
                                         "and (s02f_ui_check.verdict.found != 'yes' or not s02b_facts.rows_derived.0.lookup_blocked)")
    # a skipped s03a has no check_id: nothing after it may run without a real conclusion
    assert s["s03b_conclusion"]["guard"] == "s03a_detect.decisions.0.check_id"
    # ...and a conclusion with no row in the table (other project, deleted row) must not hand over a blank reply
    row = "s03a_detect.decisions.0.check_id and s03b_conclusion.rows_mapped.0.requester_reply_result"
    for step in ("s03c_ticket_text", "s03d_evidence_files", "s03e_handoff"):
        assert s[step]["guard"] == row, step
    # #3113: the product table only when there is product data, or «not found» is itself the conclusion
    assert s["s03d_evidence_web"]["guard"] == row + (" and (s02b_facts.rows_derived.0.found == 'yes'"
                                                     " or s03a_detect.decisions.0.check_id == 'product_unresolved')")
    # sheet 4.4: the CMS image only exists when the product was found (the CMS was read)
    assert s["s03d_evidence_cms"]["guard"] == row + " and s02b_facts.rows_derived.0.found == 'yes'"
    assert "ams_w4_inc_02_3_conclusions" in s["s03e_handoff"]["degrade_when_skipped"]["cases"][0]["reason"]
    case = s["s02b_facts"]["degrade_when_skipped"]["cases"][0]
    assert case["when"] == f"not {HAS_MEDIA}" and "${product_ref}" in case["reason"]


def _expr(steps: dict, step: str, name: str) -> dict:
    return next(d for d in steps[step]["params"]["derivations"] if d["as"] == name)


def _no_facts_guard(steps):
    steps["s02b_facts"].pop("guard")


def _handoff_ignores_a_skipped_conclusion(steps):
    steps["s03e_handoff"].pop("guard")


def _everything_is_media(steps):
    _expr(steps, "s00b_media_check", "has_media")["expr"] = "True"


def _documents_count(steps):
    e = _expr(steps, "s00b_media_check", "has_media")
    e["expr"] = e["expr"].replace("mov)", "mov|pdf|xlsx)")


def _case_sensitive(steps):
    e = _expr(steps, "s00b_media_check", "has_media")
    e["expr"] = e["expr"].replace("(?i)", "")


def _empty_slug_beats_the_lookup(steps):
    _expr(steps, "s00c_product_ref", "slug")["expr"] = "col['link_slug']"


def _variants_images_ignored(steps):
    _expr(steps, "s02b_facts", "multi_image")["expr"] = "False"


def _link_host_not_anchored(steps):
    _expr(steps, "s00c_product_ref", "link_slug")["expr"] = _expr(
        steps, "s00c_product_ref", "link_slug")["expr"].replace("(?:[a-z0-9-]+\\\\.)*", "[^/]*")


def _blocked_flag_off(steps):
    _expr(steps, "s02b_facts", "lookup_blocked")["expr"] = "False"


def _lookup_ignores_the_monitor(steps):
    _expr(steps, "s00c_product_ref", "has_monitor")["expr"] = "1"


def _no_conclusion_guard(steps):
    steps["s03b_conclusion"].pop("guard")


def _no_lookup_guard(steps):
    steps["s01a_get_products_by_skus"].pop("guard")


def _unresolved_goes_on(steps):
    _expr(steps, "s02b_facts", "found")["expr"] = "'yes'"


@pytest.mark.parametrize(("mutate", "red"), [
    (_no_facts_guard, set(NO_MEDIA)),
    (_handoff_ignores_a_skipped_conclusion, set(NO_MEDIA)),
    (_everything_is_media, set(NO_MEDIA)),
    (_documents_count, {"inc023_only_pdf_and_xlsx_asks_for_media"}),
    (_case_sensitive, {"inc023_uppercase_jpg_continues"}),
    (_empty_slug_beats_the_lookup, {"inc023_data_ok_sku", "inc023_web_image_missing_by_sku"}),
    (_variants_images_ignored, {"inc023_data_ok_images_only_under_variants"}),
    (_unresolved_goes_on, {"inc023_unresolved_unknown_sku", "inc023_unresolved_name_only"}),
    (_link_host_not_anchored, {"inc023_unresolved_foreign_host"}),
    (_no_conclusion_guard, set(NO_MEDIA)),
    (_lookup_ignores_the_monitor, {"inc023_no_monitor_reads_nothing"}),
    (_no_lookup_guard, {"inc023_data_ok_link", "inc023_data_ok_link_with_sku_and_slash"}),
])
def test_the_golden_is_red_when_a_piece_is_reverted(tmp_path, mutate, red):
    # the CI gate is decision_strict >= 0.9 (R-6): one red case alone does not exit 1, so the
    # test names the cases that must turn red instead of the exit code
    _code, failed, _engine = _run_golden(tmp_path, mutate)
    assert red <= failed, failed


def test_the_handoff_to_wf_w1_02_carries_the_conclusions_own_texts_a_blank_pl_and_the_evidence():
    """#2423 / #2424: one hand-over for every conclusion. W1-02 replies to the requester from `reply_result` +
    `reply_cause` (blank => no reply), so both come from the conclusions table (AMS edits them as data); the PL
    is the table's (blank: AMS chooses it, spec AD-3) and NEVER the raw check_id (a value Jira refuses:
    FADS-52363 run_2bc45d9458ef4b81); the evidence image is attached; every key sent is a real input of W1-02."""
    pack = load_pack(PACK_ID)
    handoff = _steps(pack)["s03e_handoff"]["params"]
    sent = handoff["handoff_inputs"]
    target = next(w for w in load_pack("ams-w1-ticket-coordination")["workflows"]
                  if w["id"] == handoff["target_workflow"])
    assert handoff["target_workflow"] == "wf_ams_w1_02" == handoff["allowed_targets"][0]
    assert set(sent) <= {i["name"] for i in target["definition"]["inputs"]}
    assert "check_id" not in sent["pl"] and sent["pl"].endswith("rows_mapped.0.pl}")
    # sheet 4.2 + 4.4: the images travel as ONE list built in a step (a hand-over key takes a path, not an expression)
    assert sent["evidence_files"] == "${s03d_evidence_files.rows_derived.0.files}"
    assert "evidence_ref" not in sent and "evidence_filename" not in sent
    assert (handoff["item_key"], handoff["single_card"]) == ("${issue_key}:conclusion", True)
    assert handoff["item_version"] == "${s00a_jira_get_issue.updated?}"
    assert set(handoff["business_keys"]) == {"assignee_team", "pl", "monitor", "reply_cause", "reply_result"}
    assert sent["monitor"] == "${s00a_jira_get_issue.monitor_name?}"
    assert sent["epic"] == "${s03b_conclusion.rows_mapped.0.epic?}"  # W1-02 writes Epic Link from it
    table = next(t for t in pack["tables"] if t["name"] == "ams_w4_inc_02_3_conclusions")
    assert {r["conclusion"] for r in table["rows"]} == CONCLUSIONS
    for row in table["rows"]:
        for key in ("requester_reply_result", "requester_reply_cause"):
            text = row[key]
            assert text.strip() and "${" not in text and "Bước" not in text and "Confirm" not in text, (row, key)
        assert row["pl"] == "ICT2.1" and row["project"] == "FADS" and row["use_case"] == "INC-02.3"
        # #3079: masterdata Epic FADS — 7.7.FADS. Web/App FPTShop lỗi giao diện/thao tác
        assert row["epic"] == "FADS-1868", row["conclusion"]
    ok = next(r for r in table["rows"] if r["conclusion"] == "ui_not_seen")
    # #2866 (AMS 08/12, Bước 8 «không thấy lỗi»): the AMS sentence, word for word
    # #3006: AMS «Kịch bản comment mẫu» — thông tin mô tả chưa đúng với thông tin đã verify
    # #3201 (AMS 14/12 FADS-53870 «comment khó hiểu»): name the page opened and the attached shot
    assert ok["requester_reply_result"] == ("Nhờ {reporter} check lại giúp: em đã mở trang {page_link} (ảnh chụp trang "
                                            "đính kèm) nhưng chưa thấy lỗi như mô tả.")
    assert ok["requester_reply_cause"].startswith("Nếu vẫn tiếp tục có nhu cầu kiểm tra")
    seen = next(r for r in table["rows"] if r["conclusion"] == "data_ok")  # #2992: the AI DID see the error
    assert "không thấy bị lỗi" not in seen["requester_reply_result"] + seen["requester_reply_cause"]


def test_the_shipped_conclusions_table_is_the_draft_table_and_data_ok_claims_no_root_cause():
    """Review of 716dc226: the finished pack kept a stale `data_ok` cause (the generator step replaced no
    existing table). The pack table must equal the draft table; the cause that reaches the requester says the
    error MAY be in the display (the workflow reads data only, spec AD-2), never that it is."""
    draft = json.loads((Path(__file__).resolve().parents[1] / "runtime/workforce_seed/packs/drafts"
                        / f"{PACK_ID}.json").read_text(encoding="utf-8"))
    want = next(t for t in draft["tables"] if t["name"] == "ams_w4_inc_02_3_conclusions")
    got = next(t for t in load_pack(PACK_ID)["tables"] if t["name"] == "ams_w4_inc_02_3_conclusions")
    assert got == want
    cause = next(r for r in got["rows"] if r["conclusion"] == "ui_not_seen")["requester_reply_cause"]
    assert cause.startswith("Nếu vẫn tiếp tục có nhu cầu kiểm tra") and "không phải dữ liệu sản phẩm" not in cause  # #3006


def test_the_reads_run_like_inc_08_1_monitor_sso_for_aegis_and_runner_pat_for_jira():
    """The reads follow INC-08.1 (the one finished use case): the aegis servers as the ticket's Monitor
    (item_actor_sso, one-item lookup + for_each) and the ticket read as `runner_pat`. 1.8.0 took
    skill_owner_secret from INC-02.1/02.2 (both still `tested`): no owner PAT is registered, so publish was
    refused by hook mcp_credential and every hand-over failed TargetNotReady (FADS-52577)."""
    pack = load_pack(PACK_ID)
    wf = next(w for w in pack["workflows"] if w["id"] == WF)["definition"]
    mine = wf["mcp_server_strategies"]
    assert mine == {"ict-product-read": "item_actor_sso", "ict-product-search": "item_actor_sso",
                    "jira-requester-read": "runner_pat", "jira-files": "runner_pat"}
    # INC-08.1 lists no jira-requester-read entry (the pack default applies); here it is explicit and equal to it.
    default = next(m for m in pack["mcp_servers"] if m.get("id") == "jira-requester-read" or m.get("server_key") == "jira-requester-read" or m.get("name") == "jira-requester-read")["token_strategy"]
    assert mine["jira-requester-read"] == default == "runner_pat"
    assert "skill_owner_secret" not in mine.values()
    steps = {s["id"]: s for s in wf["steps"]}
    for sid in ("s01a_get_products_by_skus", "s01b_get_product_variant", "s01c_get_product_images",
                "s02a_get_product_description"):
        fe = steps[sid]["for_each"]
        assert fe["over"] == "${s00c_product_ref.rows_derived.0.lookup}", sid
        assert fe["actor_from"] == "${" + fe["as"] + ".monitor_email}", sid
        # fail (not continue): a failed read must stop the run, never leave an empty item read as "not found"
        assert fe["max_items"] == 1 and fe["on_item_error"] == "fail", sid
    case = steps["s03a_detect"]["degrade_when_skipped"]["cases"][0]
    assert "chưa có Monitor" in case["reason"] and "not s00c_product_ref.rows_derived.0.has_monitor" in case["when"]


def test_two_evidence_images_as_the_sheet_says_the_cms_one_only_when_the_product_was_found(tmp_path):
    """#2438: sheet 4.2 attaches the web product info, 4.4 the CMS image config. Both travel to W1-02 as
    evidence_files; a product that was not found has no CMS data to show, so only the web image goes."""
    _code, _failed, engine = _run_golden(tmp_path)
    cases = list(_cases())
    files = {}
    for cid, run in zip(cases, engine.runs.values()):
        out = run["outputs"].get("s03d_evidence_files")
        if out:
            files[cid] = [f["filename"].split("-")[1] for f in out["rows_derived"]["records"][0]["files"]]
    assert files["inc023_data_ok_link"] == ["web", "page", "cms"]
    assert files["inc023_web_image_missing"] == ["web", "page", "cms"]
    assert files["inc023_unresolved_unknown_sku"] == ["web"]
    # no media, no Monitor and a read error (degraded, nothing concluded) produce no evidence image
    assert set(files) == {c for c in cases if c not in NO_MEDIA and "read_error" not in c and "no_monitor" not in c}
    # #3105: the AI not confirming the error is a conclusion (Bước 8) and its page shot is attached
    assert files["inc023_ui_unclear_goes_to_step_8"] == ["web", "page", "cms"]
    # #3113 (FADS-53672): a ticket with only a page link names no product — no product table, the page shot only
    assert files["inc023_homepage_ui_unclear_goes_to_step_8"] == ["page"]


def test_the_product_table_image_is_made_only_when_there_is_product_data_to_show():
    """#3113 (FADS-53672, link /gio-hang): the table read «ticket chưa ghi sản phẩm / Không / Chưa kiểm» and AMS
    took it for «product not found». It is made when the product was read, or when «not found» IS the
    conclusion (product_unresolved: the table is the evidence)."""
    guard = _steps(load_pack(PACK_ID))["s03d_evidence_web"]["guard"]
    assert guard.endswith(" and (s02b_facts.rows_derived.0.found == 'yes'"
                          " or s03a_detect.decisions.0.check_id == 'product_unresolved')")


def test_a_refused_company_sign_in_ends_degraded_and_never_becomes_product_unresolved(tmp_path, monkeypatch):
    """#2053 (real runs 16:48 and 16:57, `sso_relogin`): the soft read of getProductVariant turns the
    gateway's 403 `token exchange failed` into `tool_error`, and the facts used to read that as "product
    not found" => product_unresolved => hand-over to WF-W1-02 (a wrong, silent conclusion, G0 inv. 4).
    Now the run ends `degraded` with a sentence that names the cause and the way out, concludes nothing
    and hands nothing over. A real 404 (unknown product) is not touched: see the product_unresolved cases."""
    from services.runtime.tools.mcp_client_hub import McpCallError
    from services.tests import _golden_fake_engine as fake

    real_run = fake.GoldenMocks.run

    def refused(self, server, tool, arguments, **kw):
        if (server, tool) == ("ict-product-read", "getProductVariant"):
            raise McpCallError("cổng từ chối phiên đăng nhập", reason="sso_relogin")
        return real_run(self, server, tool, arguments, **kw)

    monkeypatch.setattr(fake.GoldenMocks, "run", refused)
    head, *cases = _lines(f"{WF}.jsonl")
    case = copy.deepcopy(next(c for c in cases if c["id"] == "inc023_data_ok_link"))
    one = tmp_path / "one.jsonl"
    one.write_text("".join(json.dumps(x, ensure_ascii=False) + "\n" for x in (head, case)), encoding="utf-8")
    _code, _scores, engine = run_golden(one, tmp_path / "run", compile_workflows(
        load_pack(PACK_ID), TENANT), tenant=TENANT)
    (run,) = engine.runs.values()
    done = {s["step_id"]: s["status"] for s in run["steps"]}
    assert run["status"] == "degraded", run["status"]
    assert "đăng nhập lại" in run["error"] and case["trigger"]["inputs"]["product_ref"] in run["error"]
    assert " · " not in run["error"]  # ONE reason
    assert done["s01b_get_product_variant"] in ("succeeded", "degraded")  # the read degraded, the run did not fail
    for skipped in ("s03a_detect", "s03b_conclusion",
                    "s03c_ticket_text", "s03d_evidence_web", "s03d_evidence_cms", "s03d_evidence_files", "s03e_handoff"):
        assert done[skipped] == "skipped", skipped
    assert run["approvals"] == []


def test_every_read_error_of_the_variant_read_blocks_the_conclusion_http_included():
    """#2447 (FADS-52532): the hub reports a 404, a 5xx and an expired session alike as tool_error `http`. Letting
    `http` through made an unreadable page the conclusion product_unresolved, commented to the requester. Every
    tool_error blocks (the run is degraded with the reason); product_unresolved needs a read that SUCCEEDED."""
    facts = _steps(load_pack(PACK_ID))["s02b_facts"]["params"]["derivations"]
    expr = next(d["expr"] for d in facts if d["as"] == "lookup_blocked")
    assert expr == "cell_text(col['variant_error']) != ''"
    detect = _steps(load_pack(PACK_ID))["s03a_detect"]
    assert "lookup_blocked" in detect["guard"]
    assert detect["degrade_when_skipped"]["unless"] == "not " + HAS_MEDIA
    # the read runs as the person who runs the workflow (or the system account of a scanner run): say that
    for text in (detect["degrade_when_skipped"]["reason"], detect["degrade_when_skipped"]["cases"][1]["reason"]):
        assert "Monitor" in text and "người chạy lượt này" not in text


@pytest.mark.parametrize(("server", "tool", "reason"), [
    ("ict-product-search", "getProductsBySkus", "policy"), ("ict-product-read", "getProductImages", "policy"),
    ("ict-product-read", "getProductDescription", "policy"),
    # a scanner (system account) run has no SSO session: the hub refuses with `auth` before the call
    ("ict-product-search", "getProductsBySkus", "auth")])
def test_a_failed_read_fails_the_run_and_never_becomes_a_conclusion(tmp_path, monkeypatch, server, tool, reason):
    """Independent review of #2422: with `on_item_error: continue` a failed read left an empty item and the
    facts turned it into product_unresolved / web_image_missing / cms_not_published, which W1-02 relays.
    The reads now fail the run (nothing is concluded, nothing is handed over)."""
    from services.runtime.tools.mcp_client_hub import McpCallError
    from services.tests import _golden_fake_engine as fake

    real_run = fake.GoldenMocks.run

    def broken(self, srv, tl, arguments, **kw):
        if (srv, tl) == (server, tool):
            raise McpCallError("lỗi hệ thống", reason=reason)
        return real_run(self, srv, tl, arguments, **kw)

    monkeypatch.setattr(fake.GoldenMocks, "run", broken)
    head, *cases = _lines(f"{WF}.jsonl")
    wanted = "inc023_data_ok_sku" if tool == "getProductsBySkus" else "inc023_data_ok_link"
    case = copy.deepcopy(next(c for c in cases if c["id"] == wanted))
    one = tmp_path / "one.jsonl"
    one.write_text("".join(json.dumps(x, ensure_ascii=False) + "\n" for x in (head, case)), encoding="utf-8")
    _code, _scores, engine = run_golden(one, tmp_path / "run", compile_workflows(
        load_pack(PACK_ID), TENANT), tenant=TENANT)
    (run,) = engine.runs.values()
    done = {x["step_id"]: x["status"] for x in run["steps"]}
    assert run["status"] == "failed", (run["status"], run["error"])
    assert done.get("s03e_handoff", "skipped") in ("skipped", "pending") and "s03a_detect" not in {
        k for k, v in done.items() if v == "succeeded"}


def test_the_evidence_image_does_not_claim_what_was_not_read():
    """Review: for an unresolved product the web / CMS reads never ran, so the image says «Chưa kiểm», not
    «Không» / «Chưa có hoặc chưa publish»."""
    steps = _steps(load_pack(PACK_ID))["s03c_ticket_text"]["params"]["derivations"]
    for name in ("web_text", "cms_text"):
        expr = next(d["expr"] for d in steps if d["as"] == name)
        assert expr.startswith("'Chưa kiểm' if col['found'] != 'yes'"), name


# ── product_ref is read from the ticket (spec AD-21) ──────────────────────────────────────────
# FADS-52248, description as Jira returns it (wiki table of the ticket template).
TICKET_DESCRIPTION = (
    "||*Tên/mã sản phẩm*|https://fptshop.com.vn/may-tinh-xach-tay/macbook-pro-14-2023-m3-pro-11-cpu-14-gpu-36gb-512gb|\n"
    "||*Mô tả*|Trang sản phẩm hiển thị lệch padding.|\n||*Người báo*|AI TEST|")


def _product_ref_values(output: dict) -> list[str]:
    from services.runtime.intent import slot_derive_spec as spec
    declared = next(i for i in _declared_inputs() if i["name"] == "product_ref")["x-agentos-derive"]
    (step,) = spec.parse(declared).slot_steps  # {slot.issue_key} => the second pass (R-21)
    return spec.step_values(step, output)


def _declared_inputs() -> list[dict]:
    wf = next(w for w in load_pack(PACK_ID)["workflows"] if w["id"] == WF)
    return wf["definition"]["inputs"]


def test_the_chat_reads_product_ref_from_the_ticket_row_instead_of_asking():
    """#2053 (chat form «Tên/mã sản phẩm» asked although FADS-52248 carries it): issue_key, project_key
    and issue_type were derived from the ticket, product_ref was not. The ticket template's row
    «Tên/mã sản phẩm» is read by the same jira-requester-read read the workflow uses (INC-21.1 precedent)."""
    link = "https://fptshop.com.vn/may-tinh-xach-tay/macbook-pro-14-2023-m3-pro-11-cpu-14-gpu-36gb-512gb"
    assert _product_ref_values({"summary": "[AI TEST] INC-02.3", "description": TICKET_DESCRIPTION}) == [link]
    # a SKU or a name in the same row is read as written (the workflow decides what it can resolve)
    assert _product_ref_values({"summary": "x", "description": "||*Tên/mã sản phẩm*|00930909|\n"}) == ["00930909"]
    assert _product_ref_values({"summary": "x", "description": "||*Tên/mã  sản phẩm*|iPhone 18 Pro 256GB|"}) == [
        "iPhone 18 Pro 256GB"]


def test_the_label_is_read_through_the_jira_markup_variants_of_the_ticket_templates():
    """#2107 (INC-21.1): the FADS h3 template renders the label as `|h3. +_*label*_+|value|` and others as
    `||_label_|value|`; the label's markup must not hide the row (else the chat asks again)."""
    sku = "00930909"
    for row in (f"||*Tên/mã sản phẩm*|{sku}|", f"||_Tên/mã sản phẩm_|{sku}|",
                f"|h3. +_*Tên/mã sản phẩm*_+|{sku}|", f"|h3. _*Tên/mã sản phẩm*_|{sku}|",
                f"||*Tên/mã  sản phẩm* |  {sku}  |", f"||*TÊN/MÃ SẢN PHẨM*|{sku}|"):
        assert _product_ref_values({"summary": "", "description": row + "\n||*Mô tả*|x|"}) == [sku], row
    # a label glued to a longer word is not the label
    assert _product_ref_values({"description": f"||*XTên/mã sản phẩm*|{sku}|"}) == []
    # «label: value» without a table cell is not read: the chat asks (documented limit)
    assert _product_ref_values({"description": f"Tên/mã sản phẩm: {sku}"}) == []


def test_the_chat_asks_when_the_ticket_has_no_row_or_two_different_ones():
    """No row, an empty row, or two different values => not one value => the platform asks (never guesses)."""
    assert _product_ref_values({"summary": "lỗi padding", "description": "||*Mô tả*|lỗi|"}) == []
    assert _product_ref_values({"summary": "", "description": "||*Tên/mã sản phẩm*| |"}) == []
    two = "||*Tên/mã sản phẩm*|00930909|\n||*Tên/mã sản phẩm*|00930911|"
    assert len(_product_ref_values({"description": two})) == 2


def test_product_ref_is_chat_required_only_and_the_derive_reads_only_the_ticket_through_the_workflows_own_server():
    """required stays true (s00c reads ${product_ref}); the read is the one the workflow already makes
    (jira-requester-read.jira_get_issue as the requester) and takes only summary + description."""
    item = next(i for i in _declared_inputs() if i["name"] == "product_ref")
    # not required for the engine (a handoff may leave it blank: s00c then concludes product_unresolved), but
    # the chat still asks when nothing is read (as INC-21.1 shop_code)
    assert item["required"] is False and item["x-agentos-chat-required"] is True
    # the Jira-auto path (W1-01 hands over with the ticket key only): the target opts in to the handoff derive
    from services.runtime.intent.run_input_derive import opted_in
    assert "product_ref" in opted_in(_declared_inputs())
    (step,) = item["x-agentos-derive"]["from_tool"]
    assert (step["server"], step["tool"]) == ("jira-requester-read", "jira_get_issue")
    assert step["take"] == ["/summary", "/description"] and step["args"] == {"issue_key": "{slot.issue_key}"}
    assert _steps(load_pack(PACK_ID))["s00a_jira_get_issue"]["skill_ref"]["skill_id"] == (
        "mcp_jira_requester_read_jira_get_issue")  # same server + tool as the workflow's own ticket read


# ── the Jira auto flow (spec AD-22, #2053): W1-01 recognises the ticket and may hand it over ──────
def _w1_pack() -> dict:
    return load_pack("ams-w1-ticket-coordination")


def _w1_dispatch() -> dict:
    wf = next(w for w in _w1_pack()["workflows"] if w["id"] == "wf_ams_w1_01")
    return next(s for s in wf["definition"]["steps"] if s["id"] == "s07c_action")["params"]


def test_the_dispatcher_may_hand_over_to_this_workflow_and_it_accepts_what_the_dispatcher_passes():
    """W1-01 refused the hand-over (`HandoffTargetNotAllowed`, run_7e6f7815177f49a3) because the target was
    not in `allowed_targets`. The contract now holds in both directions: allowed, every key the dispatcher
    passes is a declared input (else `refused at run time`), and no input is required that it does not pass."""
    dispatch = _w1_dispatch()
    assert WF in dispatch["allowed_targets"]
    me = next(w for w in load_pack(PACK_ID)["workflows"] if w["id"] == WF)
    declared = {i["name"]: i for i in me["definition"]["inputs"]}
    passed = set(dispatch["handoff_inputs"])
    assert passed <= set(declared), sorted(passed - set(declared))
    required = {n for n, i in declared.items() if i.get("required")}
    assert required <= passed, sorted(required - passed)
    assert me["status"] == "published"


def test_the_dispatcher_is_not_widened_for_this_workflow():
    """AD-22: `product_ref` is NOT added to the dispatcher's hand-over (that would force one more input on the
    50 other published workflows); this workflow reads it from the ticket on hand-over (on_handoff)."""
    assert "product_ref" not in _w1_dispatch()["handoff_inputs"]
    assert len(_w1_dispatch()["allowed_targets"]) == len(set(_w1_dispatch()["allowed_targets"]))


FADS_TEXT = ("[AI TEST] Web/App FPTShop lỗi giao diện/thao tác – Lỗi UI thuần (padding, title, layout) "
             "Trang sản phẩm trên web FPTShop hiển thị lệch padding, title bị cắt và layout vỡ so với thiết kế.")


def _route(text: str) -> str:
    from services.tests.test_s1_w1_pack import _table, _w1_01_route
    return _w1_01_route(text, _table(_w1_pack(), "ams_use_case_keywords"))


def test_the_ticket_text_routes_to_this_use_case_and_only_for_the_fads_project():
    """The sheet keywords (lỗi UI / padding / layout / title / hình ảnh sản phẩm) had no rows, so W1-01 could
    not pick the use case from a ticket text. `_w1_01_route` runs the pack's own scoring (FADS-1)."""
    assert _route(FADS_TEXT) == "INC-02.3"
    assert _route("lệch padding trên trang sản phẩm") == "INC-02.3"
    assert _route("Lỗi UI ở trang chi tiết") == "INC-02.3"
    # `layout` and `title` are generic words: alone they route nowhere (no use case is chosen)
    assert _route("tiêu đề title") == ""
    assert _route("lỗi layout trang chủ") == ""  # #2321: was «lỗi layout giỏ hàng»; «giỏ hàng» now scores INC-02.1 (AD-14, 0.25)
    assert _route("layout và padding bị lệch") == "INC-02.3"
    # AD-26 (#2389): pure UI keywords (font, cỡ chữ, căn lề, vỡ giao diện, màu nền) route to INC-02.3
    assert _route("Lỗi font chữ và cỡ chữ trên trang sản phẩm") == "INC-02.3"
    assert _route("Vỡ giao diện trang chi tiết sản phẩm") == "INC-02.3"
    assert _route("Căn lề bị lệch, sai màu nền nút trên web") == "INC-02.3"
    assert _route("hình ảnh sản phẩm bị lỗi trên web") == "INC-02.3"


def test_neighbour_use_case_texts_do_not_route_here():
    """The shared template prefix «Web/App FPTShop lỗi giao diện/thao tác» of INC-02.1 / 02.2, the SR-23.x FADS
    texts and other projects must not land on INC-02.3 through the new rows."""
    assert _route("Web/App FPTShop lỗi giao diện/thao tác – Giỏ hàng/ thanh toán (Sai số tiền màn hình thanh toán)") != "INC-02.3"
    assert _route("Web/App FPTShop lỗi giao diện/thao tác – Detail sản phẩm (Thiếu thông tin sản phẩm)") != "INC-02.3"
    assert _route("kiểm tra đơn hàng giúp em, log thao tác của đơn") != "INC-02.3"
    # INC-02.1 / 02.2 style tickets that merely mention a generic word (no rows of their own yet)
    assert _route("Web/App FPTShop lỗi giao diện/thao tác – Giỏ hàng, layout bị vỡ") != "INC-02.3"
    assert _route("Web/App FPTShop lỗi giao diện/thao tác – Detail sản phẩm, title sai") != "INC-02.3"
    # AD-26 (#2389): «thông số» never scores on INC-02.3 even alongside «hình ảnh sản phẩm» or UI words
    assert _route("Sai thông số hình ảnh sản phẩm") == "INC-02.2"
    rows = [r for r in _w1_pack()["tables"] if r["name"] == "ams_use_case_keywords"][0]["rows"]
    mine = [r for r in rows if r["use_case"] == "INC-02.3"]
    assert len(mine) == 14 and {r["project"] for r in mine} == {"FADS"}  # #2764: + «sai giao diện / kích thước»; #2803: + 7 UI rows
    assert sum(r["weight"] for r in mine) == 12.75  # a full template title scores far above any neighbour (#2764: +1, #2803: +7)
    assert all("(?i)th[ôo]ng\\ s[ốo]" in (r.get("none_of") or []) for r in mine)

def _s00c(ref: str, desc: str) -> dict:
    """Run the workflow's own ``s00c_product_ref`` derivations on one row (the pack's real expressions)."""
    import asyncio

    import pandas as pd

    from services.runtime.operations import derive_column
    from services.runtime.operations.base import OpContext
    from services.runtime.specs.expr_engine import ExprEngine

    step = _steps(load_pack(PACK_ID))["s00c_product_ref"]
    out = asyncio.run(derive_column.execute(step["params"], pd.DataFrame([{"ref": ref, "desc": desc, "monitor_email": "monitor.mau023@mock.example"}]),
                                            OpContext(expr=ExprEngine())))
    return out.iloc[0].to_dict()


_URL = "https://fptshop.com.vn/may-tinh-xach-tay/macbook-pro-14-2023-m3-pro-11-cpu-14-gpu-36gb-512gb"


def test_the_workflow_reads_the_ref_from_its_own_ticket_read_when_the_hand_over_carries_none():
    """Real CI run (FADS-52364, 20/11): W1-01 handed over with no product_ref; the hand-over derive read Jira as
    the system identity, found nothing, and (product_ref being optional) the run concluded `product_unresolved`
    for a ticket that names the product. s00c now falls back to the description the workflow already reads."""
    desc = f"||*Tên/mã sản phẩm*|{_URL}|\n||*Mô tả*|lệch padding"
    got = _s00c("", desc)
    assert got["ref_text"] == _URL and got["resolvable"] is True and got["slug"].startswith("may-tinh-xach-tay/")
    assert _s00c("00930909", desc)["ref_text"] == "00930909"  # an explicit value (chat / hand-over) wins
    assert _s00c("", "||*Tên/mã sản phẩm*|00930909|")["sku"] == "00930909"
    blank = _s00c("", "||*Mô tả*|lệch padding")  # the ticket names no product: still unresolved, loudly
    assert blank["ref_text"] == "" and blank["resolvable"] is False



def test_the_ticket_stays_open_for_data_ok_and_product_unresolved_and_moves_on_for_the_two_data_faults():
    """B 2026-11-25: the table column `confirmed` is handed to WF-W1-02's own handoff-only input `confirmed`
    (a PATH in handoff_inputs, never an expression): false => WF-W1-02 does not move the ticket to «1. Confirm»
    (data_ok, product_unresolved), true => it does (cms_not_published, web_image_missing). WF-W1-02 is untouched."""
    pack = load_pack(PACK_ID)
    table = next(t for t in pack["tables"] if t["name"] == "ams_w4_inc_02_3_conclusions")
    assert {r["conclusion"]: r["confirmed"] for r in table["rows"]} == {
        "data_ok": False, "ui_not_seen": False, "ui_page_error": True, "product_unresolved": False, "cms_not_published": True,
        "web_image_missing": True}
    sent = _steps(pack)["s03e_handoff"]["params"]["handoff_inputs"]
    assert sent["confirmed"] == "${s03b_conclusion.rows_mapped.0.confirmed}"
    w1_02 = next(w for w in load_pack("ams-w1-ticket-coordination")["workflows"] if w["id"] == "wf_ams_w1_02")
    confirmed = next(i for i in w1_02["definition"]["inputs"] if i["name"] == "confirmed")
    assert confirmed["handoff_only"] is True and confirmed["type"] == "boolean"


def test_4_2_the_ai_not_confirming_the_error_is_step_8_not_a_halt():
    """#3105 (sheet INC-02.3 4.2, AMS 08/12): 4.2 has two branches — the error is seen as described ⇒ 4.3,
    otherwise ⇒ Bước 8. An AI «unclear» is «not confirmed», never a halted run (FADS-53609)."""
    steps = _steps(load_pack(PACK_ID))
    rules = {r["id"]: r for r in steps["s03a_detect"]["params"]["rules"]}
    assert rules["ui_not_seen"]["conditions"] == [{"column": "ui_found", "op": "in", "value": ["no", "unclear"]}]
    for rid in ("product_unresolved", "web_image_missing", "cms_not_published", "data_ok"):
        assert {"column": "ui_found", "op": "!=", "value": "unclear"} in rules[rid]["conditions"], rid
    assert not any("unclear" in c["when"] for c in steps["s03a_detect"]["degrade_when_skipped"]["cases"])
