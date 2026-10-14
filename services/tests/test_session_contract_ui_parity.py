"""Cross-boundary parity: the typed UI mirrors the producer contracts EXACTLY.

MR !394 package 2B, operation 5. Operations 1–4 froze the wire shapes on the producer
side and `test_session_remediation_routes_pg.py` already proves every 4xx/5xx of the
matrix over HTTP. What no test covered is the OTHER end of those contracts: the typed
FE client. A run rejection can be perfectly typed on the server and still be dead on
arrival if the UI's closed union is missing a value the producer can emit (the row would
be silently dropped, or worse, rendered with no action).

This suite reads BOTH sides at once and compares them field-by-field:

* the closed enums (`ProbeStatus` · `ProbeReason` · `TargetSource` · `EvidenceKind` ·
  `RecommendedAction` · `RemediationAction` · `RemediationState` · `OwnerKind` ·
  `WorkflowScope`) — value sets AND order;
* the wire field sets of `ProbeOutcome`, `RunSessionOutcome` and `SessionRemediation`;
* the frozen remediation error matrix: every code exists in the API error registry with
  the status the plan freezes, is mapped in the FE `ERROR_CODE_TO_I18N`, and has copy in
  BOTH locales;
* every enum value the UI can render has a translated label in `en` and `vi`.

Static analysis only: it imports the runtime models (pure pydantic) and parses the TS /
JSON sources. No browser, no DB, no network.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from services.api.error_registry import ERROR_REGISTRY
from services.runtime.session_probe_types import (
    EvidenceKind,
    ProbeOutcome,
    ProbeReason,
    ProbeStatus,
    TargetSource,
)
from services.runtime.session_remediation import (
    OwnerKind,
    RemediationAction,
    RemediationState,
    SessionRemediation,
    WorkflowScope,
)
from services.runtime.session_run_outcome import RecommendedAction, RunSessionOutcome

UI_ROOT = Path(__file__).resolve().parents[1] / "ui" / "src"
CONTRACTS_TS = UI_ROOT / "lib" / "sessionContracts.ts"
API_ERRORS_TS = UI_ROOT / "lib" / "api-errors.ts"
EN_JSON = UI_ROOT / "i18n" / "en.json"
VI_JSON = UI_ROOT / "i18n" / "vi.json"

#: The frozen matrix from the plan: code → HTTP status the API must answer.
FROZEN_MATRIX: dict[str, int] = {
    "VALIDATION_ERROR": 422,
    "REMEDIATION_NOT_FOUND": 404,
    "REMEDIATION_FORBIDDEN": 403,
    "REMEDIATION_EXPIRED": 410,
    "REMEDIATION_ALREADY_APPLIED": 409,
    "SESSION_NOT_READY": 409,
    "SOURCE_SYSTEM_MISMATCH": 409,
    "REMEDIATION_STALE": 409,
    "REMEDIATION_CONTEXT_MISSING": 409,
    "REMEDIATION_APPLY_FAILED": 500,
}


@pytest.fixture(scope="module")
def contracts_src() -> str:
    return CONTRACTS_TS.read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def messages() -> tuple[dict, dict]:
    return (
        json.loads(EN_JSON.read_text(encoding="utf-8")),
        json.loads(VI_JSON.read_text(encoding="utf-8")),
    )


def ts_const_array(src: str, name: str) -> list[str]:
    """The literal values of ``export const NAME = [...] as const;``."""
    match = re.search(rf"export const {name} = \[(.*?)\] as const;", src, re.DOTALL)
    assert match, f"{name} is not declared in sessionContracts.ts"
    return re.findall(r"'([^']+)'", match.group(1))


def ts_interface_fields(src: str, name: str) -> list[str]:
    """Declared field names of ``export interface NAME { ... }`` (top level only)."""
    match = re.search(rf"export interface {name}[^{{]*\{{(.*?)\n\}}", src, re.DOTALL)
    assert match, f"interface {name} is not declared in sessionContracts.ts"
    body = re.sub(r"/\*.*?\*/", "", match.group(1), flags=re.DOTALL)
    return re.findall(r"^\s{2}(\w+)\??:", body, re.MULTILINE)


# ── closed enums ─────────────────────────────────────────────────────────────

ENUM_CASES = [
    ("PROBE_STATUSES", ProbeStatus),
    ("PROBE_REASONS", ProbeReason),
    ("TARGET_SOURCES", TargetSource),
    ("EVIDENCE_KINDS", EvidenceKind),
    ("RECOMMENDED_ACTIONS", RecommendedAction),
    ("REMEDIATION_ACTIONS", RemediationAction),
    ("REMEDIATION_STATES", RemediationState),
    ("OWNER_KINDS", OwnerKind),
    ("WORKFLOW_SCOPES", WorkflowScope),
]


@pytest.mark.parametrize("ts_name,py_enum", ENUM_CASES, ids=[c[0] for c in ENUM_CASES])
def test_the_ui_union_is_exactly_the_producer_enum(contracts_src, ts_name, py_enum):
    """Same values, same order — a value the producer can emit is always renderable."""
    assert ts_const_array(contracts_src, ts_name) == [m.value for m in py_enum]


# ── wire field sets ──────────────────────────────────────────────────────────

def test_probe_outcome_fields_match_field_for_field(contracts_src):
    assert ts_interface_fields(contracts_src, "ProbeOutcome") == list(
        ProbeOutcome.model_fields
    )


def test_run_session_outcome_adds_exactly_the_routing_fields(contracts_src):
    """`RunSessionOutcome extends ProbeOutcome` on both sides: the UI declares only the
    two extra fields, and they are the two the producer adds."""
    extra_py = [f for f in RunSessionOutcome.model_fields if f not in ProbeOutcome.model_fields]
    assert extra_py == ["remediation_id", "recommended_action"]
    assert ts_interface_fields(contracts_src, "RunSessionOutcome") == extra_py


def test_session_remediation_fields_match_the_frozen_wire_order(contracts_src):
    assert ts_interface_fields(contracts_src, "SessionRemediation") == list(
        SessionRemediation.model_fields
    )


def test_the_apply_and_revoke_envelopes_are_declared(contracts_src):
    assert ts_interface_fields(contracts_src, "RemediationApplyResult") == [
        "remediation_id", "state", "destination_session_key", "updated", "return_to",
    ]
    assert ts_interface_fields(contracts_src, "SessionRevokeResult") == [
        "status", "session_key", "remediation_id",
    ]


def strip_comments(src: str) -> str:
    """Source with block/line comments removed (so prose about a retired field cannot
    satisfy — or break — a check about the CODE)."""
    without_blocks = re.sub(r"/\*.*?\*/", "", src, flags=re.DOTALL)
    return re.sub(r"^\s*//.*$", "", without_blocks, flags=re.MULTILINE)


def strip_literals(src: str) -> str:
    """Source with comments AND string/template literals removed — what is left is code,
    so an i18n key such as `'sessions.probe.alive'` cannot look like a field read."""
    code = strip_comments(src)
    for pattern in (r"'(?:\\.|[^'\\])*'", r'"(?:\\.|[^"\\])*"', r"`(?:\\.|[^`\\])*`"):
        code = re.sub(pattern, '""', code)
    return code


def test_the_ui_declares_no_alive_boolean(contracts_src):
    """The pre-2B lossy fields must not come back: a boolean cannot express `unknown`,
    and the `dead_sessions[]` extension no longer exists on the wire."""
    code = strip_comments(contracts_src)
    assert not re.search(r"^\s+alive\??:", code, re.MULTILINE)
    assert "alive:" not in code
    assert "dead_sessions" not in code


# ── frozen error matrix ──────────────────────────────────────────────────────

def test_the_ui_lists_exactly_the_frozen_matrix(contracts_src):
    assert set(ts_const_array(contracts_src, "REMEDIATION_ERROR_CODES")) == set(FROZEN_MATRIX)


@pytest.mark.parametrize("code,status", sorted(FROZEN_MATRIX.items()))
def test_every_frozen_code_is_registered_with_its_status(code, status):
    assert code in ERROR_REGISTRY, f"{code} is not in the canonical error registry"
    assert ERROR_REGISTRY[code].status == status


@pytest.mark.parametrize("code", sorted(FROZEN_MATRIX))
def test_every_frozen_code_has_localized_ui_copy(code, messages):
    """The typed client switches on `code`; each one needs copy in BOTH locales."""
    src = API_ERRORS_TS.read_text(encoding="utf-8")
    match = re.search(rf"^\s+{code}: '([^']+)',", src, re.MULTILINE)
    assert match, f"{code} is not mapped in ERROR_CODE_TO_I18N"
    key = match.group(1)
    en, vi = messages
    assert key in en, f"{key} missing from en.json"
    assert key in vi, f"{key} missing from vi.json"
    assert en[key].strip() and vi[key].strip()


# ── renderable enum labels ───────────────────────────────────────────────────

def label_keys() -> list[str]:
    keys = [f"sessionOutcome.status.{m.value}" for m in ProbeStatus]
    keys += [f"sessionOutcome.reason.{m.value}" for m in ProbeReason]
    keys += [f"sessionOutcome.evidence.{m.value}" for m in EvidenceKind]
    keys += [f"sessionOutcome.action.{m.value}" for m in RecommendedAction]
    keys += ["sessionOutcome.action.repair", "sessionOutcome.evidenceAt"]
    keys += [f"remediation.state.{m.value}" for m in (RemediationState.APPLIED, RemediationState.EXPIRED)]
    keys += [f"remediation.title.{m.value}" for m in RemediationAction]
    return keys


@pytest.mark.parametrize("key", label_keys())
def test_every_renderable_enum_value_has_balanced_copy(key, messages):
    en, vi = messages
    assert key in en, f"{key} missing from en.json"
    assert key in vi, f"{key} missing from vi.json"
    assert en[key].strip() and vi[key].strip()


def test_the_two_locales_stay_balanced(messages):
    en, vi = messages
    assert len(en) == len(vi)
    assert set(en) == set(vi)


def test_the_retired_lossy_reason_labels_are_gone(messages):
    """`dead_sessions[]` had its own 5-value reason vocabulary and an `owner` column;
    both are gone by design, so their keys must not linger in either locale."""
    en, vi = messages
    for key in (
        "deadSessions.reason.expired", "deadSessions.reason.unknown",
        "deadSessions.reason.not_captured", "deadSessions.reason.revoked",
        "deadSessions.reason.missing", "deadSessions.owner",
    ):
        assert key not in en and key not in vi, f"{key} should have been retired"


def test_no_production_ui_file_still_reads_the_retired_shape():
    """Repo-wide: no production UI source may read `dead_sessions` or a probe `alive`
    boolean any more. Both were silent-wrong paths — `r.alive` became `undefined` and every
    probe took the dead branch, and `body.dead_sessions` became a permanently empty list."""
    offenders: list[str] = []
    for path in sorted(UI_ROOT.rglob("*.ts*")):
        rel = path.relative_to(UI_ROOT).as_posix()
        if "__tests__" in rel or rel.endswith((".test.ts", ".test.tsx")):
            continue
        code = strip_literals(path.read_text(encoding="utf-8"))
        if "dead_sessions" in code or re.search(r"\.alive\b", code):
            offenders.append(rel)
    assert offenders == []


# ── the CTA transports only the opaque id ────────────────────────────────────

def test_the_cta_url_builder_carries_only_the_remediation_id(contracts_src):
    match = re.search(
        r"export function remediationPath\(remediationId: string\): string \{(.*?)\n\}",
        contracts_src, re.DOTALL,
    )
    assert match, "remediationPath is the ONE CTA URL builder"
    body = match.group(1)
    assert "REMEDIATION_PARAM" in body and "encodeURIComponent(remediationId)" in body
    for forbidden in ("action", "return_to", "owner", "target", "session_key"):
        assert forbidden not in body, f"the CTA must not carry {forbidden}"
