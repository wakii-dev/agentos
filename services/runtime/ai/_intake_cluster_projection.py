"""Project internal ER-1 mismatch clusters to the friendly portal §h.1 shape.

Split out of ``intake_from_columns.py`` (code-health size budget, TD-0368)."""

from __future__ import annotations

from typing import Any


def _project_cluster(cluster: Any) -> dict[str, Any] | None:
    """Project the internal ER-1 result to the stable, friendly portal §h.1 shape."""
    if not isinstance(cluster, dict):
        return None
    reason = str(cluster.get("reason_code") or "")
    evidence = cluster.get("evidence") if isinstance(cluster.get("evidence"), dict) else {}
    suggested = cluster.get("suggested_fix")
    if not reason or not isinstance(suggested, dict):
        return None
    column = str(evidence.get("column") or "cột kết quả")
    if reason == "systematic_ratio":
        ratio = evidence.get("ratio")
        ratio_text = f"{float(ratio) * 100:.2f}%" if isinstance(ratio, (int, float)) else "chưa rõ"
        message = f"Cột {column}: các dòng lệch đều theo tỉ lệ ≈ {ratio_text}."
    elif reason == "unmatched_key":
        message = (
            f"Thiếu {int(evidence.get('missing_count') or 0)} dòng, dư "
            f"{int(evidence.get('extra_count') or 0)} dòng — chưa ghép được khóa."
        )
    elif reason == "tolerance":
        message = f"Cột {column}: lệch nhỏ vượt ngưỡng."
    else:
        message = "Có một nhóm sai lệch cần kiểm tra lại cách xử lý dữ liệu."
    fix = {
        "op": str(suggested.get("op") or ""),
        "params": dict(suggested.get("params") or {}),
        "requires_user_input": bool(suggested.get("requires_user_input")),
    }
    if fix["requires_user_input"]:
        if fix["op"] == "derive":
            fix["params"] = {"field": str(evidence.get("column") or ""), "expr": "",
                             **fix["params"]}
        fix["input_hint"] = (
            "Nhập ngưỡng sai số."
            if reason == "tolerance" else "Nhập biểu thức/tỉ lệ cần áp."
        )
    return {
        "cluster_id": str(cluster.get("cluster_id") or ""),
        "reason_code": reason,
        "rows": list(cluster.get("rows") or []),
        "evidence": dict(evidence),
        "message": message,
        "suggested_fix": fix,
    }


def _project_clusters(raw: Any) -> list[dict[str, Any]]:
    return [projected for item in (raw if isinstance(raw, list) else [])
            if (projected := _project_cluster(item)) is not None]
