from services.api._v2_setup_derive import build_engine_inputs_from_slots
from services.api._v2_setup_contracts import missing_example_data


def _session() -> dict:
    return {
        "intake_spec": {
            "sample_columns": {
                "upload_1": {
                    "files": [{"filename": "input.xlsx", "columns": ["sku"],
                               "row_sample": [{"sku": "A"}]}],
                    "columns": ["sku"],
                },
                "expected": {
                    "files": [{"filename": "expected.xlsx", "columns": ["total"],
                               "row_sample": [{"total": 1}]}],
                    "columns": ["total"],
                },
            }
        }
    }


def test_empty_slot_selection_restores_persisted_v2_samples() -> None:
    inputs, expected = build_engine_inputs_from_slots(_session(), [], "")

    assert [item["name"] for item in inputs] == ["input"]
    assert inputs[0]["columns"] == ["sku"]
    assert expected["name"] == "expected"
    assert expected["columns"] == ["total"]


def test_explicit_unknown_slots_do_not_silently_fallback() -> None:
    inputs, expected = build_engine_inputs_from_slots(
        _session(), ["does-not-exist"], "does-not-exist"
    )

    assert inputs == []
    assert expected["columns"] == []


def test_missing_samples_return_friendly_error_before_llm() -> None:
    error = missing_example_data([], {"columns": []})

    assert error == {
        "ok": False,
        "error": "MISSING_INPUT_SAMPLE",
        "message_vi": "Không tìm thấy dữ liệu đầu vào đã lưu. Hãy quay lại bước 2 và tải dữ liệu.",
    }
