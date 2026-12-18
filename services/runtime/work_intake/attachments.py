"""The file doors of a work-intake ticket (spec work-intake R-8, R-9, R-10, T-9).

Split from :mod:`.store` for the 500-LOC budget, as :mod:`.lifecycle` (routes import it:
``store`` cannot re-export these doors without a circular import). The read rule, the
revision bump and the redaction stay there (``store._load``, ``store._update``,
``store._redact``) — this module adds no second path.

A file is part of the ticket, so both doors bump ``revision`` through ``store._update`` in
the SAME transaction as the file row (D34, the D5 rule: one source for staleness) and
return it. Adding a file also sets ``story.pii_attested`` to false there (D31: the earlier
attestation never covered it); a client still holding the old story and the old revision
gets 409 on its next ``PUT /story`` instead of silently restoring the attestation.
"""
from __future__ import annotations

from services.runtime.object_attachments.files import IncomingFile

from . import AREA, ATTACHMENT_ROLES, WorkIntakeNotFound, WorkIntakeTooLarge, WorkIntakeValidationError
from .listing import as_json, serialize_attachment
from .store import EDITABLE, Viewer, _enum, _files, _load, _need_status, _redact, _text, _update


def _caps(store, c, intake_id: str, step_key: str | None, sizes: list[int]) -> None:
    from services.api import config_run_limits as lim

    have = _files(store, c, intake_id)
    per_file = lim.get_work_intake_max_file_bytes()
    if any(s > per_file for s in sizes):
        raise WorkIntakeTooLarge(f"mỗi tệp tối đa {per_file} byte", code="FILE_TOO_LARGE")
    if len(have) + len(sizes) > lim.get_work_intake_max_files():
        raise WorkIntakeTooLarge(f"mỗi phiếu tối đa {lim.get_work_intake_max_files()} tệp")
    if step_key is not None and len([f for f in have if f["step_key"] == step_key]) + len(
            sizes) > lim.get_work_intake_max_files_per_step():
        raise WorkIntakeTooLarge(
            f"mỗi bước tối đa {lim.get_work_intake_max_files_per_step()} tệp")
    if sum(int(f["size_bytes"]) for f in have) + sum(sizes) > lim.get_work_intake_max_ticket_bytes():
        raise WorkIntakeTooLarge(
            f"tổng dung lượng phiếu tối đa {lim.get_work_intake_max_ticket_bytes()} byte")


def add_attachments(store, viewer: Viewer, intake_id: str, files: list[IncomingFile], *,
                    role: str, step_key: str | None = None,
                    source_link: str | None = None) -> dict:
    """Store sample files of one step (R-8/R-9/R-10) → ``{attachments:
    [WorkIntakeAttachment], revision}`` (D34)."""
    _enum("role", role, ATTACHMENT_ROLES)
    link = _text("source_link", source_link, 2000, required=False)
    link = _redact({"l": link}, links={"l"})["l"] if link else None
    if not files:
        raise WorkIntakeValidationError("chưa có tệp nào")
    row = _load(store, intake_id, viewer, owner=True)
    _need_status(row, EDITABLE)
    steps = {s["key"] for s in as_json(row["story"], {}).get("steps") or []}
    if step_key is not None and step_key not in steps:
        raise WorkIntakeValidationError(f"step_key không phải một bước của lời kể: {step_key!r}")
    prepared = AREA.prepare(files)
    with store._conn() as c:
        _caps(store, c, intake_id, step_key, [p.size for p in prepared])
    keys = AREA.put_all(row["tenant_id"], intake_id, prepared)
    now = store._now()
    try:
        with store._conn() as c:
            row = _load(store, intake_id, viewer, c=c, for_update=True, owner=True)
            _need_status(row, EDITABLE)
            _caps(store, c, intake_id, step_key, [p.size for p in prepared])
            for p in prepared:
                store._exec(c, "INSERT INTO work_intake_attachments (attachment_id, intake_id, "
                               "tenant_id, step_key, role, object_key, file_name, content_type, "
                               "size_bytes, sha256, source_link, created_at) "
                               "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                            (p.attachment_id, intake_id, row["tenant_id"], step_key, role,
                             keys[p.attachment_id], p.file_name, p.content_type, p.size,
                             p.sha256, link, now))
            # D31, the one place: a new file is not covered by an earlier attestation;
            # D34: the same write bumps ``revision``
            story = as_json(row["story"], {})
            sets = {"story": {**story, "pii_attested": False}} \
                if story.get("pii_attested") is True else {}
            row = _update(store, c, row, now, **sets)
            stored = store._fetchall(c, "SELECT * FROM work_intake_attachments "
                                        "WHERE attachment_id = ANY(%s) ORDER BY attachment_id",
                                     ([p.attachment_id for p in prepared],))
    except Exception:  # guardrail-ignore: count the stored objects as orphans, re-raise as is
        AREA.record_orphans(intake_id, keys, "DB write failed")
        raise
    return {"attachments": [serialize_attachment(r) for r in stored],
            "revision": row["revision"]}


def remove_attachment(store, viewer: Viewer, intake_id: str, attachment_id: str) -> dict:
    """While the owner may add files (:data:`EDITABLE`, D30 — what can be added can be
    removed): the row becomes ``removed`` (the next sweep deletes the object, D15) →
    ``{revision}`` (D34)."""
    with store._conn() as c:
        row = _load(store, intake_id, viewer, c=c, for_update=True, owner=True)
        _need_status(row, EDITABLE)
        cur = store._exec(c, "UPDATE work_intake_attachments SET status = 'removed' "
                             "WHERE attachment_id = %s AND intake_id = %s AND status = 'active'",
                          (attachment_id, intake_id))
        if not getattr(cur, "rowcount", 0):
            raise WorkIntakeNotFound(f"Không tìm thấy tệp {attachment_id}")
        row = _update(store, c, row, store._now())
    return {"revision": row["revision"]}


__all__ = ["add_attachments", "remove_attachment"]
