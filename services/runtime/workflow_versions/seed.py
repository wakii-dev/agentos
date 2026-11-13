"""Seed bản mẫu (``templates/*.json``) → quy trình + phiên bản v1.0.0 của HỆ THỐNG.

Thành phần harness: **Context** (thành phần 1) — bản mẫu là dữ liệu nền, không
phải nguồn ghi đè công việc của người dùng.

Gap đang sửa (R-21, SDD §1.5 "template seed không ghi đè khi restart")
----------------------------------------------------------------------
``services/runtime/migrations_phase3.py::seed_workflow_templates`` chạy ở MỖI lần
API khởi động với::

    INSERT INTO workflows (...) VALUES (...)
    ON CONFLICT (id) DO UPDATE SET definition_json = EXCLUDED.definition_json, ...

Hệ quả: người dùng sửa (hoặc publish vN+1) một quy trình bắt nguồn từ bản mẫu →
pod restart → ``definition_json`` bị **kéo về bản baked**. Công việc của họ biến
mất âm thầm, và ca làm tiếp theo chạy định nghĩa mà họ không hề chọn. Đúng loại
silent-wrong §0 bất biến 4.

Quy tắc mới: **seed chỉ sở hữu hàng khi chưa ai khác đụng vào**
---------------------------------------------------------------
======================================  =========================================
Trạng thái hàng ``workflows``            Hành động
======================================  =========================================
chưa có                                  tạo + publish phiên bản seed v1.0.0
có, ``created_by`` ≠ ``'seed'``           **bỏ qua** (quy trình của người dùng)
có, hệ thống sở hữu, định nghĩa sống      không làm gì (chỉ bảo đảm có hàng
== bản baked                             version để ghim được)
có, hệ thống sở hữu, định nghĩa sống      cập nhật + publish phiên bản seed kế
== bản seed gần nhất (baked đã đổi)      tiếp (vN+1, bất biến)
có, hệ thống sở hữu, định nghĩa sống      **bỏ qua** — người dùng đã sửa tại chỗ
khác CẢ hai
======================================  =========================================

Nhờ đó mọi lần khởi động là idempotent, và không nhánh nào ghi đè định nghĩa mà
người dùng đang dùng. Phiên bản seed luôn là hàng MỚI (bất biến), không UPDATE.
"""
from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

from ._common import as_jsonb, coerce_definition, definition_hash, rowval
from .publish import PublishRefused, next_version_for, publish_version
from .published import refresh_published_examples, set_published

logger = logging.getLogger("agentos.runtime.workflow_versions.seed")

#: ``published_by`` của một phiên bản do seed bản mẫu tạo (chủ = hệ thống).
SEED_PUBLISHED_BY = "system:seed"

#: ``workflows.created_by`` mà seed đóng dấu — cũng là dấu hiệu "hàng này của hệ
#: thống". Giữ nguyên giá trị ``'seed'`` mà ``migrations_phase3`` đã ghi từ trước
#: để các hàng seed cũ vẫn được nhận là của hệ thống (không cần migrate dữ liệu).
SEED_CREATED_BY = "seed"


def seed_tenant_for(wf_id: str, domain: str) -> str:
    """Tenant sở hữu một bản mẫu (biên cô lập cứng).

    Giữ nguyên quy tắc đang chạy trong ``migrations_phase3._seed_tenant_for``:
    bản mẫu Long Châu (domain ``longchau`` hoặc id tiền tố ``longchau.``) thuộc
    tenant ``long_chau``; còn lại thuộc ``fptshop``. Phải đóng dấu tenant cụ thể
    (không để NULL) vì danh sách quy trình của người dùng lọc theo ``tenant_id``
    — hàng NULL-tenant sẽ vô hình với MỌI tenant.
    """
    if (domain or "").lower() == "longchau" or (wf_id or "").startswith("longchau."):
        return "long_chau"
    return "fptshop"


def _latest_seeded_hash(cur, wf_id: str, published_by: str = SEED_PUBLISHED_BY) -> str | None:
    """``definition_hash`` của phiên bản seed gần nhất, hoặc ``None`` nếu chưa có.

    Hàng version cũ (ghi trước khi cột ``definition_hash`` được điền) có hash rỗng: hash
    được tính lại từ chính ``definition_json`` của hàng đó — CÙNG hàm ``definition_hash``
    — để luật sở hữu không coi một hàng seed chưa ai sửa là "người dùng đã sửa"."""
    cur.execute(
        "SELECT definition_hash, definition_json FROM workflow_versions "
        "WHERE workflow_id=%s AND published_by=%s "
        "ORDER BY published_at DESC LIMIT 1",
        (wf_id, published_by),
    )
    row = cur.fetchone()
    if row is None:
        return None
    stored = (rowval(row, "definition_hash", 0) or "").strip()
    if stored:
        return stored
    return definition_hash(coerce_definition(rowval(row, "definition_json", 1)))


def seed_one_template(cur, data: dict, *, template_name: str = "",
                      definition: dict | None = None, tenant_id: str | None = None,
                      published_by: str = SEED_PUBLISHED_BY) -> str:
    """Seed MỘT quy trình hệ thống; trả mã hành động (xem bảng trong docstring module).

    Luật sở hữu DUY NHẤT cho mọi seed quy trình lúc boot — bản mẫu ``templates/*.json``
    VÀ đội builtin ``ai/builtin_usecase_teams``: seed chỉ tạo hàng chưa có, cập nhật hàng
    chưa ai đụng bằng một phiên bản MỚI, và bỏ qua mọi hàng người dùng / ETL đã sửa. Không
    bao giờ UPDATE hay DELETE một phiên bản (bất biến; run có thể đang trỏ tới nó).

    ``data`` mang metadata (id, name, description, domain, owner_role, version);
    ``definition`` là định nghĩa lưu vào ``definition_json`` (mặc định chính ``data`` —
    hình dạng bản mẫu). ``tenant_id`` mặc định :func:`seed_tenant_for`. ``published_by``
    phân biệt hàng version của từng seed (bản mẫu ``system:seed``; đội builtin ``seed``).

    Mã trả về: ``created`` · ``updated`` · ``unchanged`` · ``skipped_user_owned``
    · ``skipped_user_edited``. Không commit — caller sở hữu transaction.
    """
    wf_id = data.get("id") or template_name
    if not wf_id:
        logger.warning("bỏ qua bản mẫu không có id (%s)", template_name)
        return "skipped_user_owned"
    definition = data if definition is None else definition
    baked_hash = definition_hash(definition)
    tenant_id = tenant_id or seed_tenant_for(wf_id, data.get("domain", ""))
    base_version = version_label(data)

    cur.execute(
        "SELECT definition_json, created_by, tenant_id FROM workflows WHERE id=%s", (wf_id,)
    )
    row = cur.fetchone()

    if row is None:
        cur.execute(
            "INSERT INTO workflows (id, name, description, version, domain, owner_role, "
            "definition_json, status, created_by, tenant_id) "
            # 'tested' first: the ONE door to 'published' is set_published (registry
            # R-2) — it runs the pre-publish gates and is the hook for the corpus.
            "VALUES (%s,%s,%s,%s,%s,%s,%s,'tested',%s,%s) "
            "ON CONFLICT (id) DO NOTHING",
            (wf_id, data.get("name", ""), data.get("description", ""), base_version,
             data.get("domain", ""), data.get("owner_role", ""), as_jsonb(definition),
             SEED_CREATED_BY, tenant_id),
        )
        out = publish_version(
            cur, wf_id, definition,
            published_by=published_by,
            changelog="Bản mẫu hệ thống (seed)",
            tenant_id=tenant_id,
            version=_free_version(cur, wf_id, base_version),
        )
        try:
            set_published(cur, wf_id, tenant_id=tenant_id, version_id=out["version_id"],
                          actor=published_by, source="template_seed")
        except PublishRefused as exc:
            logger.warning("seed %s để ở tested: %s", wf_id, exc)
            return "created_unpublished"
        return "created"

    created_by = (rowval(row, "created_by", 1) or "").strip()
    if created_by != SEED_CREATED_BY:
        # Quy trình của người dùng (hoặc do activate sinh) đang mang id này — seed
        # KHÔNG sở hữu nó.
        return "skipped_user_owned"

    # Sửa tenant CHỈ khi đang rỗng (repair thật, không phải ghi đè): hàng seed cũ
    # tạo trước khi cột tenant_id được ghi sẽ vô hình với mọi tenant.
    if not (rowval(row, "tenant_id", 2) or "").strip():
        cur.execute("UPDATE workflows SET tenant_id=%s, updated_at=NOW() WHERE id=%s",
                    (tenant_id, wf_id))

    live_hash = definition_hash(coerce_definition(rowval(row, "definition_json", 0)))
    seeded_hash = _latest_seeded_hash(cur, wf_id, published_by)

    if live_hash == baked_hash:
        if seeded_hash != baked_hash:
            # Định nghĩa đã đúng bản baked nhưng chưa có hàng version tương ứng
            # (hàng seed có trước khi bảng version được dùng) → tạo để ghim được.
            publish_version(
                cur, wf_id, definition,
                published_by=published_by,
                changelog="Bản mẫu hệ thống (seed) — bổ sung hàng phiên bản",
                tenant_id=tenant_id,
                version=_free_version(cur, wf_id, base_version),
            )
        return "unchanged"

    if seeded_hash is not None and live_hash == seeded_hash:
        # Người dùng chưa đụng; chính bản baked đã đổi → cập nhật + publish vN+1.
        cur.execute(
            "UPDATE workflows SET name=%s, description=%s, domain=%s, owner_role=%s, "
            "definition_json=%s, updated_at=NOW() WHERE id=%s",
            (data.get("name", ""), data.get("description", ""), data.get("domain", ""),
             data.get("owner_role", ""), as_jsonb(definition), wf_id),
        )
        publish_version(
            cur, wf_id, definition,
            published_by=published_by,
            changelog="Bản mẫu hệ thống (seed) cập nhật",
            tenant_id=tenant_id,
            version=next_version_for(cur, wf_id),
        )
        return "updated"

    logger.info("seed bỏ qua %s: định nghĩa đã được sửa bởi người dùng "
                "(live=%s baked=%s seeded=%s)",
                wf_id, live_hash[:12], baked_hash[:12],
                (seeded_hash or "-")[:12])
    return "skipped_user_edited"


def _refresh_created(store: Any, workflow_ids: list[str]) -> None:
    """Post-commit half of :func:`set_published` for the templates just created."""
    from .published import Published

    with store._conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT id, tenant_id FROM workflows WHERE id = ANY(%s)",
                        (workflow_ids,))
            rows = [(rowval(r, "id", 0), rowval(r, "tenant_id", 1)) for r in cur.fetchall()]
    refresh_published_examples(
        [Published(workflow_id=w, tenant_id=t, version_id=None) for w, t in rows],
        store._conn)


def version_label(data: dict) -> str:
    """The template's version as the TEXT label ``workflow_versions.version`` stores.

    A template may carry ``"version": 2`` (a JSON number): bound as-is, psycopg sends a
    smallint and PG rejects ``text = smallint`` — the API then crash-loops on a fresh DB
    (first seen on the dev-EKS bootstrap, spec dev-env-eks). Normalised once, here."""
    raw = data.get("version")
    return "1.0.0" if raw is None or raw == "" else str(raw)


def _free_version(cur, wf_id: str, wanted: str) -> str:
    """``wanted`` if no version of ``wf_id`` uses that label yet, else the next one —
    a seed never collides with (or replaces) a version that already exists."""
    cur.execute("SELECT 1 FROM workflow_versions WHERE workflow_id=%s AND version=%s",
                (wf_id, wanted))
    return wanted if cur.fetchone() is None else next_version_for(cur, wf_id)


def template_dir() -> Path | None:
    """Thư mục bản mẫu (cây repo trước, rồi ``/app/templates`` trong container)."""
    tpl_dir = Path(__file__).resolve().parents[2] / "templates"
    if tpl_dir.exists():
        return tpl_dir
    tpl_dir = Path("/app/templates")
    return tpl_dir if tpl_dir.exists() else None


def seed_workflow_templates(store: Any) -> dict[str, int]:
    """Seed toàn bộ bản mẫu trên đĩa vào DB (idempotent, KHÔNG ghi đè).

    Thay thế ``migrations_phase3.seed_workflow_templates``. Trả bảng đếm theo mã
    hành động để log khởi động nói rõ đã tạo/cập nhật/bỏ qua bao nhiêu bản —
    "0 ghi đè" là số đo được, không phải lời hứa.
    """
    counts: dict[str, int] = {}
    created: list[str] = []
    tpl_dir = template_dir()
    if tpl_dir is None:
        return counts
    with store._conn() as conn:
        with conn.cursor() as cur:
            for path in sorted(tpl_dir.glob("*.json")):
                if path.name.startswith("_"):
                    continue
                try:
                    data = json.loads(path.read_text(encoding="utf-8"))
                except (ValueError, OSError) as exc:
                    logger.warning("bản mẫu %s không đọc được: %s", path.name, exc)
                    counts["skipped_unreadable"] = counts.get("skipped_unreadable", 0) + 1
                    continue
                action = seed_one_template(cur, data, template_name=path.stem)
                counts[action] = counts.get(action, 0) + 1
                if action == "created":
                    created.append(data.get("id") or path.stem)
        conn.commit()
    if created:
        _refresh_created(store, created)
    logger.info("seed bản mẫu quy trình: %s", counts)
    return counts
