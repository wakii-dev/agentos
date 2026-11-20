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
from services.tests._golden_fake_engine import compile_workflows, run_golden

GOLDEN = Path(__file__).parent / "fixtures" / "workflow_golden"
PACK_ID = "ams-w4-channel-integration-check"
WF = "wf_ams_inc_02_3"
TENANT = "fptshop"
HAS_MEDIA = "s00b_media_check.rows_derived.0.has_media"
NO_MEDIA = ("inc023_no_attachments_asks_for_media", "inc023_only_pdf_and_xlsx_asks_for_media",
            "inc023_lookalike_names_ask_for_media")
CONCLUSIONS = {"product_unresolved", "web_image_missing", "cms_not_published", "data_ok"}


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
        {"id": str(i), "filename": n, "mime_type": "application/octet-stream", "size": 1}
        for i, n in enumerate(filenames)]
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
        assert set(config["mock_servers"]) == {"ict-product-read", "ict-product-search",
                                               "jira-requester-read"}
    cases = _cases()
    assert len(cases) == 17 and len(_lines(f"{WF}_broken.jsonl")) == 2
    seen = {c["expect"]["decisions"]["outputs.s03a_detect.decisions"][0]["check_id"]
            for c in cases.values() if "outputs.s03a_detect.decisions" in c["expect"]["decisions"]}
    assert seen == CONCLUSIONS
    assert {c["kind"] for c in cases.values()} == CONCLUSIONS | {"no_media"}


def test_every_case_seeds_a_ticket_of_its_own_with_or_without_media():
    import re

    media = re.compile(r"(?i)\.(jpe?g|png|heic|webp|mp4|mov)$")
    for cid, case in _cases().items():
        (record,) = case["mock"]["records"]["jira-requester-read"]
        assert record["key"] == case["trigger"]["inputs"]["issue_key"], cid
        names = [a["filename"] for a in record["outputs"]["jira_get_issue"]["attachments"]]
        assert any(media.search(n) for n in names) is (cid not in NO_MEDIA), (cid, names)


def test_only_the_data_ok_conclusion_replies_to_the_requester():
    """AD-7: the three problems go to WF-W1-02 (AMS chooses the PL), only data_ok to WF-W1-04."""
    for cid, case in _cases().items():
        d = case["expect"]["decisions"]
        check = (d.get("outputs.s03a_detect.decisions") or [{}])[0].get("check_id")
        if check == "data_ok":
            assert d["outputs.s03c_handoff.target_workflow"] == "wf_ams_w1_04", cid
            assert d["outputs.s03b_handoff"] == {"$present": False}, cid
        elif check:
            assert d["outputs.s03b_handoff.target_workflow"] == "wf_ams_w1_02", cid
            assert d["outputs.s03c_handoff"] == {"$present": False}, cid
        else:
            assert d["steps.s03b_handoff.status"] == d["steps.s03c_handoff.status"] == "skipped", cid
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
    assert steps["s03b_handoff"] == "skipped" or media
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
    assert all(done[s] == "skipped" for s in done if s[:3] in ("s01", "s02", "s03"))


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
    assert used == {"jira-requester-read", "ict-product-search", "ict-product-read"}
    assert {servers[k]["token_strategy"] for k in used} == {"runner_pat", "user"}
    assert {servers[k]["transport"] for k in used} == {"aegis"}
    assert servers["ict-product-read"]["allow_tools"] == [
        "getProductDescription", "getProductImages", "getProductVariant"]
    assert servers["ict-product-search"]["allow_tools"] == ["getProductsBySkus"]
    assert all(servers[k]["delegation_level"] == "L0" for k in used)
    # the planned mocks of INC-02.1 / INC-02.2 stay in the pack but this workflow no longer calls them
    assert "fptshop-web" in servers and "cms" in servers and not {"fptshop-web", "cms"} & used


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
        if wf["id"] == WF:
            continue
        text = json.dumps(wf["definition"]["steps"])
        assert "ict-product" not in text and "ict_product" not in text, wf["id"]
    steps_02_1 = json.dumps(next(w for w in pack["workflows"] if w["id"] == "wf_ams_inc_02_1"))
    assert "mcp_fptshop_web_get_product_page" in steps_02_1


# ── the guards (R-5, R-7) and red-on-revert ───────────────────────────────────────────────────


def test_the_guard_chain():
    s = _steps(load_pack(PACK_ID))
    assert s["s00b_media_check"]["depends_on"] == ["s00a_jira_get_issue"]
    assert s["s01a_get_products_by_skus"]["guard"] == (
        f"{HAS_MEDIA} and s00c_product_ref.rows_derived.0.need_lookup")
    assert s["s01c_get_product_images"]["guard"] == s["s02a_get_product_description"]["guard"] == (
        "s01b_get_product_variant.code and s01b_get_product_variant.slug")
    assert s["s02b_facts"]["guard"] == HAS_MEDIA
    # s03a also waits for a readable page: a refused company sign-in must not read as "product not found"
    assert s["s03a_detect"]["guard"] == f"{HAS_MEDIA} and not s02b_facts.rows_derived.0.lookup_blocked"
    # a skipped s03a has no check_id: the hand-off to W1-02 must still wait for a real conclusion
    assert s["s03b_handoff"]["guard"] == (
        "s03a_detect.decisions.0.check_id and s03a_detect.decisions.0.check_id != 'data_ok'")
    assert s["s03c_handoff"]["guard"] == "s03a_detect.decisions.0.check_id == 'data_ok'"
    case = s["s02b_facts"]["degrade_when_skipped"]["cases"][0]
    assert case["when"] == f"not {HAS_MEDIA}" and "${product_ref}" in case["reason"]


def _expr(steps: dict, step: str, name: str) -> dict:
    return next(d for d in steps[step]["params"]["derivations"] if d["as"] == name)


def _no_facts_guard(steps):
    steps["s02b_facts"].pop("guard")


def _handoff_ignores_a_skipped_conclusion(steps):
    steps["s03b_handoff"]["guard"] = "s03a_detect.decisions.0.check_id != 'data_ok'"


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


def _no_s03c_guard(steps):
    steps["s03c_handoff"].pop("guard")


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
    (_unresolved_goes_on, {"inc023_unresolved_unknown_sku", "inc023_unresolved_unknown_link",
                           "inc023_unresolved_name_only", "inc023_unresolved_category_link"}),
    (_link_host_not_anchored, {"inc023_unresolved_foreign_host"}),
    (_no_s03c_guard, {"inc023_web_image_missing", "inc023_cms_not_published",
                      "inc023_unresolved_unknown_sku"}),
    (_no_lookup_guard, {"inc023_data_ok_link", "inc023_data_ok_link_with_sku_and_slash"}),
])
def test_the_golden_is_red_when_a_piece_is_reverted(tmp_path, mutate, red):
    # the CI gate is decision_strict >= 0.9 (R-6): one red case alone does not exit 1, so the
    # test names the cases that must turn red instead of the exit code
    _code, failed, _engine = _run_golden(tmp_path, mutate)
    assert red <= failed, failed


def test_the_data_ok_handoff_gives_wf_w1_04_a_result_and_a_cause():
    """#2053 (real run run_a8ed2c47eb834c55): WF-W1-04 composes the requester reply ONLY from `result` +
    `cause` (blank => no reply, run stops and says so). The hand-over used to send `issue_key` alone, so every
    data_ok run ended in that stop. Both texts are the spec's own reason (R-5 / AD-7), plain words for the
    requester: no internal Jira status name, no step number, no template, and every key sent is a real input
    of the target."""
    handoff = _steps(load_pack(PACK_ID))["s03c_handoff"]["params"]
    sent = handoff["handoff_inputs"]
    target = next(w for w in load_pack("ams-w1-ticket-coordination")["workflows"]
                  if w["id"] == handoff["target_workflow"])
    assert set(sent) <= {i["name"] for i in target["definition"]["inputs"]}
    assert sent["issue_key"] == "${issue_key}"
    for key in ("result", "cause"):
        text = sent[key]
        assert text.strip() and "${" not in text and "Bước" not in text and "Confirm" not in text, key
    assert "dữ liệu" in sent["result"] and "không thấy lỗi" in sent["result"]
    assert "ảnh trong ticket" in sent["cause"]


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
    _code, _scores, engine = fake.run_golden(one, tmp_path / "run", compile_workflows(
        load_pack(PACK_ID), TENANT), tenant=TENANT)
    (run,) = engine.runs.values()
    done = {s["step_id"]: s["status"] for s in run["steps"]}
    assert run["status"] == "degraded", run["status"]
    assert "đăng nhập lại" in run["error"] and case["trigger"]["inputs"]["product_ref"] in run["error"]
    assert " · " not in run["error"]  # ONE reason
    assert done["s01b_get_product_variant"] == "succeeded"  # the soft read degraded, the run did not fail
    for skipped in ("s01c_get_product_images", "s02a_get_product_description", "s03a_detect",
                    "s03b_handoff", "s03c_handoff"):
        assert done[skipped] == "skipped", skipped
    assert run["approvals"] == []


def test_the_lookup_blocked_flag_covers_only_the_two_sign_in_reasons():
    """The flag keeps a 404 / unknown product as product_unresolved: only `sso_relogin` and
    `sso_required` (mcp_requester_identity.SIGN_IN_REASONS) block the conclusion."""
    from services.runtime.tools.mcp_requester_identity import SIGN_IN_REASONS
    facts = _steps(load_pack(PACK_ID))["s02b_facts"]["params"]["derivations"]
    expr = next(d["expr"] for d in facts if d["as"] == "lookup_blocked")
    assert all(f"'{reason}'" in expr for reason in SIGN_IN_REASONS)
    assert expr.count("==") == len(SIGN_IN_REASONS)
    detect = _steps(load_pack(PACK_ID))["s03a_detect"]
    assert "lookup_blocked" in detect["guard"]
    assert detect["degrade_when_skipped"]["unless"] == "not " + HAS_MEDIA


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


def test_product_ref_stays_required_and_the_derive_reads_only_the_ticket_through_the_workflows_own_server():
    """required stays true (s00c reads ${product_ref}); the read is the one the workflow already makes
    (jira-requester-read.jira_get_issue as the requester) and takes only summary + description."""
    item = next(i for i in _declared_inputs() if i["name"] == "product_ref")
    assert item["required"] is True
    # the Jira-auto path (W1-01 hands over with the ticket key only): the target opts in to the handoff derive
    from services.runtime.intent.run_input_derive import opted_in
    assert "product_ref" in opted_in(_declared_inputs())
    (step,) = item["x-agentos-derive"]["from_tool"]
    assert (step["server"], step["tool"]) == ("jira-requester-read", "jira_get_issue")
    assert step["take"] == ["/summary", "/description"] and step["args"] == {"issue_key": "{slot.issue_key}"}
    assert _steps(load_pack(PACK_ID))["s00a_jira_get_issue"]["skill_ref"]["skill_id"] == (
        "mcp_jira_requester_read_jira_get_issue")  # same server + tool as the workflow's own ticket read
