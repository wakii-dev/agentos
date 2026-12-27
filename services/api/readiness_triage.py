"""tk_845d625c0e (Demo Readiness P1) — intake readiness/risk triage.

Heuristics cục bộ (không LLM): risk score theo spec keywords/repo count/spec
độ dài; readiness derive từ intake validator (đã chạy intake_precheck trước).
RAI enrichment: fail-safe seam — AGENTOS_RAI_MCP_URL rỗng → tắt (demo bật qua
env); không build MCP client mới trong ticket này."""
from __future__ import annotations

from typing import Any

RISK_KEYWORDS = ("lỗi nghiêm", "crash", "data loss", "mất dữ liệu", "security",
                 "bảo mật", "deadline", "gấp", "urgently", "prod", "production",
                 "churn", " stall", "regression", "rollback")
RAI_SEAM_ENV = "AGENTOS_RAI_MCP_URL"


def _rai_seam_url() -> str:
    from services.api.config_tunables import get_env_value  # noqa: PLC0415 — tránh cycle

    return get_env_value(RAI_SEAM_ENV)


def risk_score(route: str, spec: str, repo_count: int) -> tuple[int, list[str]]:
    """0-100 + danh sách lý do. Heuristics: keyword + spec ngắn + multi-repo."""
    score = 0
    reasons: list[str] = []
    text = spec.lower()
    for kw in RISK_KEYWORDS:
        if kw in text:
            score += 20
            reasons.append(f"keyword: {kw}")
    if len(spec.strip()) < 200:
        score += 15
        reasons.append("spec ngắn (<200 ký tự)")
    if repo_count > 1:
        score += 15
        reasons.append("multi-repo")
    if route == "quickfix":
        score += 10
        reasons.append("quickfix (đúng phạm vi hẹp — chất lượng spec quan trọng)")
    return min(score, 100), reasons


def readiness_from_validator(missing: list[str]) -> str:
    """Readiness derive từ intake validator (nguồn G3 intake_precheck)."""
    return "needs_spec" if missing else "ready"


def rai_enrich_available() -> bool:
    """RAI demo seam — env rỗng → tắt (fail-safe, không build client mới)."""
    return bool(_rai_seam_url().strip())


def triage(route: str, spec: str, repo_count: int, spec_missing: list[str]) -> dict[str, Any]:
    score, reasons = risk_score(route, spec, repo_count)
    level = "high" if score >= 60 else ("medium" if score >= 30 else "low")
    return {
        "readiness": readiness_from_validator(spec_missing),
        "risk": {"score": score, "level": level, "reasons": reasons},
        "raiEnrichAvailable": rai_enrich_available(),
    }
