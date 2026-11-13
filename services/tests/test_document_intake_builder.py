"""Document-ingestion coverage split from the legacy-sized intake builder suite."""

from services.runtime.ai.intake_builder import build_from_mapped
from services.runtime.ai.intake_mapper import map_intake
from services.runtime.ai.intake_schema import validate_intake


def test_document_upload_builds_fetch_not_tabular_merge():
    intake = {
        "goal": "Đọc nguyên văn tài liệu người dùng tải lên",
        "sources": [{
            "name": "Tài liệu đầu vào", "kind": "file", "auth": "none", "role": "input",
            "content_kind": "document", "description": "PDF, DOCX, HTML hoặc Markdown",
        }],
        "sessions": [],
        "transforms": [{
            "op": "normalize", "from_ref": "Tài liệu đầu vào",
            "params": {"field": "<toàn bộ nội dung văn bản>", "ops": ["trim"]},
            "description": "Giữ nguyên văn và xóa khoảng trắng thừa",
        }],
        "output": [{"name": "Nội dung chuẩn hóa", "format": "txt"}],
        "schedule": {"mode": "manual"},
    }
    validate_intake(intake)
    mapped = map_intake(intake, tenant_id="fptshop").as_dict()
    result = build_from_mapped(intake, mapped, tenant_id="fptshop", name="Đọc tài liệu")
    assert result["ok"] is True, result.get("issues")
    assert len(result["definition"]["steps"]) == 1
    spec = result["definition"]["steps"][0]["config"]["skill_spec"]
    assert spec["inputs"][0]["type"] == "document"
    assert spec["outputs"][0]["type"] == "document"
    assert spec["operations"] == [{
        "id": "op_fetch_tai_lieu_au_vao", "kind": "fetch",
        "params": {"source": "upload", "name": "tai_lieu_au_vao_upload", "content_kind": "document"},
    }]
