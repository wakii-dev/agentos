"""Tests for extended fetch type config_schema + step schema (D0.1, D0.3)."""
from __future__ import annotations

import pytest
from jsonschema import ValidationError, validate


class TestRecordedStepSchema:
    def test_valid_step(self):
        from services.runtime.skill_types._schemas import RECORDED_STEP_SCHEMA
        step = {
            "seq": 0,
            "action": "navigate",
            "url": "https://portal.example.com/login",
            "description_auto": "Navigate to login page",
        }
        validate(step, RECORDED_STEP_SCHEMA)

    def test_step_with_selectors(self):
        from services.runtime.skill_types._schemas import RECORDED_STEP_SCHEMA
        step = {
            "seq": 1,
            "action": "click",
            "selectors": [
                {"strategy": "data-testid", "value": "login-btn"},
                {"strategy": "css", "value": "#login-button"},
            ],
        }
        validate(step, RECORDED_STEP_SCHEMA)

    def test_step_invalid_action(self):
        from services.runtime.skill_types._schemas import RECORDED_STEP_SCHEMA
        step = {"seq": 0, "action": "invalid_action"}
        with pytest.raises(ValidationError):
            validate(step, RECORDED_STEP_SCHEMA)

    def test_step_missing_seq(self):
        from services.runtime.skill_types._schemas import RECORDED_STEP_SCHEMA
        step = {"action": "click"}
        with pytest.raises(ValidationError):
            validate(step, RECORDED_STEP_SCHEMA)

    def test_step_sensitive_field(self):
        from services.runtime.skill_types._schemas import RECORDED_STEP_SCHEMA
        step = {
            "seq": 2,
            "action": "input",
            "selectors": [{"strategy": "css", "value": "#password"}],
            "value": None,
            "sensitive": True,
        }
        validate(step, RECORDED_STEP_SCHEMA)

    def test_steps_array_schema(self):
        from services.runtime.skill_types._schemas import RECORDED_STEPS_ARRAY_SCHEMA
        steps = [
            {"seq": 0, "action": "navigate", "url": "https://x.com"},
            {"seq": 1, "action": "click", "selectors": [{"strategy": "text", "value": "Login"}]},
        ]
        validate(steps, RECORDED_STEPS_ARRAY_SCHEMA)


class TestCapturePageStep:
    """Spec cowork-sheet-row-enrich H1: ``capture_page`` saves the page's HTML through
    the download watcher. RED when the action is dropped from the enum."""

    def test_a_read_page_recording_validates(self):
        from services.runtime.skill_types._schemas import RECORDED_STEPS_ARRAY_SCHEMA
        steps = [
            {"seq": 0, "action": "navigate", "url": "${url}"},
            {"seq": 1, "action": "wait", "timeout_seconds": 5},
            {"seq": 2, "action": "capture_page"},
        ]
        validate(steps, RECORDED_STEPS_ARRAY_SCHEMA)

    def test_capture_page_needs_no_selector_and_takes_a_filename(self):
        from services.runtime.skill_types._schemas import RECORDED_STEP_SCHEMA
        validate({"seq": 2, "action": "capture_page"}, RECORDED_STEP_SCHEMA)
        validate({"seq": 2, "action": "capture_page", "filename": "page.html"},
                 RECORDED_STEP_SCHEMA)

    @pytest.mark.parametrize("filename", ["", "../page.html", "a/b.html", "a\\b.html",
                                          ".page.html", "x" * 201, 7])
    def test_a_filename_that_is_not_a_bare_name_is_refused(self, filename):
        from services.runtime.skill_types._schemas import RECORDED_STEP_SCHEMA
        with pytest.raises(ValidationError):
            validate({"seq": 2, "action": "capture_page", "filename": filename},
                     RECORDED_STEP_SCHEMA)

    def test_unknown_fields_ride_along_because_the_step_schema_is_open(self):
        """The step schema is OPEN (no ``additionalProperties: false``): recorders add
        fields (``tags``, ``effect``…) the server does not own. A ``capture_page`` with an
        extra field validates exactly like every other action does."""
        from services.runtime.skill_types._schemas import RECORDED_STEP_SCHEMA
        assert "additionalProperties" not in RECORDED_STEP_SCHEMA
        validate({"seq": 2, "action": "capture_page", "effect": "read", "tags": ["x"]},
                 RECORDED_STEP_SCHEMA)


class TestFetchConfigSchemaExtended:
    def test_old_config_still_validates(self):
        from services.runtime.skill_types import get_config_schema
        schema = get_config_schema("fetch")
        old_config = {"source_url": "https://portal.example.com", "page_path": "/reports"}
        validate(old_config, schema)

    def test_new_recording_config_validates(self):
        from services.runtime.skill_types import get_config_schema
        schema = get_config_schema("fetch")
        new_config = {
            "access_method": "browser_recording",
            "recording_id": "rec_abc123def4",
            "dynamic_params": {"date": "2026-05-25"},
            "output": {"type": "file", "save_to": "minio"},
        }
        validate(new_config, schema)

    def test_mixed_old_and_new_config(self):
        from services.runtime.skill_types import get_config_schema
        schema = get_config_schema("fetch")
        config = {
            "source_url": "https://portal.example.com",
            "page_path": "/reports",
            "access_method": "browser_recording",
            "recording_id": "rec_xyz",
            "session_phase_end": 3,
        }
        validate(config, schema)

    def test_invalid_access_method_fails(self):
        from services.runtime.skill_types import get_config_schema
        schema = get_config_schema("fetch")
        config = {"access_method": "foo"}
        with pytest.raises(ValidationError):
            validate(config, schema)

    def test_schema_has_recording_properties(self):
        from services.runtime.skill_types import get_config_schema
        schema = get_config_schema("fetch")
        props = schema["properties"]
        assert "access_method" in props
        assert "recording_id" in props
        assert "dynamic_params" in props
        assert "session_phase_end" in props
        assert "output" in props
