"""A template's JSON-number version must reach ``workflow_versions.version`` (TEXT) as text.

Fresh-DB regression (spec dev-env-eks): ``templates/cross_domain.fptshop_overview.v1.json``
has ``"version": 2`` → psycopg bound a smallint → ``operator does not exist: text = smallint``
and the API crash-looped at boot."""
from __future__ import annotations

import json
from pathlib import Path

from services.runtime.workflow_versions.seed import version_label

ROOT = Path(__file__).resolve().parents[2]


def test_number_becomes_text():
    assert version_label({"version": 2}) == "2"


def test_missing_or_empty_defaults():
    assert version_label({}) == "1.0.0"
    assert version_label({"version": ""}) == "1.0.0"


def test_string_kept():
    assert version_label({"version": "1.2.0"}) == "1.2.0"


def test_every_shipped_template_yields_text():
    for path in sorted((ROOT / "templates").glob("*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            assert isinstance(version_label(data), str), path.name
