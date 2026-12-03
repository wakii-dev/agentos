"""The drafting model double of the W1 goldens for a skill that grounds identifiers (#2570):
the REAL ``llm_generate`` op over a double at the LLM call (one interpreter, the pack's own
bindings), so the grounding check and its fallback run as in a deployment."""
from __future__ import annotations


def model_text(spec: dict, kwargs: dict) -> str:
    """What the drafting model says. A prompt whose data holds a long number gets the real
    #2570 fault: the model copies it with one digit of a repeated run dropped."""
    import re

    run = re.search(r"\d{20,}", kwargs["user_prompt"])
    if run:
        wrong = re.sub(r"(\d)\1\1", r"\1\1", run.group(), count=1)
        return f"Requester nhờ kiểm tra log đơn hàng (mã số {wrong}) tại Shop 58002."
    return f"[MÔ PHỎNG] {spec['operations'][0]['params']['prompt'][:60]}"


def grounded_draft(vars_: dict, step: dict, spec: dict) -> dict:
    """A drafting step whose skill grounds identifiers: the REAL ``llm_generate`` op (one
    interpreter, the pack's own bindings) over a double at the LLM call, so the grounding
    check and its fallback run exactly as in a deployment (#2570)."""
    from unittest import mock

    from services.runtime.executor import _resolve_value
    from services.runtime.ai import llm_service
    from services.tests._golden_fake_engine import _interpret

    class _Reply:
        def __init__(self, text: str) -> None:
            self.text = text

    def complete(_self, **kwargs):
        return _Reply(model_text(spec, kwargs))

    data = _resolve_value(step["inputs"], vars_)
    with mock.patch.object(llm_service.LLMService, "complete", complete), \
            mock.patch("services.api.config.llm_mock_enabled", lambda override=None: False), \
            mock.patch("services.runtime.operations.llm_generate._llm_unavailable_reason",
                       lambda *a, **k: None):
        return _interpret(spec, data, vars_.get("run_id", "golden"), step["id"], {})



def draft(vars_: dict, step: dict, spec: dict) -> dict:
    """The W1 goldens' ``llm_generate`` double: the real op when the step's skill grounds
    identifiers, else a stand-in text (every other drafting step)."""
    params = spec["operations"][0]["params"]
    if params.get("ground_identifiers"):
        return grounded_draft(vars_, step, spec)
    return {"text": f"[MÔ PHỎNG] {params['prompt'][:60]}"}
