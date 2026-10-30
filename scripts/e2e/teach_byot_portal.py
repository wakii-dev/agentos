#!/usr/bin/env python3
"""teach_byot_portal.py — apply / verify / reset the teach_byot lane's mock portal (#1601).

The portal itself is ``mock_sites/byot_portal.py`` (on ``mock_sites/sites.py``); its manifest
is ``infra/eks/byot-mock-portal.yaml``. Two entry points:

* ``--apply`` (developer machine, a kube identity that may create Deployments in ns
  ``agentos``): ConfigMap from the checked-in sources (annotated with their sha256), the
  manifest with ``deploy/mcp-mock``'s ECR image + node placement swapped in (the
  ``fptchat_stub`` pattern, ``teach_recorded_api.ensure_fptchat_stub``), rollout status.
* :func:`ensure` (the lane): apply when allowed, else VERIFY — present, ready, and rolled
  from exactly these sources (the sha on the pod template). The in-cluster runner's ServiceAccount cannot
  create Deployments (``scripts/lib/e2e-incluster.sh``), so a missing / stale portal fails
  loud with the ``--apply`` command, never a silently different site.

    python3 scripts/e2e/teach_byot_portal.py --apply [--dry-run]

Applied by ``infra/helm/bootstrap/install-all.sh`` (step 10d, after the mcp-mock image it
runs on), so a fresh dev EKS needs no manual step.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import e2e_target as T  # noqa: E402

REPO = HERE.parents[1]
NAME = "byot-mock-portal"
CM = f"{NAME}-src"
SRC_DIR = HERE / "mock_sites"
SOURCES = ("byot_portal.py", "sites.py", "byot_portal.json", "byot_portal_export.csv")
MANIFEST = REPO / "infra/eks/byot-mock-portal.yaml"
SHA_KEY = "agentos.io/src-sha256"
CONFIG = json.loads((SRC_DIR / "byot_portal.json").read_text(encoding="utf-8"))
#: Where the recording browser (pool) and the replay (worker) open the portal.
BASE_URL = f"http://{NAME}.agentos.svc.cluster.local:8000"
SOURCE_SYSTEM = CONFIG["source_system"]
CTX = ["kubectl", "--context", T.KCTX, "-n", "agentos"]


def _run(*args: str, stdin: str | None = None, check: bool = True) -> subprocess.CompletedProcess:
    return subprocess.run([*CTX, *args], input=stdin, capture_output=True, text=True,
                          check=check, timeout=180)


def source_sha() -> str:
    digest = hashlib.sha256()
    for name in SOURCES:
        digest.update(name.encode() + b"\0" + (SRC_DIR / name).read_bytes() + b"\0")
    return digest.hexdigest()


def work_url(date_from: str, date_to: str) -> str:
    """The work page with its date form filled (what the lane records against)."""
    return f"{BASE_URL}{CONFIG['work_path']}?from={date_from}&to={date_to}"


def apply(*, dry_run: bool = False) -> None:
    """Idempotent apply. ``dry_run`` = every write as ``--dry-run=server`` (the API server
    validates + admits the objects, nothing is persisted, no rollout is awaited)."""
    sha = source_sha()
    dry = ["--dry-run=server"] if dry_run else []
    files = [f"--from-file={n}={SRC_DIR / n}" for n in SOURCES]
    cm = _run("create", "configmap", CM, *files, "--dry-run=client", "-o", "json").stdout
    obj = json.loads(cm)
    obj.setdefault("metadata", {}).setdefault("annotations", {})[SHA_KEY] = sha
    _run("apply", *dry, "-f", "-", stdin=json.dumps(obj))
    pod = json.loads(_run("get", "deploy/mcp-mock", "-o", "json").stdout)["spec"]["template"]["spec"]
    manifest = (MANIFEST.read_text(encoding="utf-8")
                .replace("image: mcp-mock:dev", f"image: {pod['containers'][0]['image']}")
                .replace("imagePullPolicy: Never", "imagePullPolicy: IfNotPresent"))
    _run("apply", *dry, "-f", "-", stdin=manifest)
    if dry_run and _run("get", f"deploy/{NAME}", check=False).returncode != 0:
        return  # nothing to patch yet on a fresh cluster; the apply above was validated
    # The pod template carries the source hash: a changed source rolls the pod.
    patch = {"spec": {"template": {"metadata": {"annotations": {SHA_KEY: sha}},
                                   "spec": {k: pod[k] for k in ("nodeSelector", "tolerations")
                                            if pod.get(k)}}}}
    _run("patch", f"deploy/{NAME}", *dry, "--type", "merge", "-p", json.dumps(patch))
    if not dry_run:
        _run("rollout", "status", f"deploy/{NAME}", "--timeout=180s")


def verify() -> str:
    """'' when the live portal is ready and rolled from these sources, else why not.

    Read from the Deployment alone (the runner's Role may get deployments, not configmaps):
    ``apply`` stamps the sources' sha on the pod template AFTER writing the ConfigMap, so a
    template carrying this sha was rolled with exactly these files."""
    dep = _run("get", f"deploy/{NAME}", "-o", "json", check=False)
    if dep.returncode != 0:
        return f"deploy/{NAME} missing"
    data = json.loads(dep.stdout)
    live = (data["spec"]["template"].get("metadata", {}).get("annotations") or {}).get(SHA_KEY)
    if live != source_sha():
        return f"deploy/{NAME} is stale (sha {str(live)[:12]} ≠ checked-in {source_sha()[:12]})"
    status = data.get("status") or {}
    ready, updated = int(status.get("readyReplicas") or 0), int(status.get("updatedReplicas") or 0)
    if ready < 1 or updated < 1:
        return f"deploy/{NAME} not ready (ready={ready}, updated={updated})"
    return ""


def ensure() -> str:
    """Apply when this identity may, then verify. '' = ready; else the reason (fail loud)."""
    may = _run("auth", "can-i", "create", "deployments", check=False).stdout.strip() == "yes"
    if may and verify():
        apply()
    why = verify()
    return f"{why} — run: python3 scripts/e2e/teach_byot_portal.py --apply" if why else ""


def control(action: str) -> dict:
    """``POST /__control/<action>`` on the portal, from inside its own pod (works from the
    Mac and from the runner alike — no Service route needed on the caller's side)."""
    script = ("import json,sys,urllib.request as u;"
              "r=u.urlopen(u.Request('http://127.0.0.1:8000/__control/'+sys.argv[1],"
              "data=b'{}',headers={'Content-Type':'application/json'}),timeout=10);"
              "print(r.read().decode())")
    out = _run("exec", f"deploy/{NAME}", "--", "python", "-c", script, action).stdout
    return json.loads(out or "{}")


def debug() -> dict:
    """``GET /__debug/jars`` — every cookie jar that talked to the portal (sign-ins,
    downloads; ``sites.SiteState.debug``), read from inside the portal's pod."""
    script = ("import urllib.request as u;"
              "print(u.urlopen('http://127.0.0.1:8000/__debug/jars',timeout=10).read().decode())")
    return json.loads(_run("exec", f"deploy/{NAME}", "--", "python", "-c", script).stdout)


#: Signs in to the portal as its fixture account (read from the mounted config, so no
#: password travels on a command line) and prints the cookies the portal set — what the
#: person's browser holds after logging in, i.e. what a capture uploads.
_LOGIN = """
import http.client, json, urllib.parse
cfg = json.load(open('/portal/byot_portal.json'))
acc = cfg['account']
form = urllib.parse.urlencode({'username': acc['code'], 'password': acc['password'],
                               'captcha': cfg['captcha']})
c = http.client.HTTPConnection('127.0.0.1', 8000, timeout=10)
c.request('POST', '/login', body=form,
          headers={'Content-Type': 'application/x-www-form-urlencoded'})
r = c.getresponse(); r.read()
jar = {}
for k, v in r.getheaders():
    if k.lower() == 'set-cookie':
        name, _, rest = v.partition('=')
        jar[name.strip()] = rest.split(';', 1)[0]
print(json.dumps({'status': r.status, 'location': r.getheader('Location'), 'cookies': jar}))
"""


def login() -> dict[str, str]:
    """A fresh signed-in session on the portal → its cookies ``{name: value}`` (raises when
    the portal refuses: the fixture and the site disagree, which must fail loud)."""
    out = json.loads(_run("exec", f"deploy/{NAME}", "--", "python", "-c", _LOGIN).stdout)
    if out.get("status") != 302 or out.get("location") != CONFIG["work_path"] \
            or "byot_sid" not in out.get("cookies", {}):
        raise RuntimeError(f"portal login refused: HTTP {out.get('status')} → "
                           f"{out.get('location')}")
    return out["cookies"]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--apply", action="store_true", help="(re)apply the portal")
    parser.add_argument("--dry-run", action="store_true",
                        help="with --apply: server-side dry run, nothing persisted")
    args = parser.parse_args()
    if args.apply:
        apply(dry_run=args.dry_run)
        if args.dry_run:
            print(f"{NAME}: server dry-run OK (sources {source_sha()[:12]})")
            return 0
    why = verify()
    print(why or f"{NAME} ready ({BASE_URL}, sources {source_sha()[:12]})")
    return 1 if why else 0


if __name__ == "__main__":
    sys.exit(main())
