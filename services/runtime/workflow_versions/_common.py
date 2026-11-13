"""Helper dùng chung của package ``workflow_versions`` (hash · đọc ô · JSONB).

Tách riêng để :mod:`~.publish` (ghi bản mới) và :mod:`~.store` (ghim/đọc bản)
dùng CÙNG một bộ helper mà không import vòng tròn lẫn nhau — và để mỗi module
nằm trong ngân sách LOC (§6.2).
"""
from __future__ import annotations

import hashlib
import json
from typing import Any


def definition_hash(definition: Any) -> str:
    """SHA-256 của định nghĩa đã chuẩn hoá — giá trị cho cột ``definition_hash``.

    ``sort_keys`` + separator cố định ⇒ cùng một định nghĩa luôn cho cùng một
    hash bất kể thứ tự khoá sau khi round-trip qua JSONB (JSONB KHÔNG giữ thứ tự
    khoá, nên hash theo thứ tự khoá gốc sẽ lệch sau một lần đọc-ghi — bản ghim sẽ
    "khác" chính nó và mọi so sánh hash thành vô nghĩa).

    ``default=str`` để một giá trị không JSON-serializable (datetime lọt vào
    definition) vẫn hash được thay vì raise ở đường ghi.
    """
    payload = json.dumps(definition or {}, sort_keys=True, separators=(",", ":"),
                         ensure_ascii=False, default=str)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def rowval(row: Any, key: str, idx: int = 0) -> Any:
    """Đọc một ô bất kể cursor trả ``dict_row`` hay tuple.

    ``PgStore._conn`` dùng ``dict_row`` nhưng caller có thể truyền cursor tuple
    (test, script ops) — đọc được cả hai dạng để module không ép khuôn cursor.
    """
    if row is None:
        return None
    if hasattr(row, "keys"):
        return row[key]
    return row[idx]


def as_jsonb(value: Any):
    """Bọc giá trị cho cột JSONB bằng ĐÚNG adapter của repo.

    Tái dùng ``store._pg_json_dumps`` (coerce NaN/Infinity → null) thay vì viết
    bộ dumps thứ hai — một ca làm từng treo vĩnh viễn vì ``invalid input syntax
    for type json``. Import MUỘN vì ``services.runtime.store`` import package này
    ⇒ import ở đầu file sẽ thành vòng tròn.
    """
    from psycopg.types.json import Json

    from services.runtime.store import _pg_json_dumps

    return Json(value if value is not None else {}, dumps=_pg_json_dumps)


def coerce_definition(raw: Any) -> dict:
    """``definition_json`` từ DB (dict JSONB hoặc TEXT) → dict; rác → ``{}``."""
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except ValueError:
            return {}
    return raw if isinstance(raw, dict) else {}
