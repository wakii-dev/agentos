"""Publish một phiên bản Quy trình bất biến: semver + chữ ký cổng (R-21, T-26).

Thành phần harness: **Validation** (thành phần 3) ở cổng ``tested → published``.

Đây là đường DUY NHẤT được ``INSERT INTO workflow_versions`` cho một bản publish
(§13.1.3). Trạng thái 2026-10-20 (TD-0441): ``workforce_seed/loader.py`` đã đi
qua đây; ``ai/activate_flow`` và ``ai/builtin_usecase_teams`` VẪN tự INSERT với
version ``"1.0.0"`` cứng — nghĩa là "activate" không phải vN+1 (đường thứ hai,
còn mở). ``store._snapshot_pin`` là ngoại lệ có chủ đích: bản ghim tự động cho
ca làm của quy trình chưa publish, không phải một bản publish.

"activate = publish vN+1" không phải nhánh code riêng: activate gọi CHÍNH
:func:`publish_version` nên hai đường không bao giờ lệch quy tắc đánh số.
"""
from __future__ import annotations

import logging
import uuid
from typing import Any

from . import semver
from ..tenant_stamp import inherited_tenant_params, inherited_tenant_sql
from ._common import as_jsonb, definition_hash, rowval
from .gate import GateVerdict, verify_gate

logger = logging.getLogger("agentos.runtime.workflow_versions.publish")


class PublishRefused(Exception):
    """Publish bị từ chối vì cổng chất lượng không đạt (R-21).

    ``reason`` là mã lý do của :class:`~.gate.GateVerdict` (``hash_mismatch`` ·
    ``expired`` · ``bad_signature`` · ``no_key`` · ``malformed`` ·
    ``workflow_mismatch`` · ``bad_version``) hoặc ``gate_required`` khi caller
    buộc phải có gate mà không truyền chữ ký; ``approval_required`` / ``mcp_binding``
    khi bước gọi tool MCP không qua cổng duyệt (mcp-enablement R-5). Route map sang 409/422 với thông
    điệp cho người dùng; KHÔNG bao giờ hạ thành cảnh báo rồi publish.
    """

    def __init__(self, reason: str, message: str = "", *,
                 missing: list[dict] | None = None):
        self.reason = reason
        #: Machine list of what is not ready (``mcp_credential``: the resolver's
        #: ``[{usage_id, server_key, skill_id, reason, message}]``; no secret in it).
        self.missing: list[dict] = list(missing or [])
        #: Set by a door that KEPT the row at ``tested`` because the refusal is resolved
        #: on that row (``published.is_row_resolvable``, GitLab #1585) — ``""`` otherwise.
        self.workflow_id: str = ""
        super().__init__(message or f"publish refused: {reason}")


def existing_versions(cur, workflow_id: str) -> list[str]:
    """Mọi chuỗi ``version`` đã có của một quy trình (để tính bản kế tiếp)."""
    cur.execute("SELECT version FROM workflow_versions WHERE workflow_id=%s",
                (workflow_id,))
    return [rowval(r, "version") for r in cur.fetchall() or []]


def next_version_for(cur, workflow_id: str) -> str:
    """Phiên bản publish kế tiếp (semver, tăng MINOR) của một quy trình."""
    return semver.next_version(existing_versions(cur, workflow_id))


def assert_gate(
    workflow_id: str,
    dhash: str,
    gate_signature: str | None,
    *,
    require_gate: bool = False,
) -> GateVerdict:
    """Kiểm cổng chất lượng cho một bản sắp publish; raise khi không đạt.

    Tách khỏi :func:`publish_version` để route publish kiểm được TRƯỚC khi mở
    transaction (trả lỗi cho người dùng mà không chạm DB).
    """
    if not gate_signature:
        if require_gate:
            raise PublishRefused(
                "gate_required",
                "quy trình này cần chữ ký cổng chất lượng (trial/golden PASS) trước khi publish",
            )
        return GateVerdict(ok=False, reason="")
    verdict = verify_gate(gate_signature, workflow_id, dhash)
    if not verdict.ok:
        logger.warning("publish refused wf=%s reason=%s gate_hash=%s definition_hash=%s",
                       workflow_id, verdict.reason, verdict.definition_hash, dhash)
        raise PublishRefused(verdict.reason)
    return verdict


def _assert_mcp_gate(cur, definition: Any, tenant_id: str | None,
                     workflow_id: str | None = None, *, lint_untrusted: bool = True) -> None:
    """mcp-enablement R-5: bản publish có bước ghi MCP (L3+) mà không có bước duyệt
    đứng trước ⇒ ``PublishRefused('approval_required')``; skill đọc gọi tool ghi ⇒
    ``PublishRefused('mcp_binding')``. Một cổng dùng chung (``tools/mcp_gate``), mức
    lấy từ catalog tool của tenant qua chính ``cur``. Bước notify có người nhận thêm
    của ``workflow_id`` là ghi ra ngoài L3 (teach-recorded R-15) — cùng một cổng.

    Sau đó (``lint_untrusted``, mặc định bật) chạy lint R-7
    (``mcp_provenance.untrusted_write_findings``): bước ghi lấy dữ liệu từ trang web
    trên máy người dùng hoặc từ MCP vùng ngoài mà không có bước duyệt sau lần đọc ⇒
    ``PublishRefused('untrusted_write')`` (spec cowork-untrusted-page-content R-2, G-7).
    Zone lấy từ ``mcp_servers`` của tenant qua chính ``cur``; DB không có bảng MCP ⇒
    không có zone, vẫn lint nguồn thiết bị."""
    if not isinstance(definition, dict):
        return
    from ..tools.mcp_gate import (
        ERR_APPROVAL_REQUIRED, McpGateError, assert_mcp_gate, db_notify_extra_levels,
        db_tool_lookup)

    try:
        assert_mcp_gate(definition, tool_lookup=db_tool_lookup(cur, tenant_id),
                        external_writes=db_notify_extra_levels(
                            cur, tenant_id, workflow_id or definition.get("id"), definition))
    except McpGateError as exc:
        reason = "approval_required" if exc.code == ERR_APPROVAL_REQUIRED else "mcp_binding"
        raise PublishRefused(reason, str(exc)) from exc
    if not lint_untrusted:
        return
    from ..tools.mcp_external_call import zones_by_cursor
    from ..tools.mcp_provenance import untrusted_write_findings

    zone_of = zones_by_cursor(cur, tenant_id, probe=True) if tenant_id else {}.get
    findings = untrusted_write_findings(definition, zone_of)
    if findings:
        raise PublishRefused("untrusted_write", "; ".join(f.message for f in findings))


_BEFORE_WRITE = ("Thêm bước duyệt trước bước ghi (hoặc đổi bước đó sang chỉ đọc).",
                 "Add an approval step before the write step (or make it read-only).")


def pin_refusal_text(reason: str) -> tuple[str, str, str]:
    """``(detail, resolution, resolution_en)`` shown when a pin is refused
    (``services/api/_run_start_service.pin_problem``), by :class:`PublishRefused` reason."""
    if reason == "untrusted_write":
        return ("Bước ghi dùng dữ liệu đọc từ trang web hoặc bên ngoài phải có bước duyệt "
                "đứng sau bước đọc.", "Thêm bước duyệt giữa bước đọc và bước ghi.",
                "Add an approval step between the read step and the write step.")
    if reason == "approval_required":
        return ("Bước ghi vào hệ thống công ty phải có một bước duyệt đứng trước nó.",
                *_BEFORE_WRITE)
    return ("Một bước gọi công cụ của hệ thống công ty chưa hợp lệ.", *_BEFORE_WRITE)


def derive_skill_refs(definition: Any) -> list[dict]:
    """``skill_refs`` of a definition: one entry per step that USES a library skill.

    A resolved usage carries ``config.skill_ref`` = ``{skill_id, version, row_id}``
    (``workforce_seed.skill_library.resolve_step``); the entry names the tenant's
    skill ROW (what ``skills/dependents.py`` joins on) plus the logical ``ref``.
    Derived here so EVERY publish (route, restore, seed) records usages — before
    this, only restore wrote ``skill_refs`` (by copying), so impact analysis was
    always empty (factory R-19). A malformed ``skill_ref`` refuses the publish
    (never a usage silently missing from impact analysis).
    """
    if not isinstance(definition, dict):
        return []
    refs: list[dict] = []
    for step in definition.get("steps") or []:
        config = step.get("config") if isinstance(step, dict) else None
        ref = config.get("skill_ref") if isinstance(config, dict) else None
        if ref is None:
            continue
        if not (isinstance(ref, dict) and ref.get("row_id") and ref.get("skill_id")
                and ref.get("version")):
            raise PublishRefused("skill_ref_malformed",
                                 f"step {step.get('id')!r}: config.skill_ref needs "
                                 "skill_id, version and row_id")
        refs.append({"skill_id": str(ref["row_id"]), "version": str(ref["version"]),
                     "ref": f"{ref['skill_id']}@{ref['version']}"})
    return refs


def publish_version(
    cur,
    workflow_id: str,
    definition: Any,
    *,
    published_by: str = "",
    changelog: str = "",
    tenant_id: str | None = None,
    gate_signature: str | None = None,
    require_gate: bool = False,
    version: str | None = None,
    skill_refs: Any = None,
) -> dict[str, str]:
    """Tạo MỘT hàng phiên bản bất biến; trả ``{version_id, version, definition_hash}``.

    ``version=None`` ⇒ tự tăng MINOR so với bản lớn nhất đang có (R-21 "publish
    tăng version"); nêu tường minh khi owner muốn nâng MAJOR/PATCH.

    Cổng chất lượng (R-21 "chặn khi signature/hash không khớp"):
    * ``gate_signature`` có giá trị ⇒ LUÔN kiểm; lệch hash / hết hạn / chữ ký sai
      ⇒ raise :class:`PublishRefused`. "Có chữ ký nhưng sai" không bao giờ bỏ qua.
    * ``require_gate=True`` mà không có chữ ký ⇒ ``PublishRefused('gate_required')``.

    Không commit — caller sở hữu transaction (khuôn của mọi hàm ghi trong repo).
    """
    defn = definition if isinstance(definition, (dict, list)) else {}
    _assert_mcp_gate(cur, defn, tenant_id, workflow_id)
    if skill_refs is None:
        skill_refs = derive_skill_refs(defn)
    dhash = definition_hash(defn)
    verdict = assert_gate(workflow_id, dhash, gate_signature, require_gate=require_gate)
    ver = version or next_version_for(cur, workflow_id)
    version_id = f"wfv_{uuid.uuid4().hex[:16]}"
    cur.execute(
        "INSERT INTO workflow_versions (id, workflow_id, tenant_id, version, "
        "definition_json, definition_hash, gate_signature, changelog, skill_refs, "
        "published_by) VALUES (%s,%s," + inherited_tenant_sql("workflows", "id")
        + ",%s,%s,%s,%s,%s,%s,%s)",
        # TD-1207: explicit tenant → the workflow's → head office; never ''.
        (version_id, workflow_id, *inherited_tenant_params(tenant_id, workflow_id),
         ver, as_jsonb(defn), dhash,
         gate_signature, changelog, as_jsonb(skill_refs),
         published_by),
    )
    logger.info("published workflow version wf=%s version=%s id=%s gate=%s",
                workflow_id, ver, version_id,
                verdict.reason or ("ok" if verdict.ok else "none"))
    return {"version_id": version_id, "version": ver, "definition_hash": dhash}
