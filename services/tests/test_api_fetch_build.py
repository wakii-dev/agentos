"""API fetch source — build side (spec ``docs/specs/teams-new-api-fetch-source.html``).

Split from ``test_api_fetch.py`` (size budget): ``_intake_build_parts.build_api_skill``
and ``intake_builder.build_from_mapped`` turn an api source into a runnable fetch skill.
Deterministic, no network, no vault.
"""
from __future__ import annotations


class TestBuildApiSkill:
    def test_build_api_skill_shape(self):
        from services.runtime.ai._intake_build_parts import build_api_skill

        spec, node = build_api_skill(0, {"name": "API ERP", "url": "https://erp.test/api"})
        assert spec["skill_type"] == "fetch"
        op = spec["operations"][0]
        assert op["kind"] == "fetch"
        assert op["params"]["source"] == "api"
        assert op["params"]["url"] == "https://erp.test/api"
        assert op["params"]["method"] == "GET"
        assert node["type"] == "fetch"
        # the built spec is schema-valid (runnable, not a stub).
        from services.runtime.specs.validator import validate_skill_spec

        assert validate_skill_spec(spec).ok

    def test_build_api_skill_empty_url_ok(self):
        # The url may start empty (filled post-build via fetch-config).
        from services.runtime.ai._intake_build_parts import build_api_skill

        spec, _node = build_api_skill(1, {"name": "API kho"})
        assert spec["operations"][0]["params"]["url"] == ""
        from services.runtime.specs.validator import validate_skill_spec

        assert validate_skill_spec(spec).ok


class TestBuildFromMappedApiSource:
    def test_api_source_builds_a_runnable_fetch_skill(self):
        from services.runtime.ai.intake_mapper import map_intake
        from services.runtime.ai.intake_builder import build_from_mapped
        from services.runtime.ai import intake_schema as s

        # Build a clean intake: an api source + a file source → join → output.
        intake = s.make_empty()
        intake["goal"] = "Đối soát API ERP với file kho."
        intake["sources"] = [
            {"name": "API ERP", "kind": "api", "auth": "none", "role": "input",
             "description": "Tồn kho từ ERP."},
            {"name": "File kho", "kind": "file", "auth": "none", "role": "input",
             "match": "*.xlsx", "description": "Tồn kho file."},
        ]
        intake["transforms"] = [
            {"op": "join", "params": {"on": ["SKU"], "how": "outer"},
             "description": "Gộp theo SKU."},
        ]
        intake["output"] = [{"name": "Chênh lệch", "format": "xlsx",
                             "description": "Lệch tồn."}]

        # The mapper marks kind=api → buildable (primitive api-fetch, unknown=False).
        proposal = map_intake(intake, tenant_id="fptshop")
        api_entry = next(m for m in proposal.mapped if m["element_ref"] == "sources[0]")
        assert api_entry["primitive"] == "api-fetch"
        assert api_entry["unknown"] is False

        result = build_from_mapped(
            intake, proposal.as_dict(), tenant_id="fptshop", name="Đối soát ERP")
        assert result["ok"] is True, result.get("issues")
        # No "chưa dựng được" refusal for the api source.
        issues_text = " ".join(result.get("issues") or [])
        assert "chưa dựng được" not in issues_text

        # The built definition carries an api fetch skill (skill_type fetch, source=api).
        definition = result["definition"]
        api_steps = []
        for step in definition["steps"]:
            spec = step.get("config", {}).get("skill_spec") or {}
            for op in spec.get("operations") or []:
                if op.get("kind") == "fetch" and (op.get("params") or {}).get("source") == "api":
                    api_steps.append((spec, op))
        assert api_steps, "expected a built api fetch skill in the definition"
        spec, op = api_steps[0]
        assert spec["skill_type"] == "fetch"
        assert op["params"]["source"] == "api"
