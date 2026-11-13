"""REST API routes for CASAN Diagnostic Tool (WS 2.11).

Endpoints:
- GET  /diagnostic/questions — return 40-question bank
- POST /diagnostic/score — compute per-axis scores + overall + recommendations

Registered WITHOUT ``/api`` (the ingress strips it — rules §5.6, TD-0561); callers
reach them at ``/api/diagnostic/...`` from outside.
"""
from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from .auth import current_principal

logger = logging.getLogger(__name__)

# Auth-default-deny (CLAUDE.md §4.1): the CASAN diagnostic is an internal self-assessment,
# not a public endpoint — require an authenticated principal (was previously gate-free).
router = APIRouter(
    prefix="/diagnostic", tags=["diagnostic"],
    dependencies=[Depends(current_principal)],
)

_QUESTIONS_PATH = Path(__file__).parent / "data" / "diagnostic_questions.json"
_questions_cache: dict[str, Any] | None = None


def _load_questions() -> dict[str, Any]:
    global _questions_cache
    if _questions_cache is None:
        _questions_cache = json.loads(_QUESTIONS_PATH.read_text(encoding="utf-8"))
    return _questions_cache


# ── Models ──────────────────────────────────────────────────────────────────


class AnswerItem(BaseModel):
    question_id: str
    score: int = Field(ge=1, le=5)


class ScoreRequest(BaseModel):
    answers: list[AnswerItem]
    organization_name: str = ""


class AxisScore(BaseModel):
    axis: str
    score: float
    level: int
    recommendation: str


class ScoreResponse(BaseModel):
    organization_name: str
    overall_score: float
    overall_level: int
    axis_scores: list[AxisScore]
    recommendations: list[str]


# ── Scoring logic ───────────────────────────────────────────────────────────

AXIS_RECOMMENDATIONS = {
    "Architecture": {
        1: "Bắt đầu containerize workloads và thiết lập CI/CD pipeline cơ bản cho AI services.",
        2: "Triển khai Kubernetes với auto-scaling; thêm observability stack (metrics + traces + logs).",
        3: "Implement multi-tenant isolation, GitOps, và canary deployments.",
        4: "Thêm self-healing, anomaly detection, và auto-remediation capabilities.",
        5: "Duy trì và chia sẻ best practices; mentor các đơn vị khác.",
    },
    "Data": {
        1: "Xây dựng data catalog và bắt đầu track data lineage cho AI pipelines.",
        2: "Implement data quality rules tự động và PII detection cơ bản.",
        3: "Triển khai end-to-end lineage tracking và knowledge base với RAG.",
        4: "Thêm ML-based anomaly detection, auto-quarantine, và freshness SLA.",
        5: "Duy trì data excellence; contribute data standards cho industry.",
    },
    "Worker & Tool": {
        1: "Thiết lập worker registry và bắt đầu document worker capabilities.",
        2: "Implement tool calling framework với basic permissions và audit logging.",
        3: "Thêm worker memory system, multi-worker patterns, và eval framework.",
        4: "Implement sandbox isolation, dynamic capability negotiation, và cost optimization.",
        5: "Self-evolving workers với continuous learning và marketplace.",
    },
    "Orchestration": {
        1: "Chuyển từ cron jobs sang durable workflow engine (Temporal/tương đương).",
        2: "Thêm visual workflow builder và basic scheduling.",
        3: "Implement HITL approval gates, event-driven triggers, và error compensation.",
        4: "Thêm NL copilot cho workflow creation, risk-based HITL, và auto-escalation.",
        5: "Self-optimizing orchestration với adaptive routing và predictive scaling.",
    },
    "Governance": {
        1: "Define AI policy framework và bắt đầu document AI Delegation levels.",
        2: "Implement policy-as-code enforcement và basic risk register.",
        3: "Triển khai compliance tracking (ISO 42001/OWASP) với evidence collection.",
        4: "Thêm continuous compliance, auto-evidence, và prompt injection defense.",
        5: "Adaptive governance per industry vertical; contribute to standards bodies.",
    },
    "Roles": {
        1: "Identify và recruit AI-specialized roles (AgentOS Engineer, Validator).",
        2: "Define RBAC matrix và bắt đầu training program.",
        3: "Implement BMAD model, certification tracks, và internal audit capability.",
        4: "Full team với career paths, quarterly drills, và continuous learning.",
        5: "Expert-level architects; thought leadership; community of practice.",
    },
    "Process": {
        1: "Document standardized AI development lifecycle.",
        2: "Implement incident management và basic change management cho AI.",
        3: "Thêm automated quality gates, impact analysis, và retrospectives.",
        4: "Continuous improvement loop với real-time metrics và auto-insights.",
        5: "Self-service customer onboarding; process tự tối ưu.",
    },
    "Outcomes": {
        1: "Thiết lập KPI dashboard đo business outcomes của AI.",
        2: "Define SLA cho AI services và bắt đầu track customer satisfaction.",
        3: "Package 2-3 self-running services (SKU) với formal SLA.",
        4: "5+ SKUs, outcome-based pricing, verified ROI case studies.",
        5: "Marketplace model; AI services là core revenue stream.",
    },
}


def _compute_scores(answers: list[AnswerItem]) -> ScoreResponse:
    """Compute per-axis and overall CASAN scores."""
    questions = _load_questions()
    q_map = {q["id"]: q for q in questions["questions"]}

    # Group scores by axis
    axis_totals: dict[str, list[int]] = {}
    for ans in answers:
        q = q_map.get(ans.question_id)
        if not q:
            continue
        axis = q["axis"]
        axis_totals.setdefault(axis, []).append(ans.score)

    # Compute per-axis
    axis_scores: list[AxisScore] = []
    all_scores: list[float] = []
    recommendations: list[str] = []

    for axis in questions["axes"]:
        scores = axis_totals.get(axis, [])
        if not scores:
            avg = 0.0
        else:
            avg = sum(scores) / len(scores)
        level = max(1, min(5, round(avg)))
        all_scores.append(avg)

        rec = AXIS_RECOMMENDATIONS.get(axis, {}).get(level, "")
        axis_scores.append(AxisScore(axis=axis, score=round(avg, 2), level=level, recommendation=rec))
        if level < 4:
            recommendations.append(f"[{axis}] {rec}")

    overall = sum(all_scores) / len(all_scores) if all_scores else 0.0
    overall_level = max(1, min(5, round(overall)))

    return ScoreResponse(
        organization_name="",
        overall_score=round(overall, 2),
        overall_level=overall_level,
        axis_scores=axis_scores,
        recommendations=recommendations[:5],  # top 5
    )


# ── Endpoints ───────────────────────────────────────────────────────────────


@router.get("/questions")
def get_questions() -> dict[str, Any]:
    """Return the 40-question diagnostic bank."""
    return _load_questions()


@router.post("/score", response_model=ScoreResponse)
def compute_score(req: ScoreRequest) -> ScoreResponse:
    """Compute CASAN diagnostic scores from answers."""
    if not req.answers:
        raise HTTPException(status_code=422, detail="answers must not be empty")
    if len(req.answers) > 40:
        raise HTTPException(status_code=422, detail="max 40 answers")
    result = _compute_scores(req.answers)
    result.organization_name = req.organization_name
    return result
