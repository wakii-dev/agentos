"""AD-2 — a presigned upload URL may never name the PREVIOUS platform's object store.

Why this file exists
--------------------
E2E 1 scenario O-3 failed with a 404: the code default for ``s3_external_url``
was the previous platform's host, and the **worker** chart — the component that
actually mints the presigned PUT a machine uploads to — did not set
``AGENTOS_S3_EXTERNAL_URL`` at all. Each side's own tests were green; only the
seam was wrong (rules §8.5), so these tests are written **at the seam**: the
Python default, the charts that override it, and the fallback in between.

The old host is not merely wrong — ADR-0069 forbids a v3 default from carrying
the previous platform's name, because that deployment owns port 80 on a
developer machine and *answers* the request instead of failing, which is how a
tenant artifact gets uploaded to another system's bucket.

Red-when-reverted (rules §13.3.4): restoring the old default, dropping the key
from either chart, or dropping the ``:8080`` hostPort each fails exactly one test
below.
"""
from __future__ import annotations

import importlib
from pathlib import Path

import pytest
import yaml

REPO = Path(__file__).resolve().parents[2]
HELM = REPO / "infra" / "helm"

#: The previous platform's object store. A substring, not an equality check, so
#: every shape of the host is caught.
#: naming-ignore: names the forbidden v2 identifier in order to forbid it
V2_NAME = "agentops"  # naming-ignore: the string under test IS the banned name

#: The former kind ingress HTTP port (kind removed, GitLab #1588: containerPort 80 →
#: hostPort 8080). v2 keeps 80, so a v3 external URL without this port reaches v2.
LOCAL_EXTERNAL_URL = "http://s3.agentos.test:8080"

ENV_KEY = "AGENTOS_S3_EXTERNAL_URL"


def _env(chart: str, values: str) -> dict:
    loaded = yaml.safe_load((HELM / chart / values).read_text(encoding="utf-8"))
    return (loaded or {}).get("env", {}) or {}


def test_the_code_default_for_the_presigned_host_is_empty() -> None:
    """Empty, so a missing env degrades to the internal endpoint, not to v2.

    RED when the default becomes a hostname again: the whole point is that no
    deployment inherits an object-store host it does not own.
    """
    from services.api.config import Settings

    default = Settings.model_fields["s3_external_url"].default
    assert default == "", f"expected an empty default, got {default!r}"


def test_the_no_pydantic_fallback_agrees_with_settings() -> None:
    """``config_fallback`` mirrors ``Settings`` field-for-field by construction.

    It is a hand-copied class (see its docstring), which is precisely why it
    drifted: the v2 host was written twice and fixed once would have left the
    fallback wrong. Reloaded with the variable unset so this reads the *default*
    rather than whatever the test runner exports.
    """
    import services.api.config_fallback as module

    monkey = pytest.MonkeyPatch()
    try:
        monkey.delenv(ENV_KEY, raising=False)
        reloaded = importlib.reload(module)
        assert reloaded._Fallback.s3_external_url == ""
    finally:
        monkey.undo()
        importlib.reload(module)


def test_an_empty_external_url_presigns_against_the_internal_endpoint() -> None:
    """The fallback is `s3_external_url or s3_endpoint` — asserted, not assumed.

    This is what makes an empty default *safe* instead of merely blank: the
    client still builds, and it names the cluster-internal MinIO, which fails
    loudly from outside the cluster rather than silently reaching another one.
    """
    boto3 = pytest.importorskip("boto3")
    assert boto3  # the import is the point; the client is built below
    from services.api.config import settings
    from services.infra import s3_client

    monkey = pytest.MonkeyPatch()
    try:
        monkey.setattr(settings, "s3_external_url", "", raising=False)
        monkey.setattr(settings, "s3_endpoint", "http://minio.internal:9000", raising=False)
        client = s3_client.get_s3_presign_client()
        assert client.meta.endpoint_url == "http://minio.internal:9000"
    finally:
        monkey.undo()


@pytest.mark.parametrize("chart", ["agentos-api", "agentos-worker"])
def test_both_charts_set_the_presigned_host(chart: str) -> None:
    """The worker needs it as much as the api — it is the one that presigns.

    RED when the key is dropped from either chart: that exact omission on the
    worker is the bug E2E 1 hit (handoff v3-e2e-device §4), and it was invisible
    because the api — where a human checks by hand — was configured correctly.
    """
    env = _env(chart, "values.yaml")
    assert ENV_KEY in env, f"{chart}/values.yaml must set {ENV_KEY}"
    assert V2_NAME not in env[ENV_KEY], f"{chart} names the v2 object store: {env[ENV_KEY]}"


@pytest.mark.parametrize("chart", ["agentos-api", "agentos-worker"])
def test_the_base_chart_ships_no_presigned_host(chart: str) -> None:
    """TD-0519: the base ``values.yaml`` is the prod-shared chart — it names NO host.

    A dev hostname (`http://s3.agentos.test`) in the base would ride into any
    deployment whose overlay forgets the key, presigning URLs against a host that
    deployment does not own. Empty degrades to the internal endpoint (asserted
    above); the real host is overlay data (kind: values-local.yaml; CI/prod: env.ci).

    RED when a hostname is put back into either base chart.
    """
    assert _env(chart, "values.yaml")[ENV_KEY] == "", (
        f"{chart}/values.yaml must leave {ENV_KEY} empty — the overlay owns the host"
    )


@pytest.mark.parametrize("chart", ["agentos-api", "agentos-worker"])
def test_the_local_overlays_carry_the_kind_ingress_port(chart: str) -> None:
    """`:8080`, because SigV4 signs the `host` header — the port is in the signature.

    The MinIO ingress deliberately does not rewrite the upstream Host
    (`agentos-api/templates/minio-ingress.yaml`), so the URL that gets signed
    must be the one a machine dials. Without the port it is v2's :80.
    """
    env = _env(chart, "values-local.yaml")
    assert env.get(ENV_KEY) == LOCAL_EXTERNAL_URL, (
        f"{chart}/values-local.yaml must presign against {LOCAL_EXTERNAL_URL}"
    )


def test_the_two_local_overlays_do_not_disagree() -> None:
    """One object store, one external name.

    An api/worker split is the failure mode this whole file exists for, so it is
    asserted directly rather than left to two independent equality checks.
    """
    api = _env("agentos-api", "values-local.yaml").get(ENV_KEY)
    worker = _env("agentos-worker", "values-local.yaml").get(ENV_KEY)
    assert api == worker, f"api presigns {api!r}, worker presigns {worker!r}"


def test_no_v2_object_store_host_is_left_in_the_config_modules() -> None:
    """Grep the two files that held the default, not just the parsed value.

    A comment is allowed to *mention* `s3.agentops.test` (both files explain why
    the default changed); a line of code that assigns it is not.
    """
    for name in ("config.py", "config_fallback.py"):
        path = REPO / "services" / "api" / name
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            code = line.split("#", 1)[0]
            assert "agentops.test" not in code, f"{name}:{number} assigns a v2 host: {line.strip()}"
