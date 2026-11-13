"""agentos-mcp-external-gateway on a real cluster: TD-2080..2082 (CI deploy blockers).

* TD-2080 — the chart renders from what a fresh clone carries: its ``data/`` is a committed
  copy (no symlink, not gitignored) that ``scripts/sync_external_gateway_chart_data.py
  --check`` proves equal to the repo sources;
* TD-2081 — ``imagePullSecrets`` reaches the adapter, egress-proxy and vendor-mock pods;
* TD-2082 — the DNS egress rule follows ``dns.*`` (kube-dns pod ports + node-local cache
  addresses), the guard refuses a CIDR there;

and ``values-ci.example.yaml`` (the CI environment half, copied by DevOps) renders with a
registry data half: harbor images only, pull secret on every pod, CI DNS, RBAC = kind's.
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
CHART_REL = "infra/helm/agentos-mcp-external-gateway"
CHART = ROOT / CHART_REL
LOCAL, CI_EXAMPLE = CHART / "values-local.yaml", CHART / "values-ci.example.yaml"
SYNC = ROOT / "scripts" / "sync_external_gateway_chart_data.py"
NS = "agentos-external"
JWKS = {"keys": [{"kty": "RSA", "kid": "SAMPLE-KID", "use": "sig", "alg": "RS256",
                  "n": "sXchDaQebHnPiGvyDOAT4saGEUetSyo9MKLOoWFsueri23bOdgWp4Dy1Wl",
                  "e": "AQAB"}]}
POD_DEPLOYS = ("agentos-mcp-ext-adapter", "agentos-mcp-ext-proxy", "vendor-mock")
needs_helm = pytest.mark.skipif(shutil.which("helm") is None, reason="helm is not installed")
needs_git = pytest.mark.skipif(not (ROOT / ".git").exists(), reason="not a git checkout")


def _helm(tmp_path: Path, *values: Path | dict, chart: Path = CHART,
          sets: tuple[str, ...] = ()) -> subprocess.CompletedProcess[str]:
    jf = tmp_path / "jwks.json"
    jf.write_text(json.dumps(JWKS), encoding="utf-8")
    args = ["helm", "template", "agentos-mcp-external-gateway", str(chart), "-n", NS,
            "-f", str(chart / "values.yaml"), "--set-file", f"gatewayJwks={jf}"]
    for i, v in enumerate(values):
        if isinstance(v, dict):
            f = tmp_path / f"overlay-{i}.yaml"
            f.write_text(yaml.safe_dump(v), encoding="utf-8")
            v = f
        args += ["-f", str(v)]
    for s in sets:
        args += ["--set", s]
    return subprocess.run(args, capture_output=True, text=True)


def _docs(res: subprocess.CompletedProcess[str]) -> list[dict]:
    assert res.returncode == 0, res.stderr
    return [d for d in yaml.safe_load_all(res.stdout) if d]


def _by(docs: list[dict], kind: str) -> dict[str, dict]:
    return {d["metadata"]["name"]: d for d in docs if d["kind"] == kind}


def _dns_egress(docs: list[dict]) -> list[dict]:
    return _by(docs, "NetworkPolicy")["allow-dns-kube-dns-only"]["spec"]["egress"]


def _data_half() -> dict:
    """What render_external_gateway_values.py emits (values-local's DATA half = that render)."""
    loc = yaml.safe_load(LOCAL.read_text(encoding="utf-8"))
    return {"environment": loc["environment"], "egressProxy": loc["egressProxy"],
            "adapter": {"servers": loc["adapter"]["servers"],
                        "baseUrls": loc["adapter"]["baseUrls"]},
            "agentgateway-standalone": {"config": {"mcp": {
                "targets": loc["agentgateway-standalone"]["config"]["mcp"]["targets"]}}}}


# ── TD-2080: data is a committed, in-sync copy ─────────────────────────────────────────

def test_chart_data_is_in_sync_with_the_repo_sources():
    res = subprocess.run([sys.executable, str(SYNC), "--check"], capture_output=True, text=True)
    assert res.returncode == 0, res.stderr


def test_chart_data_has_no_symlink_and_covers_every_served_server():
    data = CHART / "data"
    assert data.is_dir() and not data.is_symlink()
    assert not [p for p in data.rglob("*") if p.is_symlink()]
    for key in yaml.safe_load(LOCAL.read_text(encoding="utf-8"))["adapter"]["servers"]:
        assert (data / "catalogs" / f"{key}.json").is_file(), key
        assert ((data / "profiles" / f"{key}.json").is_file()
                or (data / "profiles" / "synthetic" / f"{key}.json").is_file()), key
    assert (data / "fake_vendor.py").is_file()


@needs_git
def test_chart_data_is_not_gitignored():
    res = subprocess.run(["git", "check-ignore", f"{CHART_REL}/data/fake_vendor.py",
                          f"{CHART_REL}/data/profiles/zalo-oa.json"], cwd=ROOT,
                         capture_output=True, text=True)
    assert res.returncode == 1, "the chart's data/ is gitignored again (TD-2080)"


@needs_git
@needs_helm
def test_chart_renders_from_what_a_fresh_clone_carries(tmp_path):
    """Copy only the files git would ship (tracked + untracked-not-ignored) and render."""
    listed = subprocess.run(["git", "ls-files", "-co", "--exclude-standard", "--", CHART_REL],
                            cwd=ROOT, capture_output=True, text=True, check=True).stdout
    clone = tmp_path / "clone"
    for rel in filter(None, listed.splitlines()):
        src = ROOT / rel
        if src.is_file():
            dst = clone / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, dst)
    chart = clone / CHART_REL
    assert not (chart / "data").is_symlink()
    docs = _docs(_helm(tmp_path, chart / "values-local.yaml", chart=chart))
    assert "fake_vendor.py" in _by(docs, "ConfigMap")["vendor-mock-code"]["data"]
    _docs(_helm(tmp_path, chart / "values-ci.example.yaml", _data_half(), chart=chart,
                sets=("adapter.image.tag=ci-test",)))


# ── TD-2081: pull secrets on the chart's own pods ──────────────────────────────────────

@needs_helm
def test_image_pull_secrets_reach_every_chart_pod(tmp_path):
    docs = _docs(_helm(tmp_path, LOCAL, {"imagePullSecrets": [{"name": "harbor-frt"}]}))
    deploys = _by(docs, "Deployment")
    for name in POD_DEPLOYS:
        assert deploys[name]["spec"]["template"]["spec"]["imagePullSecrets"] == [
            {"name": "harbor-frt"}], name
    plain = _by(_docs(_helm(tmp_path, LOCAL)), "Deployment")      # kind: anonymous pulls
    assert not any("imagePullSecrets" in plain[n]["spec"]["template"]["spec"]
                   for n in POD_DEPLOYS)


@needs_helm
def test_guard_refuses_a_malformed_pull_secret(tmp_path):
    res = _helm(tmp_path, LOCAL, {"imagePullSecrets": ["harbor-frt"]})
    assert res.returncode != 0 and "imagePullSecrets entries must be {name" in res.stderr


# ── TD-2082: DNS egress follows the cluster ────────────────────────────────────────────

@needs_helm
def test_dns_default_is_kube_dns_pods_on_53_only(tmp_path):
    egress = _dns_egress(_docs(_helm(tmp_path, LOCAL)))
    assert egress == [{"to": [{"namespaceSelector": {"matchLabels": {
        "kubernetes.io/metadata.name": "kube-system"}},
        "podSelector": {"matchLabels": {"k8s-app": "kube-dns"}}}],
        "ports": [{"protocol": "UDP", "port": 53}, {"protocol": "TCP", "port": 53}]}]


@needs_helm
def test_dns_admits_coredns_port_and_node_local_cache(tmp_path):
    over = {"dns": {"kubeDns": {"ports": [53, 8053]},
                    "nodeLocal": {"addresses": ["169.254.20.10", "100.64.0.10"]}}}
    pods, node_local = _dns_egress(_docs(_helm(tmp_path, LOCAL, over)))
    assert {(p["protocol"], p["port"]) for p in pods["ports"]} == {
        ("UDP", 53), ("TCP", 53), ("UDP", 8053), ("TCP", 8053)}
    assert node_local["to"] == [{"ipBlock": {"cidr": "169.254.20.10/32"}},
                                {"ipBlock": {"cidr": "100.64.0.10/32"}}]
    assert node_local["ports"] == [{"protocol": "UDP", "port": 53},
                                   {"protocol": "TCP", "port": 53}]


@needs_helm
@pytest.mark.parametrize("over, msg", [
    ({"dns": {"nodeLocal": {"addresses": ["100.64.0.0/10"]}}}, "single IPv4 addresses"),
    ({"dns": {"nodeLocal": {"addresses": ["0.0.0.0/0"]}}}, "single IPv4 addresses"),
    ({"dns": {"kubeDns": {"ports": []}}}, "dns.kubeDns.podLabels and dns.kubeDns.ports"),
])
def test_guard_refuses_an_open_dns_rule(tmp_path, over, msg):
    res = _helm(tmp_path, LOCAL, over)
    assert res.returncode != 0 and msg in res.stderr


# ── the CI environment half DevOps copies ──────────────────────────────────────────────

@needs_helm
def test_ci_example_renders_harbor_only_with_pull_secrets_and_ci_dns(tmp_path):
    docs = _docs(_helm(tmp_path, CI_EXAMPLE, _data_half(), sets=("adapter.image.tag=ci-1",)))
    deploys = _by(docs, "Deployment")
    assert set(deploys) == {"agentos-mcp-external-gateway", *POD_DEPLOYS}
    for name, d in deploys.items():
        spec = d["spec"]["template"]["spec"]
        assert spec["imagePullSecrets"] == [{"name": "harbor-frt"}], name
        for c in spec["containers"]:
            assert c["image"].startswith("harbor.frt.vn/frt/"), (name, c["image"])
    pods, node_local = _dns_egress(docs)
    assert {p["port"] for p in pods["ports"]} == {53, 8053}
    assert {b["ipBlock"]["cidr"] for b in node_local["to"]} == {"169.254.20.10/32",
                                                                "100.64.0.10/32"}
    ci = yaml.safe_load(CI_EXAMPLE.read_text(encoding="utf-8"))
    loc = yaml.safe_load(LOCAL.read_text(encoding="utf-8"))
    pol = "agentgateway-standalone", "config", "mcp", "policies"

    def rules(doc):
        for k in pol:
            doc = doc[k]
        return doc["mcpAuthorization"]["rules"]
    assert rules(ci) == rules(loc)
    for half in ("environment", "egressProxy"):     # the DATA half stays rendered, not typed
        assert half not in ci
    assert "servers" not in ci["adapter"] and "baseUrls" not in ci["adapter"]
