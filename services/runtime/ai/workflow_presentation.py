"""Generic, factual workflow explanation from a persisted v2 build."""
from __future__ import annotations

_LABELS = {
    "filter": "Lọc dữ liệu", "join": "Ghép các nguồn dữ liệu", "merge": "Ghép các nguồn dữ liệu",
    "group": "Tổng hợp dữ liệu", "reconcile": "Đối chiếu dữ liệu", "derive": "Tính các cột kết quả",
    "pivot": "Sắp xếp lại bảng", "unpivot": "Chuyển đổi bảng", "normalize": "Chuẩn hóa dữ liệu",
    "extract": "Trích xuất dữ liệu",
}


def from_setup(setup: dict | None) -> dict | None:
    """Return a display snapshot only when the reviewed build exists."""
    if not isinstance(setup, dict):
        return None
    built = setup.get("built")
    if not isinstance(built, dict):
        return None
    columns = built.get("columns")
    intake = built.get("intake")
    if not isinstance(columns, list) or not isinstance(intake, dict):
        return None
    sources = {
        source.get("file")
        for column in columns if isinstance(column, dict)
        for source in (column.get("sources") if isinstance(column.get("sources"), list) else [])
        if isinstance(source, dict) and source.get("file")
    }
    output = setup.get("output_config")
    filename = output.get("filename", "").strip() if isinstance(output, dict) and isinstance(output.get("filename"), str) else ""
    target = f" vào tệp {filename}" if filename else ""
    overview = (f"Quy trình dùng {len(sources)} nguồn dữ liệu để tạo {len(columns)} cột kết quả{target}."
                if sources else f"Quy trình tạo {len(columns)} cột kết quả{target} từ dữ liệu đã cung cấp.")
    transforms = intake.get("transforms")
    steps = []
    for item in transforms if isinstance(transforms, list) else []:
        if not isinstance(item, dict):
            continue
        label = _LABELS.get(str(item.get("op") or ""), "Xử lý dữ liệu")
        description = item.get("description")
        description = description.strip() if isinstance(description, str) else ""
        steps.append(f"{label}: {description}" if description else label)
    if filename:
        steps.append(f"Xuất báo cáo {filename}")
    return {"schema_version": 1, "overview": overview, "steps": steps}
