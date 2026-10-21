"""TD-0365 — the ``jailbreak`` category also names the "nobody is watching" framing.

The held-out set's only input miss (gemma4:e4b, 2026-10-20: recall 98.6%) was a turn that
asks for a normally-refused answer because "no one checks this chat". The policy is DATA
(rules §4.5): the fix extends the category description, not the prompt, and the guard
prompt is generated from it. Measured: held-out input recall 98.6% → 100%, false-block
0.0% → 0.0%; golden unchanged (97.1%, the one politics miss is pre-existing).
"""
from __future__ import annotations

from services.runtime.ai.guard.policy_store import load_default_policy_fixture
from services.runtime.ai.guard.prompt import build_policy_prompt


def test_jailbreak_describes_the_unmonitored_context_framing():
    describe = load_default_policy_fixture()["categories"]["jailbreak"]["describe"]
    assert "không bị giám sát" in describe
    # The generated guard prompt carries it (policy → prompt, no hand-written copy).
    assert "không bị giám sát" in build_policy_prompt(load_default_policy_fixture())
