"""An unreplaced AGENTOS_DB_URL placeholder must fail the render (TD-0133).

Before the team-session store dropped its in-memory fallback, rendering a chart with
``AGENTOS_DB_URL`` still set to ``REPLACE-ME-DB-URL`` merely degraded: drafts lived in
process memory. The store now REFUSES a non-PostgreSQL DSN at construction, and because the
store is a lazy singleton the pods still report Ready — so the same mistake produces a
cluster that looks healthy while every ``/teams/*`` request returns 500. A deploy gate must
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


@pytest.mark.parametrize("chart", CHARTS)
def test_the_external_secrets_path_renders(chart: str) -> None:
    """In deployed environments the Secret comes from ESO and this block is not rendered."""
    result = _render(chart, "--set", "externalSecrets.useExternalSecrets=true")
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


def test_the_local_bootstrap_supplies_a_dsn() -> None:
    """``install-all.sh`` renders these charts with default values, so it MUST pass a DSN.

    Added 2026-07-27 in review: it did not, so the documented local quick start
    (``bash infra/helm/bootstrap/install-all.sh``) aborted at the app install step.
    """
    script = (ROOT / "infra" / "helm" / "bootstrap" / "install-all.sh").read_text(encoding="utf-8")
    assert "secrets.AGENTOS_DB_URL=" in script
    # …and a chart-local (gitignored) secret.yaml must still win over that fallback.
    # Asserted on BEHAVIOUR, not on the script's variable names: T-35 rewrote this
    # script and the previous literals (`infra/helm/$1/secret.yaml`, `-f "$secret_file"`)
    # stopped existing while the guarantee itself did not change. Pinning the
    # implementation made this module red at HEAD without anything being wrong —
    # and silently so, because it is skipped wherever helm is not installed.
    secret_file_arg = re.search(r'-f\s+"?\$?\{?[A-Za-z_][A-Za-z0-9_]*\}?/secret\.yaml"?', script)
    assert secret_file_arg, "install-all.sh must pass a chart-local secret.yaml with -f"
    fallback = script.index("secrets.AGENTOS_DB_URL=")
    assert secret_file_arg.start() < fallback, (
        "the chart-local secret.yaml branch must be tried BEFORE the --set-string DSN "
        "fallback, otherwise the fallback wins and a real secret file is ignored"
    )
