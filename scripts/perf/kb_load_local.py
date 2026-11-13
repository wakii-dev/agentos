"""Run the canonical KB load driver against the LOCAL kind ingress (R-37 / T-39).

Why this file exists — and why it contains no measurement logic:

``services.runtime.ai.eval.kb_load_test`` is the canonical closed-loop capacity
driver (it produced the ~5.3 rps/pod baseline in
``docs/_handoff/enterprise-scale-25k-stage-2-perf-done.md``). It must keep owning the
measurement, so this module only fixes ONE environmental gap and then delegates:

  the AgentOS v3 ingress host ``agentos.test`` has no ``/etc/hosts`` entry, because
  ``infra/helm/bootstrap/install-all.sh`` is deliberately sudo-free (README). ``curl``
  works around it with ``--resolve``; ``httpx`` (which the driver uses) has no such
  flag, so the driver cannot resolve the host at all.

So: map the ingress host to the loopback forwarder IN-PROCESS via ``socket.getaddrinfo``,
then hand over to ``kb_load_test.main()`` untouched. Traffic still goes through the real
ingress on 8443 (TLS, nginx rewrite ``/api`` → ``/``, auth, SSE) — rules.md §5.8 holds;
only name resolution is shimmed, never the request path.

TLS is NOT shimmed here: ``kb_golden_run._SELF_SIGNED_HOSTS`` owns the list of hosts
that carry the kind self-signed cert and now includes ``agentos.test`` (perf IR-3,
applied Stage C), so ``tls_verify_for`` turns verification off for the v3 ingress at
the source. The in-process frozenset patch this file used to carry is deleted — one
source of truth, not two.

Usage (every flag is kb_load_test's own):

    .venv/bin/python scripts/perf/kb_load_local.py \
        --base-url https://agentos.test:8443/api \
        --levels 1,2,4,8,12 --duration-s 45 \
        --questions scripts/perf/kb-load-questions.jsonl \
        --out /tmp/agentos-perf/before

Override the mapping with ``AGENTOS_PERF_HOST_MAP="host=ip"`` (default
``agentos.test=127.0.0.1``).
"""

from __future__ import annotations

import os
import socket
import sys
from pathlib import Path

# Repo root on sys.path so `services.*` imports work when run as a plain script.
_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

DEFAULT_HOST_MAP = "agentos.test=127.0.0.1"


def _parse_host_map(raw: str) -> tuple[str, str]:
    """``"host=ip"`` → ``(host, ip)``. Fail loud: a typo here would otherwise look
    like "the ingress is down" for the whole run."""
    host, sep, ip = raw.partition("=")
    host, ip = host.strip().lower(), ip.strip()
    if not sep or not host or not ip:
        raise SystemExit(
            f"AGENTOS_PERF_HOST_MAP must be 'host=ip', got {raw!r}"
        )
    return host, ip


def install_host_override(host: str, ip: str) -> None:
    """Resolve ``host`` to ``ip`` for this process only (no /etc/hosts, no sudo).

    Matches BOTH ``str`` and ``bytes`` node names: anyio (which httpx resolves
    through) ASCII/IDNA-encodes the hostname before calling ``getaddrinfo``, so a
    ``str``-only check silently misses every httpx request and the run dies with a
    bare ``gaierror`` that looks like "the ingress is down".
    """
    real_getaddrinfo = socket.getaddrinfo
    host_bytes = host.encode("ascii")

    def getaddrinfo(node, port, family=0, type=0, proto=0, flags=0):  # noqa: A002
        if isinstance(node, str) and node.lower() == host:
            node = ip
        elif isinstance(node, (bytes, bytearray)) and bytes(node).lower() == host_bytes:
            node = ip
        return real_getaddrinfo(node, port, family, type, proto, flags)

    socket.getaddrinfo = getaddrinfo  # type: ignore[assignment]


def main(argv: list[str] | None = None) -> int:
    host, ip = _parse_host_map(
        os.environ.get("AGENTOS_PERF_HOST_MAP", DEFAULT_HOST_MAP)  # guardrail-ignore: standalone perf CLI, runs outside the app (no Settings import) — TD-0366
    )
    install_host_override(host, ip)
    print(f"[kb_load_local] resolving {host} → {ip} (in-process only)", flush=True)

    from services.runtime.ai.eval.kb_load_test import main as driver_main

    return driver_main(argv)


if __name__ == "__main__":
    raise SystemExit(main())
