"""TD-0203: an intake output format outside ``report_delivery.CAPABILITIES`` is refused.

``json`` is in neither the ``params_report`` schema enum nor the capability registry, so
the runtime normaliser would reject the report op at RUN time. The builder must fail loud
at BUILD time instead (the positive half lives in
``test_intake_builder.py::test_three_report_specs_are_schema_valid``).
"""

from __future__ import annotations

from services.runtime.ai.intake_builder import build_from_mapped
from services.runtime.ai.intake_mapper import map_intake
from services.runtime.report_delivery.capabilities import CAPABILITIES
from services.tests.test_intake_builder import TENANT, _multi_output_intake


def test_report_format_outside_capabilities_is_refused():
    assert "json" not in CAPABILITIES
    intake = _multi_output_intake([
        {"name": "A", "format": "xlsx", "description": "a"},
        {"name": "C", "format": "json", "description": "c"},
    ])
    mapped = map_intake(intake, tenant_id=TENANT).as_dict()
    res = build_from_mapped(intake, mapped, tenant_id=TENANT, name="json out")
    assert res["ok"] is False
    assert res.get("issues")
