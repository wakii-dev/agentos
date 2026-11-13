"""Helpers of the `external` E2E lane (spec mcp-external-gateway T-12) — kubectl plumbing only.

Every cluster call is pinned to the target's context (``e2e_target.KCTX``) and to the two
namespaces of this platform (``agentos``, ``agentos-external``) plus a throw-away probe namespace check; nothing
here names v2. No helper prints a token: the in-pod runner gets its request on stdin and
answers metadata only (``external_e2e_inpod.py``).
"""
from __future__ import annotations

import json
import subprocess
import time
from pathlib import Path

import e2e_target as _T

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
KCTX = ["kubectl", "--context", _T.KCTX]   # the target's context (e2e_target)
EXT_NS = "agentos-external"
MOCK = "http://vendor-mock.agentos-external.svc.cluster.local:8000"
INPOD = (HERE / "external_e2e_inpod.py").read_text(encoding="utf-8")
#: the adapter image (python, no shell tools needed) is reused for the role-labelled probes
PROBE_IMAGE = "agentos-mcp-vendor-rest:dev"


def run(argv: list[str], *, stdin: str | None = None, timeout: int = 300) -> str:
    out = subprocess.run(argv, input=stdin, capture_output=True, text=True, timeout=timeout)
    if out.returncode != 0:
        raise RuntimeError(f"{' '.join(argv[:7])}…: {out.stderr.strip()[-400:]}")
    return out.stdout


def kexec(ns: str, target: str, argv: list[str], *, container: str | None = None,
          stdin: str | None = None, timeout: int = 300) -> str:
    cmd = [*KCTX, "exec", "-i", "-n", ns, target]
    if container:
        cmd += ["-c", container]
    return run([*cmd, "--", *argv], stdin=stdin, timeout=timeout)


def _result(stdout: str) -> dict:
    lines = [ln for ln in stdout.splitlines() if ln.startswith("E2E-RESULT ")]
    if not lines:
        raise RuntimeError(f"no result line: {stdout[-400:]}")
    return json.loads(lines[-1][len("E2E-RESULT "):])


def inpod(phase: str, request: dict, *, timeout: int = 300) -> dict:
    """One phase of ``external_e2e_inpod.py`` inside the worker pod (real activity code)."""
    return _result(kexec("agentos", "deploy/agentos-worker",
                         ["sh", "-c", 'cd /app && exec python -c "$0" "$1"', INPOD, phase],
                         container="worker", stdin=json.dumps(request), timeout=timeout))


def in_api(code: str, *args: str, stdin: str | None = None) -> str:
    return kexec("agentos", "deploy/agentos-api", ["python", "-c", code, *args],
                 container="api", stdin=stdin)


def _from_adapter(code: str, *args: str) -> str:
    return kexec(EXT_NS, "deploy/agentos-mcp-ext-adapter", ["python", "-c", code, *args])


_MOCK_GET = ("import sys,urllib.request;print(urllib.request.urlopen(sys.argv[1],"
             "timeout=10).read().decode())")
_MOCK_PUT = ("import sys,urllib.request;r=urllib.request.Request(sys.argv[1],data=sys.argv[2]"
             ".encode(),method='PUT',headers={'Content-Type':'application/json'});"
             "print(urllib.request.urlopen(r,timeout=10).read().decode())")


def vendor_ops() -> dict[str, dict[str, int]]:
    """Requests the in-zone vendor received, per vendor and operation (``/__requests``).
    Read from the adapter pod: the mock is reachable from nowhere else (R-4)."""
    return json.loads(_from_adapter(_MOCK_GET, f"{MOCK}/__requests"))


def ops_delta(before: dict, after: dict, vendor: str) -> dict[str, int]:
    keys = set(before.get(vendor, {})) | set(after.get(vendor, {}))
    return {k: after.get(vendor, {}).get(k, 0) - before.get(vendor, {}).get(k, 0)
            for k in sorted(keys)
            if after.get(vendor, {}).get(k, 0) != before.get(vendor, {}).get(k, 0)}


def set_mode(vendor: str, tool: str, mode: str) -> None:
    _from_adapter(_MOCK_PUT, f"{MOCK}/__modes", json.dumps({vendor: {tool: mode}}))


_NETPROBE = """
import json, socket, sys
out = {}
for item in json.loads(sys.argv[1]):
    kind, target = item.split("=", 1)
    if kind == "tcp":
        h, p = target.rsplit(":", 1)
        try:
            socket.create_connection((h, int(p)), timeout=5).close(); out[item] = "CONNECTED"
        except socket.timeout: out[item] = "BLOCKED (timeout)"
        except OSError as e: out[item] = f"BLOCKED ({type(e).__name__})"
    elif kind == "connect":
        proxy, dest = target.split(">", 1); ph, pp = proxy.rsplit(":", 1)
        try:
            s = socket.create_connection((ph, int(pp)), timeout=5)
        except OSError as e:
            out[item] = f"PROXY-UNREACHABLE ({type(e).__name__})"; continue
        s.sendall(f"CONNECT {dest} HTTP/1.1\\r\\nHost: {dest}\\r\\n\\r\\n".encode()); s.settimeout(10)
        try: out[item] = s.recv(200).split(b"\\r\\n")[0].decode() or "closed"
        except socket.timeout: out[item] = "no answer (timeout)"
        s.close()
    elif kind == "file":
        import os; out[item] = "PRESENT" if os.path.exists(target) else "ABSENT"
print("E2E-RESULT " + json.dumps(out))
"""


def probe(ns: str, target: str, items: list[str], *, container: str | None = None) -> dict:
    """TCP / CONNECT / file probes from ``target`` (a pod with python)."""
    return _result(kexec(ns, target, ["python", "-c", _NETPROBE, json.dumps(items)],
                         container=container, timeout=120))


def probe_pod(ns: str, name: str, labels: dict[str, str]) -> None:
    """A throw-away python pod that borrows a role label (Services select ``app``, so it
    never becomes an endpoint) — the NetworkPolicy of that role then applies to it."""
    manifest = {
        "apiVersion": "v1", "kind": "Pod",
        "metadata": {"name": name, "namespace": ns, "labels": {"e2e": "external", **labels}},
        "spec": {"automountServiceAccountToken": False, "restartPolicy": "Never",
                 "securityContext": {"runAsNonRoot": True, "runAsUser": 10001,
                                     "seccompProfile": {"type": "RuntimeDefault"}},
                 "containers": [{"name": "probe", "image": PROBE_IMAGE,
                                 "imagePullPolicy": "Never",
                                 "command": ["python", "-c", "import time; time.sleep(900)"],
                                 "securityContext": {"allowPrivilegeEscalation": False,
                                                     "readOnlyRootFilesystem": True,
                                                     "capabilities": {"drop": ["ALL"]}}}]}}
    run([*KCTX, "apply", "-f", "-"], stdin=json.dumps(manifest))
    run([*KCTX, "wait", "-n", ns, "--for=condition=Ready", f"pod/{name}", "--timeout=120s"],
        timeout=150)


def drop_probe_pods() -> None:
    for ns in (EXT_NS, "default"):
        subprocess.run([*KCTX, "delete", "pod", "-n", ns, "-l", "e2e=external",
                        "--ignore-not-found", "--wait=false"], capture_output=True, timeout=60)


def temporal(*args: str) -> str:
    return kexec("agentos-infra", "deploy/temporal-admintools",
                 ["temporal", *args, "--namespace", "default"])


def pod_logs_since(since_s: int) -> dict[str, str]:
    """Every container log of every pod in ``agentos`` + ``agentos-external`` since the
    lane started (the R-5 grep corpus)."""
    logs = {}
    for ns in ("agentos", EXT_NS):
        names = run([*KCTX, "get", "pods", "-n", ns, "-o", "name",
                     "--field-selector=status.phase=Running"]).split()
        for pod in names:
            out = subprocess.run([*KCTX, "logs", "-n", ns, pod, "--all-containers",
                                  f"--since={since_s}s"], capture_output=True, text=True,
                                 timeout=120)
            logs[f"{ns}/{pod}"] = out.stdout
    return logs


def wait(predicate, *, timeout: float, interval: float = 2.0):
    deadline = time.monotonic() + timeout
    last = None
    while time.monotonic() < deadline:
        last = predicate()
        if last:
            return last
        time.sleep(interval)
    return last
