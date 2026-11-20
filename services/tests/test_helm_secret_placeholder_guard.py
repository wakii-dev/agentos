"""An unreplaced AGENTOS_DB_URL placeholder must fail the render (TD-0133).

Before the team-session store dropped its in-memory fallback, rendering a chart with
``AGENTOS_DB_URL`` still set to ``REPLACE-ME-DB-URL`` merely degraded: drafts lived in
process memory. The store now REFUSES a non-PostgreSQL DSN at construction, and because the
store is a lazy singleton the pods still report Ready — so the same mistake produces a
cluster that looks healthy while every ``/teach/*`` request returns 500. A deploy gate must
never hand the application a value it is guaranteed to reject.

The guard is deliberately scoped to that ONE key: the other ``REPLACE-ME`` placeholders are
not supplied by ``scripts/deploy/deploy-prod.sh`` either, so failing on them would block the
real production deploy. That asymmetry is asserted here so nobody "tidies" it away.
"""
from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
# Chart DIRECTORY names are deployment coordinates (release/service/namespace/host
# move together) and T-35 did that rename: ``infra/helm/agentos-{api,worker}``. The
# v2-named dirs no longer exist, so the previous list pointed at paths that are gone
# and every render here failed — invisible in CI because this module is skipped when
# helm is absent from the image (see ``pytestmark`` below).
CHARTS = ("agentos-api", "agentos-worker")

pytestmark = pytest.mark.skipif(
    shutil.which("helm") is None, reason="helm is not installed in this environment"
)


def _render(chart: str, *extra: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["helm", "template", chart, str(ROOT / "infra" / "helm" / chart), *extra],
        capture_output=True,
        text=True,
    )


@pytest.mark.parametrize("chart", CHARTS)
def test_the_default_placeholder_fails_the_render(chart: str) -> None:
    result = _render(chart)
    assert result.returncode != 0, "a placeholder DSN must not render"
    assert "AGENTOS_DB_URL is still the placeholder" in result.stderr


@pytest.mark.parametrize("chart", CHARTS)
def test_a_real_dsn_renders_even_with_other_placeholders_left(chart: str) -> None:
    """The guard must not block the real deploy, which leaves other placeholders in place."""
    result = _render(
        chart, "--set-string", "secrets.AGENTOS_DB_URL=postgresql://u:p@h:5432/agentos"
    )
    assert result.returncode == 0, result.stderr


# Under ESO the DSN is built from environment facts (spec prod-readiness R-3): the PG hosts
# and DB name are `required`, so this render passes them as the prod helm args do.
ESO_DB_ARGS = {
    "agentos-api": ("--set-string", "externalSecrets.db.host=pg.example",
                    "--set-string", "externalSecrets.db.name=agentos",
                    "--set-string", "externalSecrets.db.directHost=pg-direct.example"),
    "agentos-worker": ("--set-string", "externalSecrets.db.host=pg.example",
                       "--set-string", "externalSecrets.db.name=agentos"),
}


@pytest.mark.parametrize("chart", CHARTS)
def test_the_external_secrets_path_renders(chart: str) -> None:
    """In deployed environments the Secret comes from ESO and this block is not rendered."""
    result = _render(chart, "--set", "externalSecrets.useExternalSecrets=true",
                     *ESO_DB_ARGS[chart])
    assert result.returncode == 0, result.stderr


OVERLAYS = sorted((ROOT / "infra" / "helm").glob("values-*.yaml")) + sorted(
    (ROOT / "infra" / "helm" / "regions").glob("values-*.yaml")
)


@pytest.mark.parametrize("chart", CHARTS)
def test_every_documented_overlay_still_renders(chart: str) -> None:
    """The repo's own deploy overlays must not be collateral damage of the guard.

    Added 2026-07-27 in review: all nine overlays (the ones
    ``docs/devops-deployment/DEVOPS-HANDOFF.md`` tells DevOps to pick from) set only
    ``env.AGENTOS_DB_URL`` and left ``secrets.AGENTOS_DB_URL`` at the placeholder, so the
    guard failed every documented render. They now declare the secret-manager sentinel.
    """
    assert OVERLAYS, "no overlays found — the glob is wrong"
    for overlay in OVERLAYS:
        result = _render(chart, "-f", str(overlay))
        assert result.returncode == 0, f"{overlay.name}: {result.stderr}"


def test_the_bootstrap_supplies_a_dsn() -> None:
    """``install-all.sh`` renders these charts with default values, so it MUST pass a DSN.

    Added 2026-07-27 in review: it did not, so the documented quick start aborted at the app
    install step. Since GitLab #1579 the only target is dev EKS: the DSN is written into the
    generated real-values file of each chart (tmp/dev-eks/secrets/agentos-<svc>.secret.yaml,
    built from the env's generated PG password) and that file is passed with -f. Asserted on
    the guarantee (a DSN key in the generated file + that file reaching helm), not on names.
    """
    script = (ROOT / "infra" / "helm" / "bootstrap" / "install-all.sh").read_text(encoding="utf-8")
    assert re.search(r"secrets:\\n  AGENTOS_DB_URL: ", script), (
        "install-all.sh must write AGENTOS_DB_URL into the generated chart secret file")
    secret_file_arg = re.search(r'-f\s+"?\$?\{?[A-Za-z_][A-Za-z0-9_]*\}?/[^"\s]*secret\.yaml"?', script)
    assert secret_file_arg, "install-all.sh must pass the generated chart secret file with -f"
