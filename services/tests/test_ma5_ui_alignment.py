"""MA-5 alignment tests — verify stale names removed and UI panels wired.

The multi-agent conversion plan was archived under ``docs/plans/_archive/ma/``
at commit ``b301921`` (W3.1 — roadmap reset). The plan is no longer the
canonical source-of-truth, but we still assert the archived copy has the
post-rename names so anyone restoring it from history does not reintroduce
the banned ``An Tam`` / ``An Phuc`` identifiers (those are now enforced via
``BANNED_DISPLAY_NAMES`` in ``services/runtime/agents/registry.py``).
"""
import os

_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
# Moved by the 2026-06-02 docs restructure (commit c5f9d04):
# docs/plans/_archive/ma/ → docs/_archive/plans-old/ma/
_PLAN = os.path.join(
    _ROOT, "docs", "_archive", "plans-old", "ma",
    "multi-agent-conversion-finance-tax-fptshop-plan.html",
)
_PLAYBOOK = os.path.join(_ROOT, "docs", "agents", "onboarding-playbook.html")
# RunDetail.tsx is the canonical V2 implementation (formerly RunDetail.v2.tsx,
# merged in UI/UX Refactor v2). The 5 RunDetail/* panels + useAgentWork hook
# are imported directly by RunDetail.tsx.
_RUN_DETAIL = os.path.join(_ROOT, "services", "ui", "src", "pages-next", "RunDetail.tsx")


def test_no_stale_an_tam_in_plan():
    text = open(_PLAN, encoding="utf-8").read()
    assert text.count("An Tam") == 0, f"Found {text.count('An Tam')} occurrences of 'An Tam' in archived plan"


def test_no_stale_an_phuc_in_plan():
    text = open(_PLAN, encoding="utf-8").read()
    assert text.count("An Phuc") == 0, f"Found {text.count('An Phuc')} occurrences of 'An Phuc' in archived plan"


def test_no_stale_names_in_playbook():
    text = open(_PLAYBOOK, encoding="utf-8").read()
    # The note explaining the rename is allowed to mention old names in context
    # but the actual agent references (outside the explanatory pill) must be gone
    # We check that the functional references are replaced:
    # Line 52 example and line 55 example should now say An Trung / An Long
    assert "An Tam policy/governance" not in text
    assert "An Phuc e-invoice resubmit" not in text


def test_ui_run_detail_imports_all_panels():
    """Verify RunDetail.tsx wires the multi-agent UX components.

    Updated in UI Parity Pass-1 Phase A4 — the legacy "Tổng quan / Multi-agent"
    tab split was retired (decision D11 in
    ``docs/plans/run-detail-multi-agent-ux-plan.html`` §4). The new single
    canonical view composes the RunDetail/* components below + the
    ``useAgentWork`` hook for SSE-driven live updates.

    Updated again in UI/UX Refactor v2 — `RunHeaderCard` deprecated by
    `HeroGradient` header (foundation), so it's no longer required to be
    imported by `RunDetail.v2.tsx`. The other 4 panels + hook remain.
    """
    text = open(_RUN_DETAIL, encoding="utf-8").read()
    for component in (
        "AgentWorkDAG",
        "AgentDetailPanel",
        "TrustSignalsBanner",
        "RerunAgentModal",
        "useAgentWork",
    ):
        assert "import" in text and component in text, f"Missing import for {component}"
