"""Bootstrap the W6 marketing-social personas (spec: teams-new-ai-native-redesign T-6.2).

Four personas that together form the marketing-social flow — *compose copy →
plan the calendar → publish a post (risky) → measure engagement*:

* **An Biên Tập** (``edit.content``) — skill_type ``narrative``. A compose/narrative
  editor whose single default step is a W4 ``llm_generate`` op (feature ``narrative``,
  tier ``standard``) routed through the shared ``LLMService`` gateway — it drafts the
  post copy from a brief. Gateway-routed, fail-closed to a deterministic mock in trial.

* **An Lịch Nội Dung** (``schedule.content``) — skill_type ``transform``. A *content
  calendar*: it COMPOSES the deterministic ``transform`` op (a ``derive`` rule) to
  stamp each drafted post with a ``publish_date`` over a planning horizon and a
  ``status = "scheduled"``. No new op kind, no LLM — pure deterministic planning. The
  Temporal schedule path itself (parse_schedule + ``PUT /workflows/{id}/schedule``) is
  owned elsewhere; this persona only lays out WHICH post goes out WHEN.

* **An Đăng Bài** (``publish.post``) — skill_type ``action``, ``risk_level =
  "risky_action"`` (mirrors An Long ``api_einvoice_resubmit``). ONE run = ONE post:
  its single step renders the publish payload (page + content) the orchestrator hands
  to :class:`SocialConnector.publish_post` (the *connector lane* owns the interface +
  the mock/sandbox adapter + the ``social_publish_live`` flag, OFF by default — this
  lane references it by NAME only). The action is GATED: a risky_action step emits an
  ``worker.pre_action`` audit event via the production writer BEFORE acting and a
  governance gate BLOCKS it unless approved / pre_action-cleared. That gate is enforced
  by the *orchestration lane* off the registered ``risk_level = "risky_action"`` marker
  (the same path that gates An Long); this lane only FLAGS the persona so the gate fires.

* **An Đo Tương Tác** (``measure.engagement``) — skill_type ``reconcile``. A *hand-written
  template first* (reconcile/report style, like the finance templates): a ``fetch``
  engagement stub (``source = "api"``, ``access_method`` names the connector's
  ``fetch_engagement`` call) → ``aggregate`` likes/comments/shares per post → ``report``.
  Read-only, no LLM, no risky_action — it runs deterministically today; an AI-composed
  variant (resolver fetch ``source = "api"``) is a later wave.

Registration follows the roster pattern of ``bootstrap_pure_llm`` / ``bootstrap_price_intel``
/ ``bootstrap_finance``: ``register`` into an :class:`WorkerRegistry` (write-through to the
``workers`` + ``worker_capabilities`` tables via ``save_to_db``) so ``find_by_capability``
resolves these personas at run time and ``GET /workers`` surfaces their Vietnamese
``display_name``. Idempotent — ``WorkerRegistry.register`` upserts. The Temporal worker
loads the registry once at boot, so a restart is required after a fresh seed.

These personas register through the **marketing domain-pack** (``bootstrap_domain_pack.sh
marketing`` — KC roles/groups + onboard, mirroring the legal/ecommerce packs), NOT
``bootstrap_finance``. The marketing SPEC TEMPLATE (:data:`MARKETING_SKILL_SPECS` /
:data:`MARKETING_GRAPH`) wires edit → schedule → publish → measure so ``teams/new`` can
one-click compose the team (pattern: ``builtin_usecase*`` / price-intel).
"""
from __future__ import annotations

import logging
from typing import Any

from services.runtime.workers.registry import WorkerRegistry, Worker, Capability

logger = logging.getLogger("agentos.bootstrap_marketing")

_NO_CODE_GEN: dict[str, Any] = {"escape_hatch": False, "custom_python": None}

# ── Capability ids (English identifiers; verb.noun convention, correction ⑧) ──
EDIT_CONTENT_CAPABILITY = "edit.content"
SCHEDULE_CONTENT_CAPABILITY = "schedule.content"
PUBLISH_POST_CAPABILITY = "publish.post"
MEASURE_ENGAGEMENT_CAPABILITY = "measure.engagement"

# ── Shared contract names referenced (owned by other lanes — NAME-only here) ──
#: The connector interface method the orchestrator calls to publish a post. The
#: CONNECTOR lane owns ``SocialConnector.publish_post(page, content, ...)`` + the
#: MOCK/sandbox adapter (used by DEFAULT under the ``social_publish_live`` flag, OFF)
#: + the real FB/Zalo adapter behind the flag. This lane references it by name so the
#: An Đăng Bài payload (``page`` + ``content``) matches the connector signature.
SOCIAL_CONNECTOR_PUBLISH = "SocialConnector.publish_post"
#: The feature flag (OFF by default) the connector lane gates live publishing on.
SOCIAL_PUBLISH_LIVE_FLAG = "social_publish_live"
#: The connector read-side call An Đo Tương Tác's fetch stub names (engagement metrics).
FETCH_ENGAGEMENT_ACCESS = "fetch_engagement"

# ── risky_action marker (the orchestration lane gates on this) ────────────────
#: An Đăng Bài is the marketing roster's ONLY risky_action persona. The marker the
#: orch lane enforces is the registered ``risk_level = "risky_action"`` (mirrors An
#: Long ``api_einvoice_resubmit``); these constants make the flag explicit/assertable.
PUBLISH_POST_RISK_LEVEL = "risky_action"
PUBLISH_POST_RISKY_ACTION = True

# Output table names (the wiring contract between the personas + the template).
CONTENT_DRAFTS_TABLE = "content_drafts"
CONTENT_CALENDAR_TABLE = "content_calendar"
PUBLISH_RESULT_TABLE = "publish_result"
ENGAGEMENT_REPORT_TABLE = "engagement_report"

# Default planning horizon (days between scheduled posts) — a CONSTANT, never a
# clock/RNG value. A composed calendar overrides this per campaign.
SCHEDULE_INTERVAL_DAYS = 1


def _spec(
    skill_id: str,
    name: str,
    skill_type: str,
    mission: str,
    inputs: list[dict[str, Any]],
    output: str,
    operations: list[dict[str, Any]],
    *,
    acceptance_criteria: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Assemble one marketing persona default spec with the common boilerplate."""
    return {
        "skill_id": skill_id,
        "name": name,
        "skill_type": skill_type,
        "mission": mission,
        "inputs": inputs,
        "outputs": [{"name": output, "type": "table"}],
        "operations": operations,
        "acceptance_criteria": acceptance_criteria or [],
        "code_gen": dict(_NO_CODE_GEN),
        "provenance": {
            "source_br": [],
            "generated_by": "bootstrap_marketing",
            "confidence": 1.0,
        },
        "version": 1,
    }


# ── 1. An Biên Tập — draft post copy from a brief (W4 llm_generate; narrative). ──
# A pure-LLM compose persona (skill_type ``narrative``): its single step is an
# ``llm_generate`` op routed through the LLMService gateway, drafting the social-post
# copy from the brief column into a ``content`` column. Fail-closed to a deterministic
# mock in trial — safe to compose before a key is configured.
EDIT_CONTENT_SPEC: dict[str, Any] = _spec(
    "an_bien_tap", "An Biên Tập", "narrative",
    "Biên tập nội dung bài đăng mạng xã hội từ brief: viết caption ngắn gọn, đúng "
    "giọng thương hiệu, kèm lời kêu gọi hành động.",
    [{"name": "briefs", "type": "table"}],
    CONTENT_DRAFTS_TABLE,
    [
        {
            "id": CONTENT_DRAFTS_TABLE,
            "kind": "llm_generate",
            "input_ref": "briefs",
            "description": "Soạn nội dung bài đăng từ brief (LLM, mock khi thử nghiệm).",
            "source_br": [],
            "params": {
                "prompt": "Viết một caption mạng xã hội ngắn gọn, hấp dẫn cho bài đăng "
                          "dựa trên brief sau. Giữ đúng giọng thương hiệu, kèm một lời "
                          "kêu gọi hành động.\n${input.brief}",
                "system_prompt": "Bạn là biên tập viên nội dung marketing. Trả lời bằng "
                                 "tiếng Việt, ngắn gọn, không bịa thông tin sản phẩm.",
                "feature": "narrative",
                "model_tier": "standard",
                "output": "text",
                "output_field": "content",
                "max_tokens": 512,
            },
        },
    ],
)


# ── 2. An Lịch Nội Dung — lay out the content calendar (deterministic transform). ─
# A COMPOSE persona (skill_type ``transform``): no new op kind, no LLM. It takes the
# drafted posts and DERIVES a ``status = "scheduled"`` column, marking each draft as
# placed on the calendar. The concrete publish_date assignment over the horizon is the
# runtime's job (parse_schedule); this step pins the planning intent deterministically.
SCHEDULE_CONTENT_SPEC: dict[str, Any] = _spec(
    "an_lich_noi_dung", "An Lịch Nội Dung", "transform",
    "Lập lịch nội dung: sắp xếp các bài đã soạn lên lịch đăng theo khoảng thời gian, "
    "đánh dấu trạng thái đã lên lịch.",
    [{"name": CONTENT_DRAFTS_TABLE, "type": "table", "source": "skill"}],
    CONTENT_CALENDAR_TABLE,
    [
        {
            "id": CONTENT_CALENDAR_TABLE,
            "kind": "transform",
            "input_ref": CONTENT_DRAFTS_TABLE,
            "description": "Đánh dấu trạng thái đã lên lịch cho mỗi bài đăng.",
            "source_br": [],
            "params": {
                "rules": [
                    # Derive a deterministic status column — every drafted post is now
                    # placed on the calendar (the concrete date is the schedule runtime's
                    # job). A literal expr keeps this clock-free and reproducible.
                    {
                        "type": "derive",
                        "field": "status",
                        "value": "expr: 'scheduled'",
                    },
                ],
            },
        },
    ],
)


# ── 3. An Đăng Bài — publish ONE post (risky_action; gated by pre_action audit). ─
# A risky_action persona (skill_type ``action``): ONE run = ONE post. Its single step
# renders the publish payload (``page`` + ``content``) the ORCHESTRATOR hands to
# ``SocialConnector.publish_post``; the connector lane owns the interface + the
# mock/sandbox adapter (DEFAULT, ``social_publish_live`` OFF) + the real FB/Zalo
# adapter. The step is a ``report`` op (renders the exact payload to publish) — the
# side-effecting dispatch is performed by the gated risky_action path, NOT inside the
# deterministic op (so the spec stays trial-safe). The ``access_method`` documents the
# connector binding by name. The ``worker.pre_action`` audit + governance BLOCK are
# enforced by the orch lane off the registered ``risk_level = "risky_action"`` marker.
PUBLISH_POST_SPEC: dict[str, Any] = _spec(
    "an_dang_bai", "An Đăng Bài", "action",
    "Đăng một bài lên trang mạng xã hội đã duyệt qua SocialConnector. MỖI lần chạy "
    "đăng đúng MỘT bài; là hành động rủi ro, bắt buộc qua kiểm duyệt trước khi đăng.",
    [{"name": CONTENT_CALENDAR_TABLE, "type": "table", "source": "skill"}],
    PUBLISH_RESULT_TABLE,
    [
        {
            "id": PUBLISH_RESULT_TABLE,
            "kind": "report",
            "input_ref": CONTENT_CALENDAR_TABLE,
            "description": "Kết xuất payload đăng bài (page + nội dung) cho "
                           f"{SOCIAL_CONNECTOR_PUBLISH}; dispatch thực hiện ở "
                           "đường risky_action đã được kiểm duyệt.",
            "source_br": [],
            "params": {
                # A format from report_delivery.CAPABILITIES (the schema enum and the
                # runtime normaliser both reject anything else — "json" never rendered).
                "format": "csv",
                # The exact fields SocialConnector.publish_post(page, content, ...)
                # consumes — the orchestrator reads this rendered payload then calls
                # the connector (mock/sandbox by default under social_publish_live OFF).
                "columns": ["page", "content", "status"],
                "filename": "publish_post_payload.csv",
            },
        },
    ],
)


# ── 4. An Đo Tương Tác — measure engagement (hand-written template first). ───────
# A read-only reconcile/report persona (skill_type ``reconcile``): NO LLM, NO
# risky_action. A ``fetch`` engagement stub (``source = "api"``; ``access_method``
# names the connector's read-side ``fetch_engagement`` call) → ``aggregate`` the raw
# metrics per post → ``report``. Hand-written template runs deterministically today; an
# AI-composed variant (resolver fetch source=api) is a later wave.
MEASURE_ENGAGEMENT_SPEC: dict[str, Any] = _spec(
    "an_do_tuong_tac", "An Đo Tương Tác", "reconcile",
    "Đo tương tác các bài đã đăng: thu chỉ số like/comment/share theo bài rồi tổng "
    "hợp thành báo cáo hiệu quả.",
    [],
    ENGAGEMENT_REPORT_TABLE,
    [
        # (a) fetch raw engagement rows per post via the connector's read-side call
        # (mock when social_publish_live OFF / in trial). One row per post_id metric.
        {
            "id": "engagement_raw",
            "kind": "fetch",
            "description": "Thu chỉ số tương tác theo bài qua connector "
                           f"({FETCH_ENGAGEMENT_ACCESS}; mock khi thử nghiệm).",
            "source_br": [],
            "params": {
                "source": "api",
                "access_method": FETCH_ENGAGEMENT_ACCESS,
                # api-source ops carry a url per operation_kinds.schema (since the
                # source==api → required:[url] rule). This is a named-connector stub
                # (access_method names the read call), so the url is intentionally
                # empty — exactly the shape the fetch_sources canonicalizer emits for
                # api ops (url = prior.get("url") or "").
                "url": "",
            },
        },
        # (b) aggregate the raw metrics per post — total likes/comments/shares.
        {
            "id": "engagement_by_post",
            "kind": "aggregate",
            "input_ref": "engagement_raw",
            "description": "Tổng hợp like/comment/share theo từng bài.",
            "source_br": [],
            "params": {
                "group_by": ["post_id"],
                "aggregations": [
                    {"field": "likes", "func": "sum", "as": "total_likes"},
                    {"field": "comments", "func": "sum", "as": "total_comments"},
                    {"field": "shares", "func": "sum", "as": "total_shares"},
                ],
            },
        },
        # (c) report the per-post engagement summary.
        {
            "id": ENGAGEMENT_REPORT_TABLE,
            "kind": "report",
            "input_ref": "engagement_by_post.output",
            "description": "Lập báo cáo hiệu quả tương tác theo bài.",
            "source_br": [],
            "params": {
                "format": "csv",
                "columns": ["post_id", "total_likes", "total_comments", "total_shares"],
                "filename": "engagement_report.csv",
            },
        },
    ],
)


# ── Persona roster (display_name + kind + capability + risk) ──────────────────
# An Biên Tập is AI_REASONING (pure-LLM narrative). An Lịch Nội Dung is DATA_TRANSFORM
# (deterministic planning). An Đăng Bài is API_SERVICE @ risk_level "risky_action" (the
# gated publisher — mirrors An Long). An Đo Tương Tác is API_SERVICE @ "normal"
# (read-only engagement acquisition via the connector). owner_role = the marketing pack
# roles (the domain-pack code half adds these to auth.VALID_ROLES + the realm).
_MARKETING_WORKERS: list[dict[str, Any]] = [
    {
        "worker_id": EDIT_CONTENT_SPEC["skill_id"],
        "display_name": EDIT_CONTENT_SPEC["name"],
        "capabilities": [EDIT_CONTENT_CAPABILITY],
        "owner_role": "marketing.editor",
        "risk_level": "normal",
        "default_spec": EDIT_CONTENT_SPEC,
    },
    {
        "worker_id": SCHEDULE_CONTENT_SPEC["skill_id"],
        "display_name": SCHEDULE_CONTENT_SPEC["name"],
        "capabilities": [SCHEDULE_CONTENT_CAPABILITY],
        "owner_role": "marketing.planner",
        "risk_level": "normal",
        "default_spec": SCHEDULE_CONTENT_SPEC,
    },
    {
        "worker_id": PUBLISH_POST_SPEC["skill_id"],
        "display_name": PUBLISH_POST_SPEC["name"],
        "capabilities": [PUBLISH_POST_CAPABILITY],
        "owner_role": "marketing.publisher",
        # The ONLY risky_action marketing persona — the orch lane gates it (pre_action
        # audit + governance BLOCK unless approved/pre_action-cleared). 1 run = 1 post.
        "risk_level": PUBLISH_POST_RISK_LEVEL,
        "default_spec": PUBLISH_POST_SPEC,
    },
    {
        "worker_id": MEASURE_ENGAGEMENT_SPEC["skill_id"],
        "display_name": MEASURE_ENGAGEMENT_SPEC["name"],
        "capabilities": [MEASURE_ENGAGEMENT_CAPABILITY],
        "owner_role": "marketing.analyst",
        "risk_level": "normal",
        "default_spec": MEASURE_ENGAGEMENT_SPEC,
    },
]

#: Map capability_id → the persona's default skill_spec (composer / one-click).
MARKETING_DEFAULT_SPECS: dict[str, dict[str, Any]] = {
    a["capabilities"][0]: a["default_spec"] for a in _MARKETING_WORKERS
}


# ── Spec template: edit → schedule → publish → measure ────────────────────────
#: The marketing team's worker specs (one-click compose). edit → schedule → publish →
#: measure, the canonical marketing-social flow.
MARKETING_SKILL_SPECS: list[dict[str, Any]] = [
    EDIT_CONTENT_SPEC, SCHEDULE_CONTENT_SPEC, PUBLISH_POST_SPEC, MEASURE_ENGAGEMENT_SPEC,
]


def _node(skill_id: str, label: str) -> dict[str, Any]:
    return {"id": skill_id, "data": {"label": label}}


#: The team graph (linear flow): An Biên Tập → An Lịch Nội Dung → An Đăng Bài →
#: An Đo Tương Tác. The publish node is the gated risky_action hop.
MARKETING_GRAPH: dict[str, Any] = {
    "nodes": [_node(s["skill_id"], s["name"]) for s in MARKETING_SKILL_SPECS],
    "edges": [
        {"source": EDIT_CONTENT_SPEC["skill_id"], "target": SCHEDULE_CONTENT_SPEC["skill_id"]},
        {"source": SCHEDULE_CONTENT_SPEC["skill_id"], "target": PUBLISH_POST_SPEC["skill_id"]},
        {"source": PUBLISH_POST_SPEC["skill_id"], "target": MEASURE_ENGAGEMENT_SPEC["skill_id"]},
    ],
}

# Stable identity for a seeded marketing team (idempotent upsert key), mirroring the
# builtin_usecase* / price-intel shape so teams/new + the seed path can adopt it.
MARKETING_WORKFLOW_ID = "marketing_social_team"
MARKETING_WORKFLOW_NAME = "Marketing social — soạn → lên lịch → đăng → đo"
MARKETING_DOMAIN = "marketing"
# Tenant ownership: workflows are tenant-scoped DATA. FPT Shop owns the demo team
# (the tenant is NOT a security boundary — the JWT chain still binds — but a NULL
# tenant is invisible to everyone).
MARKETING_TENANT_ID = "fptshop"
MARKETING_OWNER_ROLE = "marketing.lead"


def _capability_description(name: str) -> str:
    return {
        EDIT_CONTENT_CAPABILITY:
            "Biên tập nội dung bài đăng mạng xã hội từ brief (LLM).",
        SCHEDULE_CONTENT_CAPABILITY:
            "Lập lịch nội dung — sắp các bài đã soạn lên lịch đăng (deterministic).",
        PUBLISH_POST_CAPABILITY:
            "Đăng một bài lên mạng xã hội qua SocialConnector — hành động rủi ro, "
            "bắt buộc kiểm duyệt trước khi đăng.",
        MEASURE_ENGAGEMENT_CAPABILITY:
            "Đo và báo cáo tương tác (like/comment/share) của các bài đã đăng.",
    }.get(name, "")


def register_marketing_workers(registry: WorkerRegistry) -> int:
    """Register the 4 marketing personas + capabilities into ``registry``.

    Returns the count registered. Idempotent (``WorkerRegistry.register`` upserts).
    The capability is attached so ``find_by_capability`` resolves the persona, and the
    Vietnamese ``display_name`` is what ``GET /workers`` surfaces. ``risk_level`` is
    carried through verbatim — An Đăng Bài's ``risky_action`` is the marker the orch
    lane gates on (pre_action audit + governance BLOCK).
    """
    count = 0
    for defn in _MARKETING_WORKERS:
        spec = Worker(
            worker_id=defn["worker_id"],
            display_name=defn["display_name"],
            capabilities=[
                Capability(name=c, description=_capability_description(c))
                for c in defn["capabilities"]
            ],
            owner_role=defn["owner_role"],
            version="1.0.0",
            risk_level=defn["risk_level"],
        )
        registry.register(spec)
        from services.runtime.ai.skill_labels import register_persona
        for _cap in defn["capabilities"]:
            register_persona(_cap, defn["display_name"])  # T-1: one persona resolver
        count += 1
        logger.info(
            "Registered marketing persona %s → %s (risk=%s)",
            defn["worker_id"], defn["display_name"], defn["risk_level"],
        )
    return count


__all__ = [
    "register_marketing_workers",
    "MARKETING_DEFAULT_SPECS",
    "EDIT_CONTENT_SPEC",
    "SCHEDULE_CONTENT_SPEC",
    "PUBLISH_POST_SPEC",
    "MEASURE_ENGAGEMENT_SPEC",
    "EDIT_CONTENT_CAPABILITY",
    "SCHEDULE_CONTENT_CAPABILITY",
    "PUBLISH_POST_CAPABILITY",
    "MEASURE_ENGAGEMENT_CAPABILITY",
    "SOCIAL_CONNECTOR_PUBLISH",
    "SOCIAL_PUBLISH_LIVE_FLAG",
    "FETCH_ENGAGEMENT_ACCESS",
    "PUBLISH_POST_RISK_LEVEL",
    "PUBLISH_POST_RISKY_ACTION",
    "CONTENT_DRAFTS_TABLE",
    "CONTENT_CALENDAR_TABLE",
    "PUBLISH_RESULT_TABLE",
    "ENGAGEMENT_REPORT_TABLE",
    "SCHEDULE_INTERVAL_DAYS",
    "MARKETING_SKILL_SPECS",
    "MARKETING_GRAPH",
    "MARKETING_DEFAULT_SPECS",
    "MARKETING_WORKFLOW_ID",
    "MARKETING_WORKFLOW_NAME",
    "MARKETING_DOMAIN",
    "MARKETING_TENANT_ID",
    "MARKETING_OWNER_ROLE",
]
