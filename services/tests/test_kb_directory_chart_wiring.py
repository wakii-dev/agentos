"""The worker chart carries the identity-directory secret KB notifications need.

Found on the kind E2E of spec kb-doc-faq-lifecycle (S5): ADR-0097 moved "who is Cấp 2
of department X" to the identity directory (``knowledge/kb_directory`` →
``keycloak_client.get_keycloak_admin_client``), and KB notifications are delivered in
the WORKER (events + the ``kb-lifecycle-daily`` job). Only the api chart carried
``AGENTOS_KEYCLOAK_ADMIN_CLIENT_SECRET``, so on a real cluster every lead notification
failed with ``directory_unavailable``. Unit tests used a fake directory and could not
see it.
"""
from __future__ import annotations

import re
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[2]
WORKER = REPO / "infra" / "helm" / "agentos-worker"
KEY = "AGENTOS_KEYCLOAK_ADMIN_CLIENT_SECRET"


def test_the_runtime_reads_the_directory_secret_by_this_name():
    from services.runtime import keycloak_client

    assert keycloak_client.ADMIN_SECRET_KEY == KEY


def test_worker_values_declare_the_directory_secret():
    values = yaml.safe_load((WORKER / "values.yaml").read_text(encoding="utf-8"))
    assert KEY in (values.get("secrets") or {})


def test_worker_secret_example_documents_it():
    assert KEY in (WORKER / "secret.yaml.example").read_text(encoding="utf-8")


def test_worker_external_secret_maps_it():
    # 4f673c54 turned the template into an ``(list ENV path property)`` row table, so the key
    # no longer appears as ``KEY:``; pin the row — same Vault path/property as the api chart.
    text = (WORKER / "templates" / "externalsecret.yaml").read_text(encoding="utf-8")
    assert re.search(rf'\(list\s+"{KEY}"\s+"keycloak"\s+"admin_client_secret"\)', text)
