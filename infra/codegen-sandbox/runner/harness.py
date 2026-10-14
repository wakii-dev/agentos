"""Code-gen sandbox harness (agent-fidelity spec, R-08).

Runs as the SOLE process inside the gVisor-isolated, network-denied Job pod. It
executes one piece of LLM-authored Python (``code_gen.custom_python``) and writes
the result — but ONLY after a fail-closed isolation self-check passes.

Defense in depth: gVisor (runsc) + a deny-all NetworkPolicy are the primary
boundary, but a misconfigured cluster (e.g. kind with kindnet, which does NOT
enforce NetworkPolicy, or a node without runsc) could silently drop that
isolation. So before running ANY untrusted code this harness verifies at runtime
that it is actually isolated — the network must be unreachable and the process
must be non-root. If the check fails, it refuses to execute and records the
reason. This makes the sandbox fail-closed EVERYWHERE: the same image is inert on
a non-isolating cluster and only executes where isolation is real.

I/O contract (all under the ephemeral /work volume):
- ``/work/code.py``     — the generated Python (required)
- ``/work/inputs.json`` — JSON inputs, bound as ``inputs`` (optional)
- ``/work/result.json`` — written: {ok, result|error, isolation}
"""

from __future__ import annotations

import json
import os
import signal
import socket
import sys
import traceback

WORK = "/work"
RESULT = os.path.join(WORK, "result.json")
CODE = os.path.join(WORK, "code.py")
INPUTS = os.path.join(WORK, "inputs.json")

# Wall-clock ceiling (seconds) — also enforced by the Job activeDeadlineSeconds.
TIMEOUT_S = int(os.environ.get("CODEGEN_TIMEOUT_S", "60"))

# Hosts probed to prove the network is dead. A successful connect means we are
# NOT network-isolated → refuse to run untrusted code.
_NET_PROBES = [("8.8.8.8", 53), ("1.1.1.1", 443), ("169.254.169.254", 80)]


def _write(payload: dict) -> None:
    try:
        with open(RESULT, "w", encoding="utf-8") as f:
            json.dump(payload, f, default=str)
    except OSError:
        # Last resort — stdout, so the Job logs still carry the verdict.
        sys.stdout.write(json.dumps(payload, default=str))


def _isolation_report() -> tuple[bool, str]:
    """Return (isolated, reason). Fail-closed: any reachable network = NOT isolated."""
    if hasattr(os, "geteuid") and os.geteuid() == 0:
        return False, "running as root (expected non-root 65534)"
    for host, port in _NET_PROBES:
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        s.settimeout(2.0)
        try:
            s.connect((host, port))
            s.close()
            return False, f"network reachable ({host}:{port}) — not egress-isolated"
        except OSError:
            pass
        finally:
            try:
                s.close()
            except OSError:
                pass
    # DNS must also be dead.
    try:
        socket.gethostbyname("example.com")
        return False, "DNS resolvable — not network-isolated"
    except OSError:
        pass
    return True, "isolated (no network, non-root)"


def _timeout(_signum, _frame):
    _write({"ok": False, "error": "TIMEOUT", "isolation": "ok"})
    os._exit(0)


def main() -> None:
    isolated, reason = _isolation_report()
    if not isolated:
        _write({"ok": False, "error": "ISOLATION_CHECK_FAILED", "isolation": reason})
        return

    if not os.path.exists(CODE):
        _write({"ok": False, "error": "NO_CODE", "isolation": reason})
        return
    with open(CODE, encoding="utf-8") as f:
        code = f.read()
    inputs = {}
    if os.path.exists(INPUTS):
        try:
            with open(INPUTS, encoding="utf-8") as f:
                inputs = json.load(f)
        except (OSError, ValueError):
            inputs = {}

    signal.signal(signal.SIGALRM, _timeout)
    signal.alarm(TIMEOUT_S)

    # gVisor is the real boundary; this restricted namespace is a thin extra layer.
    sandbox_globals: dict = {"inputs": inputs, "result": None}
    try:
        compiled = compile(code, "<codegen>", "exec")
        exec(compiled, sandbox_globals)  # noqa: S102 — runs INSIDE the gVisor sandbox
        _write({"ok": True, "result": sandbox_globals.get("result"), "isolation": reason})
    except Exception as exc:  # noqa: BLE001 — report any failure of the user code
        _write({
            "ok": False,
            "error": f"{type(exc).__name__}: {exc}",
            "traceback": traceback.format_exc()[-2000:],
            "isolation": reason,
        })
    finally:
        signal.alarm(0)


if __name__ == "__main__":
    main()
