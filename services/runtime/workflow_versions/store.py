"""Ghim (pin) phiên bản cho một ca làm + nạp định nghĩa đã ghim (R-21, T-26).

Thành phần harness: **Context** (thành phần 1) — một ca làm phải được ground vào
ĐÚNG định nghĩa đã ghim, không phải định nghĩa "sống" mà owner đang sửa.

Ba gap R-21 đã đọc trong code (trước thay đổi này)
--------------------------------------------------
1. ``routes_runs.py`` + ``workflow.py::create_scheduled_run`` tạo run với
   ``workflow_version="1.0.0"`` **hardcode** ⇒ cột version của run vô nghĩa.
2. ``workflow.py::load_workflow_def`` đọc ``definition_json`` từ ``workflows`` =
   bản **hiện tại** ⇒ owner sửa quy trình giữa lúc ca làm đang chạy thì các bước
   còn lại đổi hành vi (replay Temporal cũng lệch). Silent-wrong.
3. ``runs.workflow_version_id`` có sẵn nhưng KHÔNG ai ghi ⇒ không đo được
   "0 ca làm không ghim".

Bất biến module này giữ
-----------------------
* **Mọi ca làm đều có bản ghim.** :func:`ensure_pin` luôn trả một
  ``workflow_versions.id`` khi quy trình tồn tại: bản publish theo chính sách,
  hoặc **snapshot** định nghĩa hiện tại thành hàng version bất biến. Bất biến
  được ép ở MỘT đường ghi (``store.create_run``), không đẩy cho ~100 call-site.
* **Bản đã ghi là bất biến.** Không UPDATE ``definition_json`` (trigger DB cũng
  chặn); sửa quy trình = publish vN+1 ⇒ hàng MỚI (xem :mod:`~.publish`).
* **Pin phải khớp thứ chạy.** Bản ghim có ``definition_hash`` khác hash định
  nghĩa sống ⇒ WARNING kèm cả hai hash, không âm thầm chạy bản khác bản đã kiểm.

Hình dạng schema (verify trên DB template đã migrate, 2026-10-16)
-----------------------------------------------------------------
``workflow_versions`` có ``UNIQUE (workflow_id, version)`` + trigger
``workflow_versions_immutable`` nhưng **KHÔNG có cột ``status``** (SDD §1.5 có
nêu; DDL v3 chưa mang) ⇒ bản ghim tự động đánh dấu bằng ``published_by =
'system:snapshot'`` + build metadata ``+snapshot.<hash12>``.
``workflow_schedules.pin_policy`` CHECK = ``('latest_published','pinned')``.
"""
from __future__ import annotations

import logging
import uuid

from . import semver
from ..tenant_stamp import inherited_tenant_params, inherited_tenant_sql
from ._common import as_jsonb, coerce_definition, definition_hash, rowval

logger = logging.getLogger("agentos.runtime.workflow_versions")

#: Chính sách ghim của lịch chạy. PHẢI khớp CHECK ``chk_schedules_pin`` trong DB
#: (``latest_published`` | ``pinned``) — giá trị ngoài tập này sẽ bị DB từ chối.
PIN_POLICIES = ("latest_published", "pinned")
DEFAULT_PIN_POLICY = "latest_published"

#: ``published_by`` của hàng version do hệ thống tự snapshot để ghim cho ca làm
#: của một quy trình CHƯA publish (draft / template seed / fixture test). Dùng
#: làm dấu hiệu phân biệt vì bảng chưa có cột ``status``.
SNAPSHOT_PUBLISHED_BY = "system:snapshot"

#: ``workflows.status`` được coi là "đã publish" khi quyết định ghim bản publish
#: hay snapshot. ``'active'`` là từ vựng v2 (ETL map sang ``'published'``, SDD
#: 2.5 fact-fix #1) — nhận cả hai để dữ liệu đã/chưa di trú đều ghim đúng.
_PUBLISHED_WORKFLOW_STATUSES = ("published", "active")


class VersionNotFound(Exception):
    """Caller nêu tường minh một ``workflow_version_id`` không thuộc quy trình này.

    Fail-loud có chủ đích: hợp đồng ``contracts/openapi/agentos-core.yaml``
    (``POST /runs``) ghi rõ "Omitting it is a validation error, not a silent
    'latest'" ⇒ một id SAI càng không được âm thầm rơi về bản mới nhất. Route map
    sang 404; KHÔNG ghi run nào.
    """


# ── Chọn bản ghim ────────────────────────────────────────────────────────────

def resolve_pin(
    cur,
    workflow_id: str,
    *,
    pin_policy: str = DEFAULT_PIN_POLICY,
    pinned_version_id: str | None = None,
) -> str | None:
    """Phiên bản mà một ca làm MỚI phải ghim, theo chính sách (SDD §1.5).

    * ``pinned`` ⇒ đúng ``pinned_version_id`` — và **kiểm tồn tại + đúng quy
      trình**: một id đã xoá / thuộc quy trình khác trả ``None`` để caller xử lý,
      chứ không ghim vào hàng không còn (FK sẽ nổ ở đường ghi).
    * ``latest_published`` (mặc định) ⇒ bản publish lớn nhất theo thứ tự SỐ, BỎ
      QUA bản snapshot tự động (snapshot của một draft không bao giờ được coi là
      "bản publish mới nhất").

    ``None`` = quy trình chưa có bản publish nào; caller dùng :func:`ensure_pin`.
    """
    if pin_policy == "pinned":
        if not pinned_version_id:
            logger.warning("pin_policy=pinned nhưng không có pinned_version_id (wf=%s) "
                           "→ rơi về latest_published", workflow_id)
        else:
            cur.execute("SELECT id FROM workflow_versions WHERE id=%s AND workflow_id=%s",
                        (pinned_version_id, workflow_id))
            row = cur.fetchone()
            if row is not None:
                return rowval(row, "id")
            logger.warning("pinned_version_id %s không tồn tại cho wf=%s → không ghim",
                           pinned_version_id, workflow_id)
            return None
    elif pin_policy not in PIN_POLICIES:
        logger.warning("pin_policy lạ %r (wf=%s) → latest_published", pin_policy, workflow_id)
    cur.execute(
        "SELECT id, version FROM workflow_versions "
        "WHERE workflow_id=%s AND published_by <> %s",
        (workflow_id, SNAPSHOT_PUBLISHED_BY),
    )
    rows = cur.fetchall() or []
    if not rows:
        return None
    best = max(rows, key=lambda r: semver.parse(rowval(r, "version", 1)))
    return rowval(best, "id")


def resolve_pin_for_schedule(cur, workflow_id: str) -> str | None:
    """Bản ghim cho ca làm do LỊCH kích hoạt, theo ``pin_policy`` của lịch.

    SDD §1.5: ``latest_published`` (mặc định) | ``pinned``. Một quy trình có thể
    có nhiều lịch; chọn theo thứ tự TIỀN ĐỊNH (lịch đang bật trước, rồi theo
    ``id``) để hai lần chạy không ra hai kết quả khác nhau.

    ``None`` ⇒ không có lịch / chưa publish bản nào; caller để ``create_run`` tự
    ghim (:func:`ensure_pin`) nên đường lịch không bao giờ tạo ca làm thiếu ghim.
    """
    cur.execute(
        "SELECT pin_policy, pinned_version_id FROM workflow_schedules "
        "WHERE workflow_id=%s ORDER BY enabled DESC, id LIMIT 1",
        (workflow_id,),
    )
    row = cur.fetchone()
    if row is None:
        return resolve_pin(cur, workflow_id)
    return resolve_pin(
        cur, workflow_id,
        pin_policy=rowval(row, "pin_policy", 0) or DEFAULT_PIN_POLICY,
        pinned_version_id=rowval(row, "pinned_version_id", 1),
    )


def _snapshot_version_string(base_version: str | None, dhash: str) -> str:
    """``"1.0.0+snapshot.<hash12>"`` — khoá tự nhiên của một bản ghim tự động.

    Build metadata (semver 2.0.0 §10) nên: (a) không bao giờ đụng
    ``UNIQUE (workflow_id, version)`` của một bản publish thật, (b) hai định
    nghĩa khác nhau cho hai chuỗi khác nhau, (c) cùng một định nghĩa luôn cho
    CÙNG chuỗi ⇒ snapshot idempotent, chạy lại không sinh bản mới.
    """
    parts = semver.try_parse(base_version) or semver.try_parse(semver.INITIAL_VERSION)
    return f"{semver.format_version(parts)}+snapshot.{dhash[:12]}"


def _snapshot_pin(cur, workflow_id: str, defn: dict, *, base_version: str | None,
                  tenant_id: str | None, lint_untrusted: bool = True,
                  changelog: str = "Bản ghim tự động cho ca làm (quy trình chưa publish)"
                  ) -> tuple[str, str]:
    """Tạo (hoặc tái dùng) hàng version bất biến cho định nghĩa SỐNG hiện tại.

    Đây là cách một quy trình chưa publish (draft, template seed, fixture test)
    vẫn ghim được — và là điều kiện để ``runs.workflow_version_id`` SET NOT NULL.

    An toàn khi chạy song song: ``ON CONFLICT (workflow_id, version) DO NOTHING``
    rồi đọc lại, nên hai ca làm khởi động đồng thời cùng ghim MỘT hàng thay vì
    một bên nổ unique violation.
    """
    # mcp-enablement R-5 (review Pass 2): a draft is runnable the moment it is
    # snapshotted here — POST/PUT /workflows store a definition without the gate, so
    # the approval-ancestor proof runs on EVERY path that turns a definition into a
    # pinned, runnable version (publish_version is the other one).
    from .publish import _assert_mcp_gate
    _assert_mcp_gate(cur, defn, tenant_id, workflow_id, lint_untrusted=lint_untrusted)
    dhash = definition_hash(defn)
    ver = _snapshot_version_string(base_version, dhash)
    version_id = f"wfv_{uuid.uuid4().hex[:16]}"
    cur.execute(
        "INSERT INTO workflow_versions (id, workflow_id, tenant_id, version, "
        "definition_json, definition_hash, changelog, published_by) "
        "VALUES (%s,%s," + inherited_tenant_sql("workflows", "id") + ",%s,%s,%s,%s,%s) "
        "ON CONFLICT (workflow_id, version) DO NOTHING RETURNING id",
        # TD-1207: explicit tenant → the workflow's → head office; never ''.
        (version_id, workflow_id, *inherited_tenant_params(tenant_id, workflow_id),
         ver, as_jsonb(defn), dhash, changelog, SNAPSHOT_PUBLISHED_BY),
    )
    row = cur.fetchone()
    if row is not None:
        return (rowval(row, "id"), ver)
    cur.execute("SELECT id FROM workflow_versions WHERE workflow_id=%s AND version=%s",
                (workflow_id, ver))
    return (rowval(cur.fetchone(), "id"), ver)


def next_published_version(cur, workflow_id: str) -> str:
    """The number the next REAL publish of ``workflow_id`` takes: one MINOR above the
    highest non-snapshot version (``1.0.0`` when there is none). A draft is numbered
    with it (``X.Y.0+snapshot.<hash12>``) and publishing that draft writes exactly it
    (spec ``workflow-create-api`` R-7, R-10). The other publish paths number with
    ``next_version_for``, which counts snapshot rows (unchanged, R-11): a publish there
    while a draft exists skips the draft's number, and the draft is then stale (its
    publish is refused, ``_workflows_source_publish``)."""
    cur.execute("SELECT version FROM workflow_versions WHERE workflow_id=%s "
                "AND published_by IS DISTINCT FROM %s", (workflow_id, SNAPSHOT_PUBLISHED_BY))
    return semver.next_version([rowval(r, "version") for r in cur.fetchall() or []])


def insert_draft_version(cur, workflow_id: str, definition: dict, *, source: dict,
                         tenant_id: str | None, changelog: str = "",
                         skill_refs: list | None = None) -> dict[str, str]:
    """A DRAFT of ``workflow_id``: an immutable version row a test run can be pinned to
    (``POST /runs`` with its ``workflow_version_id``), holding the authoring ``source``.

    The row carries the snapshot marker (``published_by = SNAPSHOT_PUBLISHED_BY``,
    version ``<next publish>+snapshot.<hash12>``), so :func:`resolve_pin` never picks
    it: no un-pinned run, schedule or chat ever runs a draft. It goes through the SAME
    insert as an automatic pin (:func:`_snapshot_pin`: MCP gate, idempotent on the
    definition). ``skill_refs`` (the compile's) is kept with the source, so publishing
    the draft records the same usages. No commit. Returns ``{version_id, version,
    definition_hash}``."""
    version_id, version = _snapshot_pin(
        cur, workflow_id, definition, base_version=next_published_version(cur, workflow_id),
        tenant_id=tenant_id, changelog=changelog or "Bản nháp từ bản nguồn")
    cur.execute("UPDATE workflow_versions SET source_json=%s, skill_refs=%s WHERE id=%s",
                (as_jsonb(source), as_jsonb(list(skill_refs or [])), version_id))
    if cur.rowcount != 1:  # a draft without its source cannot be edited or published
        raise RuntimeError(f"source of draft {version_id} was not stored")
    return {"version_id": version_id, "version": version,
            "definition_hash": definition_hash(definition)}


def is_draft_version(cur, version_id: str | None) -> bool:
    """Whether ``version_id`` is a snapshot row (an automatic pin or a draft)."""
    if not version_id:
        return False
    cur.execute("SELECT published_by FROM workflow_versions WHERE id=%s", (version_id,))
    row = cur.fetchone()
    return row is not None and rowval(row, "published_by") == SNAPSHOT_PUBLISHED_BY


def ensure_pin(cur, workflow_id: str, workflow_version: str | None = None
               ) -> tuple[str, str] | None:
    """``(workflow_versions.id, version)`` để ghim cho một ca làm — **luôn có**
    nếu quy trình tồn tại.

    Trả CẢ chuỗi ``version`` vì ``runs`` lưu hai cột (``workflow_version`` và
    ``workflow_version_id``); caller phải ghi cùng một bản để hai cột không bao
    giờ nói hai điều khác nhau (§0 bất biến 4).

    Thứ tự quyết định:
    1. Quy trình đang ``published`` và CÓ bản publish ⇒ ghim theo chính sách
       (``latest_published``). SDD §1.4: sửa một bản published là copy-on-write
       sang draft vN+1, nên định nghĩa sống phải khớp bản publish; lệch ⇒ WARNING
       nêu cả hai hash chứ không âm thầm chạy bản khác.
    2. Còn lại (draft / tested / chưa publish) ⇒ **snapshot** định nghĩa sống.

    ``workflow_version`` (chuỗi) **KHÔNG** dùng để CHỌN bản — chỉ ghi vào log khi
    nó lệch bản được ghim. Lý do: caller duy nhất truyền nó là
    ``executor.start`` với ``wf.version`` = **metadata tác giả** trong
    ``definition_json`` (không ai bảo trì, template seed nào cũng "1.0.0"), nên
    coi nó là "yêu cầu chạy bản vN" là nhận một tín hiệu MƠ HỒ làm chủ ý: một
    quy trình đã publish tới 1.1.0 mà definition còn ghi "1.0.0" sẽ bị ghim về
    1.0.0 — chạy bản cũ trong im lặng. Muốn ghim có chủ ý thì truyền
    ``workflow_version_id`` (khoá thật, có FK) qua :func:`pin_for_run` /
    :func:`pin_for_request`.

    ``None`` khi ``workflow_id`` không có trong ``workflows`` — ca làm như vậy sẽ
    bị FK ``runs.workflow_id`` chặn ngay sau đó (fail-loud, không ghim rác).
    """
    cur.execute("SELECT definition_json, version, tenant_id, status FROM workflows WHERE id=%s",
                (workflow_id,))
    wf = cur.fetchone()
    if wf is None:
        logger.warning("ensure_pin: quy trình %s không tồn tại → không ghim", workflow_id)
        return None
    defn = coerce_definition(rowval(wf, "definition_json", 0))
    base_version = rowval(wf, "version", 1)
    tenant_id = rowval(wf, "tenant_id", 2)
    status = (rowval(wf, "status", 3) or "").lower()

    if status in _PUBLISHED_WORKFLOW_STATUSES:
        found = resolve_pin(cur, workflow_id)
        if found:
            cur.execute("SELECT version, definition_hash FROM workflow_versions WHERE id=%s",
                        (found,))
            row = cur.fetchone()
            pinned_version = rowval(row, "version", 0) or semver.INITIAL_VERSION
            pinned_hash = rowval(row, "definition_hash", 1) or ""
            live_hash = definition_hash(defn)
            if pinned_hash and pinned_hash != live_hash:
                # Định nghĩa sống đã lệch bản publish đang ghim: ca làm chạy BẢN
                # ĐÃ PUBLISH (đúng SDD), nhưng người sửa cần biết bản sửa của họ
                # chưa có hiệu lực → phải publish vN+1.
                logger.warning(
                    "pin drift wf=%s: định nghĩa sống (hash=%s) khác bản ghim %s "
                    "(version=%s hash=%s) — ca làm chạy bản đã publish; publish vN+1 "
                    "để áp bản sửa",
                    workflow_id, live_hash[:12], found, pinned_version, pinned_hash[:12],
                )
            if workflow_version and workflow_version != pinned_version:
                logger.info("caller nêu version %r nhưng ghim %s (wf=%s) — chuỗi version "
                            "không phải khoá ghim; dùng workflow_version_id nếu cần bản cụ thể",
                            workflow_version, pinned_version, workflow_id)
            return (found, pinned_version)

    # A deprecated workflow keeps running on a definition that was published before the
    # untrusted-write lint existed: skip the lint ONLY when the live definition is one
    # a real publish recorded. PUT /workflows can still edit a deprecated definition, so
    # a changed one is linted (spec cowork-untrusted-page-content NF-6).
    lint = not (status == "deprecated"
                and _matches_a_publish(cur, workflow_id, definition_hash(defn)))
    return _snapshot_pin(cur, workflow_id, defn, base_version=base_version,
                         tenant_id=tenant_id, lint_untrusted=lint)


def _matches_a_publish(cur, workflow_id: str, dhash: str) -> bool:
    """``True`` when a REAL publish of ``workflow_id`` (not an automatic snapshot pin,
    which is the output of the unlinted path) has exactly this ``definition_hash``."""
    cur.execute("SELECT 1 FROM workflow_versions WHERE workflow_id=%s AND definition_hash=%s "
                "AND published_by <> %s LIMIT 1", (workflow_id, dhash, SNAPSHOT_PUBLISHED_BY))
    return cur.fetchone() is not None


def pin_for_run(cur, workflow_id: str, workflow_version: str | None,
                workflow_version_id: str | None = None) -> tuple[str | None, str]:
    """``(workflow_version_id, workflow_version)`` cho một ca làm sắp tạo.

    Bề mặt cho ``store.create_run`` (một dòng ở call-site): logic ghim sống TRỌN
    trong module này thay vì rải vào ``store.py`` — file legacy đã sát ngân sách
    LOC và theo §6.2 chỉ được "giữ hoặc giảm".

    ``workflow_version_id`` do caller nêu (đường lịch đã resolve theo pin_policy)
    ⇒ dùng luôn, và ghi lại ``workflow_version`` THEO bản đó (không giữ giá trị
    caller đoán, để hai cột không nói hai điều khác nhau).
    """
    if workflow_version_id:
        resolved = version_of(cur, workflow_version_id)
        if resolved:
            return (workflow_version_id, resolved)
        logger.warning("workflow_version_id %s không tồn tại → ghim lại từ đầu",
                       workflow_version_id)
    pinned = ensure_pin(cur, workflow_id, workflow_version)
    if pinned is None:
        return (None, workflow_version or semver.INITIAL_VERSION)
    return pinned


def pin_for_request(cur, workflow_id: str, requested_version_id: str | None = None
                    ) -> tuple[str | None, str]:
    """Bản ghim cho một yêu cầu chạy từ API: ``(workflow_version_id, version)``.

    ``requested_version_id`` có giá trị ⇒ PHẢI tồn tại và thuộc đúng
    ``workflow_id``, không thì raise :class:`VersionNotFound` (fail-loud, không
    rơi về "latest"). Không nêu ⇒ ghim theo policy/snapshot (:func:`ensure_pin`).
    """
    if requested_version_id:
        found = resolve_pin(cur, workflow_id, pin_policy="pinned",
                            pinned_version_id=requested_version_id)
        if not found:
            raise VersionNotFound(requested_version_id)
        return (found, version_of(cur, found) or semver.INITIAL_VERSION)
    pinned = ensure_pin(cur, workflow_id)
    return pinned if pinned is not None else (None, semver.INITIAL_VERSION)


def version_of(cur, workflow_version_id: str | None) -> str | None:
    """Chuỗi ``version`` của một bản ghim. ``None`` khi id không tồn tại."""
    if not workflow_version_id:
        return None
    cur.execute("SELECT version FROM workflow_versions WHERE id=%s", (workflow_version_id,))
    row = cur.fetchone()
    return rowval(row, "version") if row is not None else None


# ── Nạp định nghĩa đã ghim (đường worker) ────────────────────────────────────

def load_pinned_definition(cur, workflow_version_id: str | None) -> dict | None:
    """Định nghĩa của bản ĐÃ GHIM — nguồn mà worker phải nạp (gap R-21 #2).

    ``None`` khi id không tồn tại hoặc hàng không mang định nghĩa dùng được;
    caller rơi về đường cũ (đọc ``workflows``) để một ca làm đang chạy không chết
    giữa đường (degrade-to-resolvable, §0 bất biến 4).
    """
    if not workflow_version_id:
        return None
    cur.execute("SELECT definition_json FROM workflow_versions WHERE id=%s",
                (workflow_version_id,))
    row = cur.fetchone()
    if row is None:
        return None
    return coerce_definition(rowval(row, "definition_json")) or None


def pinned_definition_for_run(cur, run_id: str | None) -> dict | None:
    """Định nghĩa đã ghim của MỘT ca làm (``runs.workflow_version_id``).

    Đây là hàm mà activity ``load_workflow_def`` dùng: nó biết ``run_id`` qua
    ``activity.info().workflow_id`` (workflow id của ``RunWorkflow`` LÀ ``run_id``
    ở cả hai đường khởi động), nên worker nạp được bản ghim mà KHÔNG phải đổi
    tham số activity ⇒ ca làm đang chạy replay y nguyên lịch sử (determinism).

    ``None`` khi không có run / ca làm chưa ghim (dữ liệu cũ) ⇒ caller rơi về
    định nghĩa sống như trước.
    """
    if not run_id:
        return None
    cur.execute("SELECT workflow_version_id FROM runs WHERE run_id=%s", (run_id,))
    row = cur.fetchone()
    if row is None:
        return None
    return load_pinned_definition(cur, rowval(row, "workflow_version_id"))
