"""Deterministic, target-aware application of ER-1 suggestions to an intake."""
from __future__ import annotations

from copy import deepcopy
import math
from typing import Any


def apply_suggested_fix(
    intake: dict[str, Any], cluster: dict[str, Any], params: dict[str, Any] | None,
) -> dict[str, Any]:
    suggested = cluster.get("suggested_fix") or {}
    op = str(suggested.get("op") or "").strip()
    if not op:
        raise ValueError("cluster has no suggested operation")
    if params is not None and not isinstance(params, dict):
        raise TypeError("params must be an object")
    if suggested.get("requires_user_input") and not params:
        raise ValueError("Cần nhập thông số trước khi áp dụng gợi ý.")
    merged = {**dict(suggested.get("params") or {}), **dict(params or {})}
    if op == "set_date_format":
        column, fmt = merged.get("column"), merged.get("format")
        if not isinstance(column, str) or not column.strip() or not isinstance(fmt, str) or not fmt.strip():
            raise ValueError("Cần tên cột và định dạng ngày để áp dụng gợi ý.")
        from services.runtime.datetime_util import friendly_to_strftime
        from services.runtime.operations._derive_dates import date_columns_in_expr

        friendly_to_strftime(fmt)
        patched = deepcopy(intake)
        matches = []
        for transform in patched.get("transforms") or []:
            if isinstance(transform, dict) and transform.get("op") == "derive":
                item_params = transform.get("params") or {}
                derivations = item_params.get("derivations") or item_params.get("rules") or [item_params]
                if any(column in date_columns_in_expr(str(item.get("expr") or ""))
                       for item in derivations if isinstance(item, dict)):
                    matches.append(transform)
        if not matches:
            raise ValueError("Không tìm thấy bước tính ngày cần sửa.")
        for transform in matches:
            transform.setdefault("params", {}).setdefault("column_formats", {})[column] = fmt.strip()
        return patched
    if op == "set_report_format":
        from services.runtime.report_delivery.capabilities import normalize_output_config

        index = (cluster.get("evidence") or {}).get("output_index")
        if not isinstance(index, int) or not isinstance(intake.get("output"), list) or index >= len(intake["output"]):
            raise ValueError("Không tìm thấy đầu ra cần đổi định dạng.")
        patched = deepcopy(intake)
        output = patched["output"][index]
        if not isinstance(output, dict):
            raise ValueError("Đầu ra cần đổi định dạng không hợp lệ.")
        effective = normalize_output_config(
            {"format": merged.get("format"), "filename": merged.get("filename")},
            default_filename=output.get("filename") or output.get("name") or "report",
        )
        output.update({**effective, "channel": "download"})
        return patched
    target = str(merged.get("field") or merged.get("as") or
                 (cluster.get("evidence") or {}).get("column") or "").strip()
    if op == "derive":
        if not target or not isinstance(merged.get("expr"), str) or not merged["expr"].strip():
            raise ValueError("Cần tên cột và biểu thức để áp dụng gợi ý.")
        if merged.get("as") and merged.get("field") and merged["as"] != merged["field"]:
            raise ValueError("Tên cột trong thông số không nhất quán.")
        merged = {"kind": "free", "field": target, "expr": merged["expr"].strip()}
    elif op == "reconcile":
        tolerance = merged.get("tolerance")
        if (isinstance(tolerance, bool) or not isinstance(tolerance, (int, float))
                or not math.isfinite(tolerance) or tolerance < 0):
            raise ValueError("Ngưỡng sai số phải là số hữu hạn không âm.")

    patched = deepcopy(intake)
    transforms = patched.setdefault("transforms", [])
    matches: list[tuple[int, str | None, int | None]] = []
    for index, transform in enumerate(transforms):
        if not isinstance(transform, dict) or transform.get("op") != op:
            continue
        existing = transform.get("params") or {}
        if op != "derive":
            matches.append((index, None, None))
            continue
        nested = next((key for key in ("derivations", "rules")
                       if isinstance(existing.get(key), list)), None)
        if nested:
            for item_index, item in enumerate(existing[nested]):
                if isinstance(item, dict) and (item.get("as") or item.get("field")) == target:
                    matches.append((index, nested, item_index))
        elif (existing.get("as") or existing.get("field")) == target:
            matches.append((index, None, None))
    if len(matches) > 1:
        raise ValueError("Có nhiều bước cùng đích sửa; hãy sửa lại cách tính để chọn đúng bước.")
    if not matches:
        transforms.append({"op": op, "params": merged,
                           "description": "Áp dụng gợi ý từ kết quả kiểm chứng."})
    else:
        index, nested, item_index = matches[0]
        existing = transforms[index].get("params") or {}
        if nested is not None:
            existing[nested][item_index] = {"as": target, "expr": merged["expr"]}
        elif op == "derive":
            # Replace only this derivation; old structured operands must not override expr.
            transforms[index]["params"] = merged
        else:
            transforms[index]["params"] = {**existing, **merged}
    return patched
