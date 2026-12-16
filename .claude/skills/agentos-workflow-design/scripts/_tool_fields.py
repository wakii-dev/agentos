"""Output fields AgentOS declares for each tool, against the fields a rule relies on (spec
agentos-process-design-skill R-21, #3234).

AgentOS drops a field a read tool returns when the tool's output schema does not declare it.
The source system and aegis may both return it and the rule still never sees it. So
``collect.py`` saves the declared fields (``GET /tools``) and ``check_api.py`` compares them
with ``brief.fields``. Pure.
"""

from __future__ import annotations

from typing import Any

TOOLS = "tools.json"
PREFIX = "mcp:"


def _paths(schema: Any, at: str = "") -> list[str]:
    if not isinstance(schema, dict):
        return []
    out: list[str] = []
    for name, sub in (schema.get("properties") or {}).items():
        here = f"{at}.{name}" if at else name
        out += [here, *_paths(sub, here)]
    if isinstance(schema.get("items"), dict):
        out += _paths(schema["items"], f"{at}[]")
    return out


def declared(tools: list[dict]) -> dict[str, list[str]]:
    """``{"<server>.<tool>": [field paths]}`` of the MCP tools of ``GET /tools``."""
    return {
        str(t["name"])[len(PREFIX) :]: _paths(t.get("output_schema"))
        for t in tools
        if str(t.get("name") or "").startswith(PREFIX)
    }


def gaps(fields: list[dict], known: dict[str, list[str]] | None) -> list[dict]:
    """A gap per field of the brief that AgentOS does not declare, or cannot tell."""
    out = []
    for f in fields:
        tool, name = f["tool"], f["field"]
        gap = {"layer": "tool", "step": None, "subject": f"{tool} · {name}"}
        paths = (known or {}).get(tool)
        if paths and any(p == name or p.rpartition(".")[2] == name for p in paths):
            continue
        if known and tool not in known:
            out.append(
                {
                    **gap,
                    "status": "missing",
                    "owner": "mcp_team",
                    "evidence": f"Tài khoản này không thấy tool {tool} trên AgentOS.",
                    "fix_hint": "Kiểm lại tên tool; chưa có thì đặt hàng team aegis",
                }
            )
        elif paths:
            out.append(
                {
                    **gap,
                    "status": "missing",
                    "owner": "agentos",
                    "evidence": f"Tool {tool} trên AgentOS chưa khai báo trường {name}: dù hệ "
                    "thống nguồn và aegis có trả, AgentOS vẫn bỏ trường này khi chạy.",
                    "fix_hint": "Khai báo trường trong schema đầu ra của tool. Trước khi đặt "
                    "hàng, kiểm hệ thống nguồn đã trả và aegis không lọc trường này",
                }
            )
        else:
            out.append(
                {
                    **gap,
                    "status": "unknown",
                    "owner": "agentos",
                    "evidence": f"AgentOS không cho biết tool {tool} trả những trường nào.",
                    "fix_hint": "Xem kết quả một lượt chạy có bước đọc tool này",
                }
            )
    return out


__all__ = ["PREFIX", "TOOLS", "declared", "gaps"]
