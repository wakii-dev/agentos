"""Worker Registry — Phase 4A full implementation.

Provides:
- Capability dataclass: named capability with description.
- Worker Pydantic model: full worker specification with display_name + risk_level.
- WorkerRegistry: in-memory registry with DB persistence (write-through, cache-on-read).
- Singleton `worker_registry` pre-populated with 7 bootstrap workers.
"""
from __future__ import annotations

import logging
import re
from typing import Any, Literal, Optional

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    ValidationError,
    field_validator,
    model_validator,
)

from services.runtime.tenant_stamp import HO_TENANT, inherited_tenant_params, inherited_tenant_sql
from services.runtime.workers.db import as_dict

logger = logging.getLogger(__name__)


# ── kind+capability → skill_type derivation (spec persona-inherits-skill_type T-3) ──
# Legacy bootstrap workers carry an ``AgentKind`` + capabilities but no ``skill_type``.
# To let retroactive I-persona enforcement (T-4) accept them, every Worker derives
# its skill_type: the capability PREFIX is the precise signal (the same ``AgentKind``
# DATA_TRANSFORM covers transform/reconcile/detect/report/mapping), with the kind as a
# coarse fallback. The capability→skill_type choices for the marketing/social domains are
# best-effort (DEBT: refine when those domains get the full persona-inherits treatment).
_CAPABILITY_PREFIX_TO_SKILL_TYPE: dict[str, str] = {
    "fetch": "fetch",
    "transform": "transform",
    "map": "mapping",
    "detect": "detect",
    "reconcile": "reconcile",
    "report": "report",
    "policy": "approval",       # governance gate — closest of the 13 skill_types
    "approve": "approval",      # a human/approval gate (e.g. approve.tax_resubmit)
    "resubmit": "action",
    "publish": "action",
    "edit": "narrative",
    "compare": "narrative",
    "summarize": "narrative",
    "extract": "narrative",
    "classify": "evaluator",
    "schedule": "transform",
    "measure": "detect",
}

# v3 has NO skill-type column on ``workers`` (the v2 ``agents.archetype`` was dropped —  naming-ignore: names the dropped v2 column
# OQ-22 / ADR-0058 §6), so there is no stored value to normalise: every worker's
# skill_type is derived from its persisted capability list below. The v2 guarded
# fallback for stray retired ``AgentKind`` strings died with the column.


# Exact-capability entries for the 4 retired-``AgentKind`` singletons whose declared
# skill_type is NOT recoverable from the capability prefix: their capability names
# predate the dotted ``<family>.<thing>`` convention (``policy_check`` has no dot, so
# the prefix is the whole name), and two of them intentionally differ from what the
# prefix would imply (``fetch_tax_data`` is an ``action`` API call, ``map_columns`` is
# ``narrative`` LLM reasoning). Each value is transcribed 1:1 from that worker's own
# ``skill_type=`` declaration in ``_BOOTSTRAP`` below — this records the existing
# declaration, it does not add a taxonomy decision. Needed because v3 dropped the
# ``workers`` skill-type column (OQ-22 / ADR-0058 §6): the derivation IS the storage
# now, so it must be lossless for the whole roster (pinned by the DB↔code parity test
# ``test_worker_sot_seed.py::TestParity``).
_CAPABILITY_TO_SKILL_TYPE: dict[str, str] = {
    "map_columns": "narrative",      # ai_reasoning
    "fetch_tax_data": "action",      # api_service
    "browser_fetch": "fetch",        # automation_browser
    "policy_check": "approval",      # governance_policy
}


def skill_type_for_worker(capabilities: list[str]) -> str:
    """Derive a worker's skill_type from its capabilities.

    Exact capability name first (the 4 legacy singletons above), then the capability
    PREFIX (the precise signal for every dotted bootstrap capability:
    fetch/reconcile/detect/report/transform/map/policy/approve/...). Returns ``""`` for
    infra/coordination workers (``workflow.coordinate``, ``orchestrate.cross_domain``)
    that have no transform-skill_type — those are exempt from I-persona.
    """
    for cap in capabilities:
        if cap in _CAPABILITY_TO_SKILL_TYPE:
            return _CAPABILITY_TO_SKILL_TYPE[cap]
    for cap in capabilities:
        prefix = (cap or "").split(".", 1)[0]
        if prefix in _CAPABILITY_PREFIX_TO_SKILL_TYPE:
            return _CAPABILITY_PREFIX_TO_SKILL_TYPE[prefix]
    return ""

# ── Capability ──────────────────────────────────────────────────────────────


class Capability(BaseModel):
    """A named capability a worker can perform."""

    model_config = ConfigDict(frozen=True)

    name: str
    description: str = ""


# ── Display name validation ─────────────────────────────────────────────────

# System-worker persona names: "An " + 1..3 capitalised words. Vietnamese
# diacritics are allowed in the words (e.g. "An Tóm Lược", "An Trích Xuất",
# "An Phân Loại", "An Tính Thành Tiền") — the earlier ASCII-only `[A-Z][a-z]+`
# pattern wrongly rejected the project's own pure-LLM personas (W4) and the builtin
# usecase teams, which always used diacritic multi-word names. The structure stays
# strict ("An " prefix + capitalised words) so a lowercase/free-form name is still
# rejected. \w under re.UNICODE matches Vietnamese letters; each word must start
# with an uppercase letter (the regex range [À-Ỹ] also spans lowercase
# codepoints, so _validate_display_name additionally isupper()-checks each
# word's first letter — `re` alone can't express Unicode-uppercase).
_SYSTEM_WORKER_PATTERN = re.compile(
    r"^An (?:[A-ZÀ-Ỹ][\wÀ-ỹ]*)(?: [A-ZÀ-Ỹ][\wÀ-ỹ]*){0,2}$"
)
_HUMAN_WHITELIST = {"Người duyệt"}

BANNED_DISPLAY_NAMES: set[str] = {
    "An Bao", "An Dao", "An Quan", "An Tue", "An Khanh",
    "An Bach", "An Hung", "An Loc", "An Tam", "An Phuc",
}


def _validate_display_name(name: str) -> str:
    """Validate display_name per naming rules."""
    if not name:
        raise ValueError("display_name cannot be empty")
    if name in _HUMAN_WHITELIST:
        return name
    if name in BANNED_DISPLAY_NAMES:
        raise ValueError(
            f"display_name '{name}' is banned — ambiguous or rejected by naming review"
        )
    if not _SYSTEM_WORKER_PATTERN.match(name) or not all(
        word[0].isupper() for word in name.split(" ")[1:]
    ):
        raise ValueError(
            f"display_name '{name}' does not match the persona naming rule "
            f"('An ' + 1..3 capitalised words, diacritics allowed) and is not "
            f"in the whitelist"
        )
    return name


# ── Worker ───────────────────────────────────────────────────────────────


class Worker(BaseModel):
    """Full specification of a registered worker."""

    model_config = ConfigDict(arbitrary_types_allowed=True)

    worker_id: str
    capabilities: list[Capability] = Field(default_factory=list)
    owner_role: str = ""
    version: str = "0.1.0"
    status: str = "active"
    display_name: str = ""
    risk_level: Literal["normal", "sensitive", "risky_action"] = "normal"
    #: The worker's skill_type (spec persona-inherits-skill_type). Auto-derived from
    #: kind+capabilities when not given (T-3 backfill), so every legacy worker carries
    #: one for I-persona. Empty only for infra/coordination workers (workflow runtime,
    #: enterprise orchestrator) with no transform-skill_type.
    skill_type: str = ""

    @field_validator("display_name")
    @classmethod
    def check_display_name(cls, v: str) -> str:
        if not v:
            return v  # Allow empty for bootstrap workers without display_name
        return _validate_display_name(v)

    @model_validator(mode="after")
    def _derive_skill_type(self) -> "Worker":
        if not self.skill_type:
            self.skill_type = skill_type_for_worker([c.name for c in self.capabilities])
        return self


# ── WorkerRegistry ───────────────────────────────────────────────────────────


class WorkerRegistry:
    """In-memory worker registry with DB persistence (write-through on register)."""

    def __init__(self) -> None:
        self._workers: dict[str, Worker] = {}
        self._store: Any = None

    def set_store(self, store: Any) -> None:
        """Attach a Store instance for DB persistence."""
        self._store = store

    def register(self, spec: Worker) -> None:
        """Register a worker spec. Validates display_name uniqueness."""
        if spec.display_name:
            # Case-insensitive uniqueness check
            lower_name = spec.display_name.lower()
            for existing in self._workers.values():
                if (
                    existing.worker_id != spec.worker_id
                    and existing.display_name.lower() == lower_name
                ):
                    raise ValueError(
                        f"display_name '{spec.display_name}' conflicts with "
                        f"existing worker '{existing.worker_id}'"
                    )
        self._workers[spec.worker_id] = spec

    def lookup(self, worker_id: str) -> Optional[Worker]:
        """Lookup worker by ID. Returns None if not found."""
        return self._workers.get(worker_id)

    def find_by_capability(self, name: str) -> list[Worker]:
        """Find all workers that declare a given capability name."""
        return [
            spec
            for spec in self._workers.values()
            if any(c.name == name for c in spec.capabilities)
        ]

    def find_by_activity(self, activity_name: str) -> Optional[Worker]:
        """Find worker by activity name (backward-compat for v1 templates)."""
        for spec in self._workers.values():
            if any(c.name == activity_name for c in spec.capabilities):
                return spec
        return None

    def is_available(self, worker_id: str) -> bool:
        """Check if worker is registered and active."""
        spec = self._workers.get(worker_id)
        return spec is not None and spec.status == "active"

    def list_by_skill_type(self, skill_type: str) -> list[Worker]:
        """List all workers of a given skill_type (AgentKind removed)."""
        return [s for s in self._workers.values() if s.skill_type == skill_type]

    def list_all(self) -> list[Worker]:
        """Return all registered worker specs."""
        return list(self._workers.values())

    def save_to_db(self) -> None:
        """Persist current in-memory registry state to database."""
        if self._store is None:
            raise RuntimeError("No store attached — call set_store() first")
        with self._store._conn() as c:
            for spec in self._workers.values():
                self._store._exec(
                    c,
                    # NO skill-type column on ``workers`` (OQ-22 / ADR-0058 §6 /
                    # SDD 2.3): a worker's skill types come from its job role, and the
                    # per-worker value is re-derived from the capability list on load
                    # (``Worker._derive_skill_type``). Same column list as the canonical
                    # writer ``migrations_run._WORKER_UPSERT_PG`` — incl. the head-office
                    # tenant on INSERT only (TD-1207; a re-homed worker keeps its home).
                    "INSERT INTO workers "
                    "(worker_id, display_name, owner_role, version, status, risk_level, "
                    " tenant_id) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?) "
                    "ON CONFLICT (worker_id) DO UPDATE SET "
                    "display_name=?, owner_role=?, version=?, status=?, risk_level=?",
                    (
                        spec.worker_id,
                        spec.display_name,
                        spec.owner_role,
                        spec.version,
                        spec.status,
                        spec.risk_level,
                        HO_TENANT,
                        spec.display_name,
                        spec.owner_role,
                        spec.version,
                        spec.status,
                        spec.risk_level,
                    ),
                )
                # Sync capabilities
                self._store._exec(
                    c,
                    "DELETE FROM worker_capabilities WHERE worker_id=?",
                    (spec.worker_id,),
                )
                for i, cap in enumerate(spec.capabilities):
                    # Ensure capability exists
                    self._store._exec(
                        c,
                        "INSERT INTO capabilities (name, description) VALUES (?, ?) "
                        "ON CONFLICT (name) DO NOTHING",
                        (cap.name, cap.description),
                    )
                    self._store._exec(
                        c,
                        "INSERT INTO worker_capabilities "
                        "(worker_id, capability, priority, tenant_id) VALUES (?, ?, ?, "
                        + inherited_tenant_sql("workers", "worker_id") + ")",
                        (spec.worker_id, cap.name, i,
                         *inherited_tenant_params(None, spec.worker_id)),
                    )

    def load_from_db(self) -> None:
        """Load worker specs from database into in-memory registry.

        The in-memory registry is a MIRROR of the DB (the runtime source of
        truth, config-sot-migration P2 / bug B2): rebuild it from scratch so an
        worker deleted from the DB (or a stale entry left by a prior fallback
        boot) does not linger as a ghost. We materialise the new set in a local
        dict first and only swap it in once the load fully succeeds, so a load
        that raises part-way leaves the previous registry intact (fail-safe —
        never blow away a populated registry on a transient read error).
        """
        if self._store is None:
            raise RuntimeError("No store attached — call set_store() first")
        with self._store._conn() as c:
            rows = self._store._fetchall(c, "SELECT * FROM workers")
        loaded: dict[str, Worker] = {}
        for row in rows:
            r = as_dict(row)
            # TD-0160: fail-PER-RECORD, not fail-ALL. A single DB row that violates a
            # model rule (e.g. a persona whose ``display_name`` predates/deviates from
            # the "'An ' + 1..3 capitalised words" naming rule) used to raise out of
            # this loop → the ENTIRE roster load aborted → ``seed_and_load_registry``
            # silently fell back to the hardcoded roster (WARNING only), so every
            # admin-created / legacy worker vanished from the live registry. Now the
            # offending row is SKIPPED + logged and the rest of the roster still loads.
            # Only MODEL-validation faults are skipped here; an infra read error
            # (``_fetchall`` raising) still propagates so the atomic swap below is not
            # reached and a populated registry is never wiped on a transient DB error.
            try:
                caps: list[Capability] = []
                with self._store._conn() as c:
                    cap_rows = self._store._fetchall(
                        c,
                        "SELECT ac.capability, c.description "
                        "FROM worker_capabilities ac "
                        "LEFT JOIN capabilities c ON c.name = ac.capability "
                        "WHERE ac.worker_id=? ORDER BY ac.priority",
                        (r["worker_id"],),
                    )
                for cr in cap_rows:
                    crd = as_dict(cr)
                    caps.append(
                        Capability(name=crd["capability"], description=crd.get("description") or "")
                    )
                # ``workers`` carries NO skill-type column in v3 (the v2 ``agents.archetype``  naming-ignore: names the dropped v2 column
                # was dropped). Leave the field empty so ``Worker._derive_skill_type``
                # resolves it from the capability list that WAS persisted above — the
                # same derivation the T-3 backfill was written for.
                spec = Worker(
                    worker_id=r["worker_id"],
                    capabilities=caps,
                    owner_role=r.get("owner_role", ""),
                    version=r.get("version", "0.1.0"),
                    status=r.get("status", "active"),
                    display_name=r.get("display_name", ""),
                    risk_level=r.get("risk_level", "normal"),
                )
            except (ValidationError, ValueError) as exc:  # TD-0160
                logger.warning(
                    "worker registry: SKIPPING invalid DB row worker_id=%r — %s. "
                    "Loading the remaining workers (fail-per-record, not fail-all); "
                    "fix or whitelist this row so it re-appears.",
                    r.get("worker_id"), exc,
                )
                continue
            loaded[spec.worker_id] = spec
        # Atomic swap: only replace the live set after the load loop completed (a
        # skipped invalid row does not abort it — TD-0160).
        self._workers = loaded


# ── Singleton + bootstrap ───────────────────────────────────────────────────

worker_registry = WorkerRegistry()

_BOOTSTRAP = [
    Worker(
        worker_id="human_approver",
        skill_type="approval",
        capabilities=[Capability(name="approve", description="Human approval decision")],
        owner_role="finance.tax_lead",
    ),
    Worker(
        worker_id="ai_reasoning",
        skill_type="narrative",
        capabilities=[Capability(name="map_columns", description="AI column mapping suggestion")],
        owner_role="platform.ai",
    ),
    Worker(
        worker_id="api_service",
        skill_type="action",
        capabilities=[Capability(name="fetch_tax_data", description="Fetch data from tax portals")],
        owner_role="platform.integrations",
    ),
    Worker(
        worker_id="data_transform",
        skill_type="transform",
        capabilities=[Capability(name="transform", description="Data transformation")],
        owner_role="platform.data",
    ),
    Worker(
        worker_id="automation_browser",
        skill_type="fetch",
        capabilities=[Capability(name="browser_fetch", description="Automated browser interaction")],
        owner_role="platform.automation",
    ),
    Worker(
        worker_id="workflow_runtime",
        skill_type="",  # infra coordinator (I-persona-exempt)
        capabilities=[Capability(name="orchestrate", description="Workflow step orchestration")],
        owner_role="platform.runtime",
    ),
    Worker(
        worker_id="governance_policy",
        skill_type="approval",
        capabilities=[Capability(name="policy_check", description="Pre-action policy evaluation")],
        owner_role="platform.governance",
    ),
]

for _spec in _BOOTSTRAP:
    worker_registry.register(_spec)
