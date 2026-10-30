"""Chart facts the device channel depends on — asserted, not assumed.

Two things a deployment decides and no code can recover from (review findings
**P2-4** and **P2-5**):

1. **Where a machine dials.** ``AGENTOS_EDGE_GATEWAY_URL`` is handed to every
   laptop in the enrolment response (``DeviceEnrollResponse.gateway_url``) and
   the Cowork host dials exactly that. A base chart that carries a developer's
   ingress port hands it to every deployment that does not override it — the
   same class of bug as AD-2, where the *code* default named the previous
   platform's object store and a machine was told to upload to another system
   (see the sibling ``test_de_s3_external_url.py``, which pins that one).

2. **How many gateway replicas.** ADR-0066 §4 says ≥ 2 and alternative A5
   rejects a single-instance channel outright — that is the reason the WSS
   surface is a separate deployment and not part of ``agentos-api``. R-6's
   chaos gate kills one pod mid-job and expects the lease to move to another;
   with one replica there is nowhere for it to move and every attached machine
   drops on any restart.

Deliberately a separate module from the S3 one so the file name says what is
being checked; the three-line YAML read is repeated rather than shared because
making tests depend on each other's helpers is the worse trade.
"""
from __future__ import annotations

from pathlib import Path

import pytest
import yaml

REPO = Path(__file__).resolve().parents[2]
HELM = REPO / "infra" / "helm"

ENV_GATEWAY_URL = "AGENTOS_EDGE_GATEWAY_URL"

#: The former kind ingress HTTPS port (kind removed, GitLab #1588: containerPort 443 →
#: hostPort 8443). v2 keeps 443, so a v3 URL without this port reaches v2.
LOCAL_GATEWAY_URL = "wss://agentos.test:8443/edge/connect"

#: Both services read the variable, so both charts must carry it.
CHARTS = ["agentos-api", "agentos-worker"]


def _values(chart: str, values: str) -> dict:
    loaded = yaml.safe_load((HELM / chart / values).read_text(encoding="utf-8"))
    return loaded or {}


def _env(chart: str, values: str) -> dict:
    return _values(chart, values).get("env", {}) or {}


@pytest.mark.parametrize("chart", CHARTS)
def test_the_base_chart_hands_out_a_wss_url_with_no_developer_port(chart: str) -> None:
    """The base value must be deployable as-is — no kind hostPort in it.

    RED when `:8443` goes back into `values.yaml`: every deployment that takes
    the base value would tell its machines to dial a port only a developer's
    kind cluster listens on, and the failure would surface as "linking works but
    the machine never comes online".
    """
    env = _env(chart, "values.yaml")
    assert ENV_GATEWAY_URL in env, f"{chart}/values.yaml must set {ENV_GATEWAY_URL}"
    url = env[ENV_GATEWAY_URL]
    assert url.startswith("wss://"), url
    assert ":8443" not in url and ":8080" not in url, (
        f"{chart}/values.yaml carries a kind hostPort: {url}")
    # ADR-0069: a v3 default never names the previous platform.
    assert "agentops" not in url, url  # naming-ignore: the banned name is the subject


@pytest.mark.parametrize("chart", CHARTS)
def test_the_local_overlay_carries_the_kind_ingress_port(chart: str) -> None:
    """A laptop outside the cluster reaches the kind ingress on 8443."""
    env = _env(chart, "values-local.yaml")
    assert env.get(ENV_GATEWAY_URL) == LOCAL_GATEWAY_URL, (
        f"{chart}/values-local.yaml must dial {LOCAL_GATEWAY_URL}")


def test_the_two_overlays_do_not_disagree() -> None:
    """One channel, one address.

    Both the api and the worker resolve this variable, and the enrolment
    response can be served by either; a split would make the address a machine
    dials depend on which pod answered.
    """
    api = _env("agentos-api", "values-local.yaml").get(ENV_GATEWAY_URL)
    worker = _env("agentos-worker", "values-local.yaml").get(ENV_GATEWAY_URL)
    assert api == worker, f"api hands out {api!r}, worker hands out {worker!r}"


def test_the_gateway_url_matches_the_ingress_path_the_chart_publishes() -> None:
    """The URL must point at the path the gateway's own ingress serves.

    The edge chart deliberately does **not** rewrite (`/edge/connect` in and
    out), so a URL naming any other path would 404 at the ingress while every
    unit test stayed green.
    """
    gateway = _values("agentos-edge-gateway", "values.yaml")
    path = gateway["ingress"]["path"]
    url = _env("agentos-api", "values-local.yaml")[ENV_GATEWAY_URL]
    assert path == "/edge", path
    assert url.split("agentos.test:8443", 1)[1].startswith(path), (
        f"{url} does not start with the ingress path {path}")


def test_the_gateway_runs_more_than_one_replica() -> None:
    """ADR-0066 §4 / alternative A5 / R-6 chaos gate.

    RED at `replicaCount: 1`: a restart would drop every attached machine and
    the "kill a pod, the lease moves" exit gate would have nowhere to move to.
    """
    replicas = _values("agentos-edge-gateway", "values.yaml")["replicaCount"]
    assert replicas >= 2, (
        f"agentos-edge-gateway runs {replicas} replica(s); ADR-0066 §4 requires ≥ 2")


def test_the_gateway_chart_commits_no_real_secret() -> None:
    """The internal token and the signing public key are placeholders in git.

    The real values arrive from the gitignored `secret.yaml`. RED if somebody
    pastes a live token into the chart — and the signing **seed** must never
    appear here at all: the gateway verifies credentials and must not be able to
    mint one (ADR-0066 §3, alternative A7).
    """
    secrets = _values("agentos-edge-gateway", "values.yaml").get("secrets", {})
    assert set(secrets) == {
        "AGENTOS_EDGE_INTERNAL_TOKEN", "AGENTOS_EDGE_SIGNING_PUBKEY"}
    for key, value in secrets.items():
        assert value.startswith("REPLACE-ME"), f"{key} looks like a real value"
    assert "AGENTOS_EDGE_SIGNING_KEY" not in secrets, (
        "the private signing seed belongs to the core, never to the gateway")
