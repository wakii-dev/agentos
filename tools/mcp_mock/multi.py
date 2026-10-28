"""Several mock servers in ONE process — the pure routing half of ``--server a,b,c`` / ``all``.

Why one process: a read that ``reflects`` a write (R-21, ``reflects._RUN_WRITES``) sees the
writes made in the SAME process only. Servers that must see each other's writes (the aegis
Jira/Confluence family) are co-hosted by one pod on kind while each keeps its own Service,
``base_url`` and wire — so no pack, golden or Playwright URL changes.

No SDK import here (the services venv tests it); ``server.build_all_app`` applies it.

A request reaches a served key by, in order:

1. its wire path — a key whose fixture ``wire.mcp_path`` is its own (``/mcp/<key>``, aegis)
   is answered at that path with the path unchanged, exactly as its single-server pod;
2. the ``/<key>/…`` prefix (stripped) — the shared ``mcp-mock`` layout;
3. the Service it dialled — Host ``mcp-mock-<key>[.…][:port]`` (:data:`SERVICE_HOST_PREFIX`,
   the Service naming of ``infra/kind/mcp-mocks.yaml``): the root controls (``/__stats``,
   ``/__reset``, ``/__fixture``, ``/__records``, ``/tools/…``, ``/healthz``) answer for THAT
   key, so a per-key Service on a shared pod answers like its own pod (Playwright
   ``mockControl``, golden ``mock_servers`` bases).

Anything else is the root: ``/healthz`` and ``/__stats`` over every served key (probes dial
the pod IP, so they land here).
"""
from __future__ import annotations

from collections.abc import Collection, Iterable, Mapping

from . import MockFixtureError, server_keys, wire_config
from .contract import WIRE_DEFAULTS

#: ``--server all``: every fixture.
ALL = "all"
#: Service name of a key on kind (``mcp-mock-<server_key>``) — what rule 3 reads from Host.
SERVICE_HOST_PREFIX = "mcp-mock-"


def checked_keys(keys: Iterable[str]) -> tuple[str, ...]:
    """``keys`` as a tuple, refusing an empty list, an empty item, a duplicate or a key with
    no fixture (fail loud: a typo must not start a pod that silently serves less)."""
    out = tuple(keys)
    if not out or any(not k for k in out):
        raise MockFixtureError(f"empty server key in {','.join(out)!r}")
    unknown = sorted(set(out) - set(server_keys()))
    if unknown:
        raise MockFixtureError(
            f"unknown server(s) {', '.join(unknown)}; have: {', '.join(server_keys())}")
    if len(set(out)) != len(out):
        raise MockFixtureError(f"duplicate server key in {','.join(out)!r}")
    return out


def parse_servers(value: str | None) -> tuple[str, ...] | None:
    """``--server``: ``None`` for ONE key (single-server mode, unchanged), else the keys one
    process co-hosts — ``all`` (every fixture) or a comma-separated list."""
    text = (value or "").strip()
    if text == ALL:
        return server_keys()
    if "," in text:
        return checked_keys(k.strip() for k in text.split(","))
    checked_keys((text,))
    return None


def wire_paths(keys: Iterable[str]) -> dict[str, str]:
    """``mcp_path → key`` for every key whose wire path is its own (not the default
    ``/mcp``); two served keys claiming one path cannot be told apart — fail loud."""
    out: dict[str, str] = {}
    for key in keys:
        path = wire_config(key)["mcp_path"]
        if path == WIRE_DEFAULTS["mcp_path"]:
            continue
        if path in out:
            raise MockFixtureError(f"servers {out[path]!r} and {key!r} share wire path {path!r}")
        out[path] = key
    return out


def dialled_key(host: str | None, keys: Collection[str]) -> str | None:
    """The served key whose Service the Host header names (rule 3), else ``None``."""
    name = (host or "").split(":", 1)[0].split(".", 1)[0].lower()
    if not name.startswith(SERVICE_HOST_PREFIX):
        return None
    key = name[len(SERVICE_HOST_PREFIX):]
    return key if key in keys else None


def route(path: str, host: str | None, keys: Collection[str],
          paths: Mapping[str, str]) -> tuple[str, str] | None:
    """``(key, path the key's own app receives)`` by rules 1–3, or ``None`` for the root."""
    for mcp_path, key in paths.items():
        if path == mcp_path or path.startswith(mcp_path + "/"):
            return key, path
    head, sep, rest = path.lstrip("/").partition("/")
    if head in keys:
        return head, ("/" + rest) if sep else "/"
    key = dialled_key(host, keys)
    return (key, path) if key is not None else None
