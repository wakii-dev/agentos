"""M5 lát (b), #2691: the recap fact pack carries page text with no external-data mark.

Repro from Pha 1 (T-0: moved, asserts unchanged). Green = the gap reproduces; lát (b)
inverts them."""
from __future__ import annotations

from services.runtime.ai import run_recap, run_recap_facts
from services.runtime.tools import mcp_provenance as pv

from ._m5_support import (  # noqa: F401 - pytest fixture
    DATA, INJECTION, INJECTION_INSTRUCTION, _facts, _outputs_from_machine, recap_seams,
)

# ── G-2 ──────────────────────────────────────────────────────────────────────


def test_repro_g2_recap_prompt_carries_injection_unwrapped(monkeypatch, recap_seams):
    """Gốc: run_recap.py:291 dựng prompt bằng json.dumps(pack), không untrusted_block /
    defended_prompt / sanitize_input. Pha 3 sẽ đảo assert này (có khối nhãn)."""
    outputs = _outputs_from_machine(monkeypatch, INJECTION)
    facts = _facts(outputs)
    recap_seams["reply"] = "{}"
    run_recap.compose(facts, tenant_id="t1", run_id="run1")
    prompt = recap_seams["prompt"]
    assert prompt is not None
    assert INJECTION_INSTRUCTION in prompt
    assert "<du_lieu_ben_ngoai" not in prompt
    assert "provenance" not in prompt
    assert recap_seams["guard_in"] == 1  # the (doubled) input guard is the only layer


def test_repro_g2_fake_system_tag_reaches_recap_prompt(monkeypatch, recap_seams):
    """Gốc: như trên; thẻ giả `<system>` không bị `sanitize_input` xử lý vì recap không gọi
    nó. Pha 3 sẽ đảo assert này."""
    outputs = _outputs_from_machine(monkeypatch, DATA["caption_fake_tag"])
    facts = _facts(outputs)
    recap_seams["reply"] = "{}"
    run_recap.compose(facts, tenant_id="t1", run_id="run1")
    # json.dumps keeps the tag; a sanitised prompt would hold "[REDACTED]" instead.
    assert "<system>" in recap_seams["prompt"]
    assert "[REDACTED]" not in recap_seams["prompt"]


# ── G-4c ─────────────────────────────────────────────────────────────────────


def test_repro_g4c_mcp_label_is_cut_from_recap_pack_by_leaf_cap():
    """Gốc: run_recap_facts.py:114-139 `_leaves` dừng ở 20 leaf theo thứ tự chữ cái;
    mcp_call.py:464 `_result` đặt `provenance` sau các khoá dữ liệu. Output dựng bằng
    `_result` THẬT với envelope từ `wrap_output` THẬT. Pha 3 sẽ đảo assert này."""
    from services.runtime.activities import mcp_call

    envelope = pv.wrap_output("meta-pages", {"comments": DATA["comments"]})
    out = mcp_call._result(output=envelope, key="k", server_key="meta-pages",
                           tool_name="list_comments", latency_ms=1,
                           delegation_level="L1", reused=False)
    assert out[pv.PROVENANCE_KEY] == pv.EXTERNAL_UNTRUSTED  # present on the step output
    leaves = run_recap_facts.step_outputs(out)
    assert len(leaves) == run_recap_facts.MAX_LEAVES_PER_STEP
    assert not [k for k in leaves if "provenance" in k]
