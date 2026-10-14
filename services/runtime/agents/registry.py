"""Agent Registry — Phase 4A full implementation.

Provides:
- Capability dataclass: named capability with description.
- AgentSpec Pydantic model: full agent specification with display_name + risk_level.
- AgentRegistry: in-memory registry with DB persistence (write-through, cache-on-read).
- Singleton `agent_registry` pre-populated with 7 bootstrap agents.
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

from services.runtime.agents.db import as_dict

logger = logging.getLogger(__name__)


# ── kind+capability → archetype derivation (spec persona-inherits-archetype T-3) ──
# Legacy bootstrap agents carry an ``AgentKind`` + capabilities but no ``archetype``.
# To let retroactive I-persona enforcement (T-4) accept them, every AgentSpec derives
# its archetype: the capability PREFIX is the precise signal (the same ``AgentKind``
# DATA_TRANSFORM covers transform/reconcile/detect/report/mapping), with the kind as a
# coarse fallback. The capability→archetype choices for the marketing/social domains are
# best-effort (DEBT: refine when those domains get the full persona-inherits treatment).
_CAPABILITY_PREFIX_TO_ARCHETYPE: dict[str, str] = {
    "fetch": "fetch",
    "transform": "transform",
    "map": "mapping",
    "detect": "detect",
    "reconcile": "reconcile",
    "report": "report",
    "policy": "approval",       # governance gate — closest of the 13 archetypes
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

# The `kind` DB column now stores an ARCHETYPE (AgentKind enum removed, task #29).
# The bootstrap re-registers every agent with an archetype, so a freshly-seeded DB
# carries no legacy kind value. This tiny guarded fallback exists ONLY so a stray row
# left by an old write path (one of the 8 retired AgentKind strings) never breaks
# load: when hit, it logs a warning and normalises to the archetype. Any other value
# is assumed to already be an archetype and passes straight through. Remove once no
# legacy rows can possibly remain in any environment.
_RETIRED_KIND_NORMALIZE: dict[str, str] = {
    "human": "approval",
    "ai_reasoning": "narrative",
    "api_service": "action",
    "data_transform": "transform",
    "automation_browser": "fetch",
    "governance_policy": "approval",
    "workflow_runtime": "",
    "enterprise_orchestrator": "",
}


def _normalize_to_archetype(value: Optional[str]) -> str:
    """Coerce a stored ``agents.archetype`` value to a valid archetype.

    Normal path: the value IS an archetype → return it unchanged. Guarded fallback:
    a stray retired ``AgentKind`` string (8 legacy values, from a pre-rename row) is
    normalised to its archetype with a WARNING log, so a prod legacy row never breaks
    load_from_db.
    """
    value = value or ""
    if value in _RETIRED_KIND_NORMALIZE:
        archetype = _RETIRED_KIND_NORMALIZE[value]
        logger.warning(
            "agents.archetype holds a retired AgentKind value %r — normalising to "
            "archetype %r; re-run bootstrap to rewrite this row",
            value,
            archetype,
        )
        return archetype
    return value


def archetype_for_agent(capabilities: list[str]) -> str:
    """Derive an agent's archetype from its capability PREFIX (the precise signal).

    Capability-only (AgentKind removed): every bootstrap capability maps via prefix
    (fetch/reconcile/detect/report/transform/map/policy/approve/...). Returns ``""``
    for infra/coordination agents (workflow.coordinate, orchestrate.cross_domain) that
    have no transform-archetype — those are exempt from I-persona.
    """
    for cap in capabilities:
        prefix = (cap or "").split(".", 1)[0]
        if prefix in _CAPABILITY_PREFIX_TO_ARCHETYPE:
            return _CAPABILITY_PREFIX_TO_ARCHETYPE[prefix]
    return ""

# ── Capability ──────────────────────────────────────────────────────────────


class Capability(BaseModel):
    """A named capability an agent can perform."""

    model_config = ConfigDict(frozen=True)

    name: str
    description: str = ""


# ── Display name validation ─────────────────────────────────────────────────

# System-agent persona names: "An " + 1..3 capitalised words. Vietnamese
# diacritics are allowed in the words (e.g. "An Tóm Lược", "An Trích Xuất",
# "An Phân Loại", "An Tính Thành Tiền") — the earlier ASCII-only `[A-Z][a-z]+`
# pattern wrongly rejected the project's own pure-LLM personas (W4) and the builtin
# usecase teams, which always used diacritic multi-word names. The structure stays
# strict ("An " prefix + capitalised words) so a lowercase/free-form name is still
# rejected. \w under re.UNICODE matches Vietnamese letters; each word must start
# with an uppercase letter (the regex range [À-Ỹ] also spans lowercase
# codepoints, so _validate_display_name additionally isupper()-checks each
# word's first letter — `re` alone can't express Unicode-uppercase).
_SYSTEM_AGENT_PATTERN = re.compile(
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
    if not _SYSTEM_AGENT_PATTERN.match(name) or not all(
        word[0].isupper() for word in name.split(" ")[1:]
    ):
        raise ValueError(
            f"display_name '{name}' does not match the persona naming rule "
            f"('An ' + 1..3 capitalised words, diacritics allowed) and is not "
            f"in the whitelist"
        )
    return name


# ── AgentSpec ───────────────────────────────────────────────────────────────


class AgentSpec(BaseModel):
    """Full specification of a registered agent."""

    model_config = ConfigDict(arbitrary_types_allowed=True)

    agent_id: str
    capabilities: list[Capability] = Field(default_factory=list)
    owner_role: str = ""
    version: str = "0.1.0"
    status: str = "active"
    display_name: str = ""
    risk_level: Literal["normal", "sensitive", "risky_action"] = "normal"
    #: The agent's archetype (spec persona-inherits-archetype). Auto-derived from
    #: kind+capabilities when not given (T-3 backfill), so every legacy agent carries
    #: one for I-persona. Empty only for infra/coordination agents (workflow runtime,
    #: enterprise orchestrator) with no transform-archetype.
    archetype: str = ""

    @field_validator("display_name")
    @classmethod
    def check_display_name(cls, v: str) -> str:
        if not v:
            return v  # Allow empty for bootstrap agents without display_name
        return _validate_display_name(v)

    @model_validator(mode="after")
    def _derive_archetype(self) -> "AgentSpec":
        if not self.archetype:
            self.archetype = archetype_for_agent([c.name for c in self.capabilities])
        return self


# ── AgentRegistry ───────────────────────────────────────────────────────────


class AgentRegistry:
    """In-memory agent registry with DB persistence (write-through on register)."""

    def __init__(self) -> None:
        self._agents: dict[str, AgentSpec] = {}
        self._store: Any = None

    def set_store(self, store: Any) -> None:
        """Attach a Store instance for DB persistence."""
        self._store = store

    def register(self, spec: AgentSpec) -> None:
        """Register an agent spec. Validates display_name uniqueness."""
        if spec.display_name:
            # Case-insensitive uniqueness check
            lower_name = spec.display_name.lower()
            for existing in self._agents.values():
                if (
                    existing.agent_id != spec.agent_id
                    and existing.display_name.lower() == lower_name
                ):
                    raise ValueError(
                        f"display_name '{spec.display_name}' conflicts with "
                        f"existing agent '{existing.agent_id}'"
                    )
        self._agents[spec.agent_id] = spec

    def lookup(self, agent_id: str) -> Optional[AgentSpec]:
        """Lookup agent by ID. Returns None if not found."""
        return self._agents.get(agent_id)

    def find_by_capability(self, name: str) -> list[AgentSpec]:
        """Find all agents that declare a given capability name."""
        return [
            spec
            for spec in self._agents.values()
            if any(c.name == name for c in spec.capabilities)
        ]

    def find_by_activity(self, activity_name: str) -> Optional[AgentSpec]:
        """Find agent by activity name (backward-compat for v1 templates)."""
        for spec in self._agents.values():
            if any(c.name == activity_name for c in spec.capabilities):
                return spec
        return None

    def is_available(self, agent_id: str) -> bool:
        """Check if agent is registered and active."""
        spec = self._agents.get(agent_id)
        return spec is not None and spec.status == "active"

    def list_by_archetype(self, archetype: str) -> list[AgentSpec]:
        """List all agents of a given archetype (AgentKind removed)."""
        return [s for s in self._agents.values() if s.archetype == archetype]

    def list_all(self) -> list[AgentSpec]:
        """Return all registered agent specs."""
        return list(self._agents.values())

    def save_to_db(self) -> None:
        """Persist current in-memory registry state to database."""
        if self._store is None:
            raise RuntimeError("No store attached — call set_store() first")
        with self._store._conn() as c:
            for spec in self._agents.values():
                self._store._exec(
                    c,
                    "INSERT INTO agents "
                    "(agent_id, display_name, archetype, owner_role, version, status, risk_level) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?) "
                    "ON CONFLICT (agent_id) DO UPDATE SET "
                    "display_name=?, archetype=?, owner_role=?, version=?, status=?, risk_level=?",
                    (
                        spec.agent_id,
                        spec.display_name,
                        spec.archetype,
                        spec.owner_role,
                        spec.version,
                        spec.status,
                        spec.risk_level,
                        spec.display_name,
                        spec.archetype,
                        spec.owner_role,
                        spec.version,
                        spec.status,
                        spec.risk_level,
                    ),
                )
                # Sync capabilities
                self._store._exec(
                    c,
                    "DELETE FROM agent_capabilities WHERE agent_id=?",
                    (spec.agent_id,),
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
                        "INSERT INTO agent_capabilities (agent_id, capability_name, priority) "
                        "VALUES (?, ?, ?)",
                        (spec.agent_id, cap.name, i),
                    )

    def load_from_db(self) -> None:
        """Load agent specs from database into in-memory registry.

        The in-memory registry is a MIRROR of the DB (the runtime source of
        truth, config-sot-migration P2 / bug B2): rebuild it from scratch so an
        agent deleted from the DB (or a stale entry left by a prior fallback
        boot) does not linger as a ghost. We materialise the new set in a local
        dict first and only swap it in once the load fully succeeds, so a load
        that raises part-way leaves the previous registry intact (fail-safe —
        never blow away a populated registry on a transient read error).
        """
        if self._store is None:
            raise RuntimeError("No store attached — call set_store() first")
        with self._store._conn() as c:
            rows = self._store._fetchall(c, "SELECT * FROM agents")
        loaded: dict[str, AgentSpec] = {}
        for row in rows:
            r = as_dict(row)
            # TD-0160: fail-PER-RECORD, not fail-ALL. A single DB row that violates a
            # model rule (e.g. a persona whose ``display_name`` predates/deviates from
            # the "'An ' + 1..3 capitalised words" naming rule) used to raise out of
            # this loop → the ENTIRE roster load aborted → ``seed_and_load_registry``
            # silently fell back to the hardcoded roster (WARNING only), so every
            # admin-created / legacy agent vanished from the live registry. Now the
            # offending row is SKIPPED + logged and the rest of the roster still loads.
            # Only MODEL-validation faults are skipped here; an infra read error
            # (``_fetchall`` raising) still propagates so the atomic swap below is not
            # reached and a populated registry is never wiped on a transient DB error.
            try:
                caps: list[Capability] = []
                with self._store._conn() as c:
                    cap_rows = self._store._fetchall(
                        c,
                        "SELECT ac.capability_name, c.description "
                        "FROM agent_capabilities ac "
                        "LEFT JOIN capabilities c ON c.name = ac.capability_name "
                        "WHERE ac.agent_id=? ORDER BY ac.priority",
                        (r["agent_id"],),
                    )
                for cr in cap_rows:
                    crd = as_dict(cr)
                    caps.append(
                        Capability(name=crd["capability_name"], description=crd.get("description") or "")
                    )
                # The `archetype` column holds the archetype (AgentKind removed; column
                # renamed kind→archetype). A stray retired-kind value is normalised +
                # warned (guarded fallback); an already-archetype value passes through.
                archetype = _normalize_to_archetype(r.get("archetype"))
                spec = AgentSpec(
                    agent_id=r["agent_id"],
                    archetype=archetype,
                    capabilities=caps,
                    owner_role=r.get("owner_role", ""),
                    version=r.get("version", "0.1.0"),
                    status=r.get("status", "active"),
                    display_name=r.get("display_name", ""),
                    risk_level=r.get("risk_level", "normal"),
                )
            except (ValidationError, ValueError) as exc:  # TD-0160
                logger.warning(
                    "agent registry: SKIPPING invalid DB row agent_id=%r — %s. "
                    "Loading the remaining agents (fail-per-record, not fail-all); "
                    "fix or whitelist this row so it re-appears.",
                    r.get("agent_id"), exc,
                )
                continue
            loaded[spec.agent_id] = spec
        # Atomic swap: only replace the live set after the load loop completed (a
        # skipped invalid row does not abort it — TD-0160).
        self._agents = loaded


# ── Singleton + bootstrap ───────────────────────────────────────────────────

agent_registry = AgentRegistry()

_BOOTSTRAP = [
    AgentSpec(
        agent_id="human_approver",
        archetype="approval",
        capabilities=[Capability(name="approve", description="Human approval decision")],
        owner_role="finance.tax_lead",
    ),
    AgentSpec(
        agent_id="ai_reasoning",
        archetype="narrative",
        capabilities=[Capability(name="map_columns", description="AI column mapping suggestion")],
        owner_role="platform.ai",
    ),
    AgentSpec(
        agent_id="api_service",
        archetype="action",
        capabilities=[Capability(name="fetch_tax_data", description="Fetch data from tax portals")],
        owner_role="platform.integrations",
    ),
    AgentSpec(
        agent_id="data_transform",
        archetype="transform",
        capabilities=[Capability(name="transform", description="Data transformation")],
        owner_role="platform.data",
    ),
    AgentSpec(
        agent_id="automation_browser",
        archetype="fetch",
        capabilities=[Capability(name="browser_fetch", description="Automated browser interaction")],
        owner_role="platform.automation",
    ),
    AgentSpec(
        agent_id="workflow_runtime",
        archetype="",  # infra coordinator (I-persona-exempt)
        capabilities=[Capability(name="orchestrate", description="Workflow step orchestration")],
        owner_role="platform.runtime",
    ),
    AgentSpec(
        agent_id="governance_policy",
        archetype="approval",
        capabilities=[Capability(name="policy_check", description="Pre-action policy evaluation")],
        owner_role="platform.governance",
    ),
]

for _spec in _BOOTSTRAP:
    agent_registry.register(_spec)
