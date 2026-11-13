"""TD-1848 guard — workflow ops/activities call the model ONLY through ``ai/gateway.py``.

``llm_generate`` (TD-1341) and ``agentic_enrich`` (TD-1848) both shipped calling
``LLMService.complete`` directly with row data, so PII reached the model unredacted.
This AST scan makes the bug class machine-checkable: inside
``services/runtime/operations/`` and ``services/runtime/activities/`` a real CALL to an
``LLMService`` completion method, or an import of a provider SDK / raw provider client,
is a violation unless the module is in :data:`ALLOWLIST` with a reason. Route through
``gateway.complete_text`` (prose) or ``gateway.call_tool`` (forced tool) instead.
"""
from __future__ import annotations

import ast
from pathlib import Path

import pytest

_REPO = Path(__file__).resolve().parents[2]
SCANNED_DIRS = ("services/runtime/operations", "services/runtime/activities")

#: ``LLMService`` methods that send a prompt to the model.
_COMPLETION_METHODS = frozenset({"complete", "complete_with_tool", "complete_stream"})
#: Modules whose import means "talk to a provider without the gateway".
_PROVIDER_MODULE_PREFIXES = (
    "anthropic", "openai",
    "services.runtime.ai.llm_openai_compat", "services.runtime.ai.llm_streaming",
)

#: Path (repo-relative) → why a direct call is acceptable there. Keep it short.
ALLOWLIST: dict[str, str] = {
    "services/runtime/operations/extract.py": (
        "redacts via job_analyzer.apply_redaction (tenant strict/mask TEXT policy — the "
        "contract gateway.py's docstring keeps out of the gateway), fails closed on a "
        "redaction error, and validates evidence quotes in MASKED space before restoring "
        "PII itself; call_tool would unredact first and break that check"
    ),
}


def violations_in_source(source: str) -> list[str]:
    """Return ``line: description`` for every direct model call / provider import."""
    found: list[str] = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) \
                and node.func.attr in _COMPLETION_METHODS:
            found.append(f"{node.lineno}: direct .{node.func.attr}(...) call")
        elif isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name.startswith(_PROVIDER_MODULE_PREFIXES):
                    found.append(f"{node.lineno}: import {alias.name}")
        elif isinstance(node, ast.ImportFrom) and node.module \
                and node.module.startswith(_PROVIDER_MODULE_PREFIXES):
            found.append(f"{node.lineno}: from {node.module} import ...")
    return found


def _scanned_files() -> list[Path]:
    files: list[Path] = []
    for d in SCANNED_DIRS:
        files.extend(sorted((_REPO / d).rglob("*.py")))
    return files


def test_no_direct_model_call_outside_the_gateway():
    offenders = {}
    for path in _scanned_files():
        rel = path.relative_to(_REPO).as_posix()
        if rel in ALLOWLIST:
            continue
        hits = violations_in_source(path.read_text(encoding="utf-8"))
        if hits:
            offenders[rel] = hits
    assert not offenders, (
        "direct model call bypasses services/runtime/ai/gateway.py (no PII redaction); "
        f"use gateway.complete_text / gateway.call_tool: {offenders}")


def test_allowlist_entries_exist_still_call_the_model_and_have_reasons():
    """A stale entry (file gone, or it no longer calls the model) must be removed, so the
    allowlist cannot silently widen over time."""
    for rel, reason in ALLOWLIST.items():
        path = _REPO / rel
        assert path.is_file(), f"allowlisted path missing: {rel}"
        assert violations_in_source(path.read_text(encoding="utf-8")), (
            f"{rel} no longer calls the model directly; drop it from ALLOWLIST")
        assert len(reason) > 40, f"{rel}: allowlist reason too thin"


@pytest.mark.parametrize("snippet", [
    "from services.runtime.ai.llm_service import LLMService\n"
    "LLMService().complete(feature='narrative', system_prompt='', user_prompt=row)\n",
    "def f(svc):\n    return svc.complete_with_tool(feature='x', tools=[])\n",
    "import anthropic\n",
    "from openai import OpenAI\n",
    "from services.runtime.ai.llm_openai_compat import call\n",
])
def test_scanner_catches_a_reintroduced_direct_call(snippet):
    assert violations_in_source(snippet)


def test_scanner_accepts_the_gateway_path():
    ok = (
        "from services.runtime.ai.gateway import capture_spec_policy, complete_text\n"
        "from services.runtime.ai.llm_service import LLMService, _resolve_tier_config\n"
        "complete_text(LLMService(), feature='narrative', system_prompt='',\n"
        "              user_prompt=p, policy=capture_spec_policy())\n"
    )
    assert violations_in_source(ok) == []
