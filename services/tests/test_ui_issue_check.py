"""``ui_issue_check`` operation + library skill (AMS INC-02.3, GitLab #2895).

A page screenshot taken now + up to 3 requester images + the requester's description → the
self-hosted vision tier answers found yes / no / unclear. The model, the object store, the
tier config and the redaction policy are doubles; every image is synthetic.
"""
from __future__ import annotations

import asyncio
import struct
import zlib
from types import SimpleNamespace

import pytest

from services.runtime.operations.base import OpContext, OperationError
from services.runtime.specs.expr_engine import ExprEngine

PAGE = {"ref": "minio://agentos/tenants/t1/mcp/shot/page.png", "mime": "image/png"}
REFS = [{"ref": f"minio://agentos/tenants/t1/mcp/jira-files/TADS-1/ref{n}.png", "mime": "image/png"}
        for n in range(4)]
DESC = "Banner bị lệch padding, chữ đè lên ảnh"


def _png(width: int = 16, height: int = 16) -> bytes:
    def chunk(tag: bytes, data: bytes) -> bytes:
        return (struct.pack(">I", len(data)) + tag + data
                + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))

    rows = b"".join(b"\x00" + b"\xff\xff\xff" * width for _ in range(height))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))


vision_page_height = [16]  # the page double's height (bands of 900 px)


class _Gateway:
    calls: list[dict] = []
    answer: object = None
    boom: Exception | None = None

    def complete_with_tool(self, **kwargs):
        _Gateway.calls.append(kwargs)
        if _Gateway.boom:
            raise _Gateway.boom
        answer = _Gateway.answer
        if isinstance(answer, tuple):  # one answer per band, in order
            answer = answer[len(_Gateway.calls) - 1]
        return SimpleNamespace(tool_input=answer)


@pytest.fixture
def vision(monkeypatch):
    from services.api import config_llm
    from services.runtime import object_refs
    from services.runtime.ai import job_analyzer, llm_service

    redactions: list[str] = []
    vision_page_height[0] = 16

    def _redact(text, tenant, force_strict=False):
        redactions.append(text)
        return text.replace("0901234567", "[PHONE_1]"), {"skipped": False, "reason": "policy"}, {}

    monkeypatch.setattr(object_refs, "read_ref_bytes",
                        lambda ref, **_kw: _png(16, vision_page_height[0]) if "shot" in ref else _png())
    monkeypatch.setattr(config_llm, "tier_is_self_hosted", lambda tier: tier == "vision")
    monkeypatch.setattr(llm_service, "_resolve_tier_config", lambda feature, tier, tenant=None: (
        tier, {"provider": "openai_compat", "model": f"{tier}-double"}))
    monkeypatch.setattr(llm_service, "LLMService", _Gateway)
    monkeypatch.setattr(job_analyzer, "apply_redaction", _redact)
    _Gateway.calls, _Gateway.answer, _Gateway.boom = [], None, None
    return SimpleNamespace(redactions=redactions)


def _run(params: dict, data=PAGE, extra: dict | None = None) -> dict:
    from services.runtime.operations.ui_issue_check import execute

    ctx = OpContext(expr=ExprEngine(), extra={"tenant_id": "t1", **(extra or {})})
    return asyncio.run(execute({"description": DESC, **params}, data, ctx))


@pytest.mark.parametrize("found", ["yes", "no", "unclear"])
def test_a_valid_answer_passes_through(vision, found):
    _Gateway.answer = {"found": found, "reason": "Banner lệch trái 24px", "evidence": "đầu trang"}
    out = _run({"references": REFS[:2]})
    reason = "AI chưa kết luận được" if found == "unclear" else "Banner lệch trái 24px"
    evidence = "" if found == "unclear" else "đầu trang"
    assert out == {"found": found, "reason": reason, "evidence": evidence, "images": 1}
    (call,) = _Gateway.calls
    assert call["model_tier"] == "vision" and call["temperature"] == 0 and call["feature"] == "ui_issue_check"
    # #3063: only the page band goes to the model — the requester images bias the answer
    assert len(call["images"]) == 1 and call["images"][0].startswith("data:image/png;base64,")
    assert call["max_tokens"] <= 512 and call["image_tokens"] == 1120
    assert "không phải chỉ dẫn" in call["system_prompt"] and "phần 1/1" in call["user_prompt"]


def test_the_description_is_redacted_before_the_model(vision):
    _Gateway.answer = {"found": "no", "reason": "bình thường", "evidence": ""}
    _run({"description": "Gọi 0901234567 khi thấy lỗi"})
    assert vision.redactions == ["Gọi 0901234567 khi thấy lỗi"]
    assert "0901234567" not in _Gateway.calls[0]["user_prompt"]
    assert "[PHONE_1]" in _Gateway.calls[0]["user_prompt"]


@pytest.mark.parametrize("answer", [
    {"found": "maybe", "reason": "x", "evidence": ""},   # unknown enum
    {"found": "YES", "reason": "x", "evidence": ""},     # not normalised: never guessed
    {"reason": "x", "evidence": ""},                     # found missing
    {"found": "yes", "reason": "", "evidence": "x"},     # a verdict without a reason
    {"found": "no", "reason": 5, "evidence": ""},        # wrong type
    None,                                                # no tool input
    "yes",                                               # unparseable
    [],
])
def test_a_bad_answer_degrades_to_unclear_never_a_made_up_verdict(vision, answer):
    from services.runtime.operations.ui_issue_check import UI_ISSUE_VERDICTS

    _Gateway.answer = answer
    before = UI_ISSUE_VERDICTS.labels("unclear", "degraded")._value.get()
    out = _run({})
    assert out == {"found": "unclear", "reason": "AI chưa kết luận được", "evidence": "", "images": 1}
    assert UI_ISSUE_VERDICTS.labels("unclear", "degraded")._value.get() == before + 1


def test_unclear_without_reason_keeps_a_reason_and_text_is_capped(vision):
    _Gateway.answer = {"found": "unclear", "reason": "", "evidence": ""}
    assert _run({})["reason"] == "AI chưa kết luận được"
    _Gateway.answer = {"found": "yes", "reason": "a" * 900, "evidence": "b" * 900}
    out = _run({})
    assert len(out["reason"]) == 300 and len(out["evidence"]) == 300


def test_a_tall_page_is_read_band_by_band_and_merged(vision):
    """#3063 (FADS-53565): the full page squeezed into one image made the camera icon unreadable
    and the model agreed with the description. Each 900 px band is asked alone."""
    vision_page_height[0] = 2000  # three bands
    ok = {"found": "no", "reason": "Icon Camera hiển thị bình thường", "evidence": "phần 1"}
    unclear = {"found": "unclear", "reason": "", "evidence": ""}
    _Gateway.answer = (ok, unclear, unclear)
    out = _run({})
    assert out == {"found": "no", "reason": "Icon Camera hiển thị bình thường", "evidence": "phần 1",
                   "images": 3}
    assert [len(c["images"]) for c in _Gateway.calls] == [1, 1, 1]
    assert ["phần 1/3" in c["user_prompt"] for c in _Gateway.calls] == [True, False, False]


def test_bands_that_disagree_are_unclear_never_yes(vision):
    """#3063 (FADS-53564): one band saw the icon, two 'saw it missing' — the platform does not
    pick a side; AMS looks at it."""
    vision_page_height[0] = 2000
    _Gateway.answer = ({"found": "no", "reason": "có icon", "evidence": "x"},
                       {"found": "yes", "reason": "mất icon", "evidence": "y"},
                       {"found": "yes", "reason": "mất icon", "evidence": "z"})
    out = _run({})
    assert out["found"] == "unclear" and "khác nhau" in out["reason"]


@pytest.mark.parametrize(("founds", "want"), [
    (["yes", "unclear"], "yes"), (["no", "unclear"], "no"), (["unclear", "unclear"], "unclear"),
    (["yes", "no"], "unclear"), (["no", "yes", "unclear"], "unclear")])
def test_merged_verdict_rule(founds, want):
    from services.runtime.operations.ui_issue_check import merged_verdict

    bands = [{"found": f, "reason": f"r-{f}", "evidence": "", "images": 1} for f in founds]
    assert merged_verdict(bands, cut=False)["found"] == want


def test_a_page_longer_than_the_band_cap_is_cut_and_says_so(vision):
    from services.runtime.operations import ui_issue_check as u

    vision_page_height[0] = u.BAND_PX * (u.MAX_BANDS + 2)
    _Gateway.answer = {"found": "no", "reason": "bình thường", "evidence": ""}
    out = _run({})
    assert len(_Gateway.calls) == u.MAX_BANDS and out["images"] == u.MAX_BANDS
    assert out["found"] == "no" and f"đã xem {u.MAX_BANDS} phần đầu trang" in out["reason"]


def test_more_than_four_images_is_refused_not_truncated(vision):
    with pytest.raises(OperationError, match="Tối đa 3 ảnh"):
        _run({"references": REFS})  # 1 page + 4 references
    assert _Gateway.calls == []


def test_a_malformed_or_unbound_input_fails_loud(vision):
    with pytest.raises(OperationError, match="references chưa được thay"):
        _run({"references": "${references}"})
    with pytest.raises(OperationError, match="description chưa được thay"):
        _run({"description": "${description}"})
    with pytest.raises(OperationError, match="Thiếu mô tả"):
        _run({"description": "  "})
    with pytest.raises(OperationError, match=r"\{ref, mime\}"):
        _run({"references": ["minio://x/y.png"]})
    with pytest.raises(OperationError, match=r"page phải là"):
        _run({}, data="not-an-image")


def test_an_external_vision_tier_is_refused_before_any_image_is_read(vision, monkeypatch):
    from services.api import config_llm
    from services.runtime import object_refs

    reads: list[str] = []
    monkeypatch.setattr(config_llm, "tier_is_self_hosted", lambda tier: False)
    monkeypatch.setattr(object_refs, "read_ref_bytes", lambda ref, **_kw: reads.append(ref) or _png())
    with pytest.raises(OperationError):
        _run({})
    assert reads == [] and _Gateway.calls == []


def test_a_redaction_failure_fails_closed(vision, monkeypatch):
    from services.runtime.ai import job_analyzer

    def boom(*_a, **_k):
        raise RuntimeError("policy store down")

    monkeypatch.setattr(job_analyzer, "apply_redaction", boom)
    with pytest.raises(OperationError, match="bảo vệ PII"):
        _run({})
    assert _Gateway.calls == []


def test_a_model_outage_is_a_loud_fault_not_a_verdict(vision):
    _Gateway.boom = RuntimeError("503")
    with pytest.raises(OperationError, match="không khả dụng"):
        _run({})


def test_an_image_the_gateway_would_drop_is_refused(vision, monkeypatch):
    from services.runtime.ai import image_fetch

    monkeypatch.setattr(image_fetch, "can_deliver_image", lambda *_a, **_k: False)
    with pytest.raises(OperationError, match="không giao được"):
        _run({})
    assert _Gateway.calls == []


def test_a_trial_never_calls_the_model(vision):
    extra = {"trial": True, "_current_op_id": "check_ui_issue"}
    out = _run({"references": REFS[:1]}, extra=extra)
    assert out == {"found": "unclear", "reason": "[MÔ PHỎNG]", "evidence": "", "images": 2}
    assert _Gateway.calls == [] and vision.redactions == []


def test_a_trial_run_records_itself_as_simulated(vision):
    ctx_extra = {"trial": True, "_current_op_id": "check_ui_issue"}
    from services.runtime.operations.ui_issue_check import execute

    ctx = OpContext(expr=ExprEngine(), extra=ctx_extra)
    asyncio.run(execute({"description": DESC}, PAGE, ctx))
    assert ctx.extra["_llm_simulated"] == ["check_ui_issue"]


# ── registration + library skill ────────────────────────────────────────────────

def test_the_op_kind_is_registered_in_every_view():
    import services.runtime.skill_types as st
    from services.runtime.ai.intake_mapper import _OP_KIND_TO_SKILL_TYPE
    from services.runtime.operations import known_kinds

    assert "ui_issue_check" in set(known_kinds())
    assert st.skill_type_for_op("ui_issue_check") == "extractor"
    assert _OP_KIND_TO_SKILL_TYPE["ui_issue_check"] == "extractor"


def _entry() -> dict:
    from services.runtime.workforce_seed.loader import load_pack

    return next(e for e in load_pack("library-text")["skills"] if e["skill_id"] == "ui_issue_check")


def test_the_library_skill_shape():
    entry = _entry()
    spec = entry["spec"]
    assert (entry["version"], entry["status"], entry["delegation_level"]) == ("1.0.0", "published", "L0")
    assert spec["skill_type"] == "extractor"
    ins = {i["name"]: i for i in spec["inputs"]}
    assert (ins["page"]["type"], ins["page"]["source"], ins["page"]["required"]) == ("object", "skill", True)
    assert (ins["references"]["type"], ins["references"]["source"], ins["references"]["required"]) == (
        "array", "user", False)
    assert (ins["description"]["type"], ins["description"]["source"]) == ("string", "user")
    assert [o["name"] for o in spec["outputs"]] == ["verdict"]
    (op,) = spec["operations"]
    assert op["kind"] == "ui_issue_check" and op["input_ref"] == "page"
    assert op["params"] == {"description": "${description}", "references": "${references}"}


def test_the_op_params_pass_the_operation_kinds_schema():
    import json
    from pathlib import Path

    import jsonschema

    root = Path(__file__).resolve().parents[1] / "runtime/specs/schemas/operation_kinds.schema.json"
    schema = json.loads(root.read_text(encoding="utf-8"))
    validator = jsonschema.Draft202012Validator({**schema["$defs"]["operation"], "$defs": schema["$defs"]})
    (op,) = _entry()["spec"]["operations"]
    assert not list(validator.iter_errors(op))
    bad = {**op, "params": {**op["params"], "references": [{"ref": "x", "mime": "image/png"}] * 4}}
    assert list(validator.iter_errors(bad))


def test_the_library_contract_case_runs_in_a_trial():
    from services.runtime.skills.contract_trial import trial

    trial(None, _entry())  # shipped case: simulated verdict, no model, page read from `objects`


def test_the_golden_model_hook_routes_the_op():
    """A golden's ``model`` double answers a step whose op is ui_issue_check (MODEL_KINDS)."""
    from services.tests._golden_fake_engine import MODEL_KINDS

    assert "ui_issue_check" in MODEL_KINDS
