"""Assemble the adapter from DATA: profiles dir + catalog dir → one engine per vendor.

No SDK import here (the server wiring is ``server.py``), so the whole assembly — profile ⇄
catalog checks, egress checks on every base URL, proxy requirement, app credentials — is
the same code in the image and in the platform's ``services/tests``.

Inputs (all rendered by the external-gateway chart from data, never typed by hand):

* ``--profiles-dir``   one ``<server_key>.json`` per ACTIVE ``vendor_profiles`` row (the
  render writes only active rows: status is the table column, not part of the document);
* ``--catalog-dir``    one ``<server_key>.json`` per server, ``catalog.json`` shape
  (= ``tools/mcp_mock/fixtures/<server_key>.json``);
* ``--environment``    ``ci`` | ``uat`` | ``prod`` (selects ``base_url_by_env``);
* ``--allowed-hosts``  the egress allow-list of that environment (``mcp_endpoints``);
* ``--egress-proxy``   required as soon as one base URL is outside the cluster;
* ``--base-url key=url`` optional per-server override (e.g. the in-zone mock on kind),
  checked by the same egress rules.
"""
from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path
from typing import Any

from agentos_mcp_sdk.contract import Catalog, load_catalog
from vr_auth import load_app_credentials
from vr_egress import EgressConfigError, check_base_url, needs_proxy, proxied_transport
from vr_engine import VendorEngine
from vr_profile import ENVIRONMENTS, Profile, ProfileError, build_profile, read_json

def parse_overrides(items: Iterable[str] | None) -> dict[str, str]:
    out: dict[str, str] = {}
    for item in items or []:
        key, sep, url = item.partition("=")
        if not sep or not key or not url:
            raise EgressConfigError(f"--base-url {item!r} must be <server_key>=<url>")
        out[key.strip()] = url.strip()
    return out


def load_pairs(profiles_dir: str | Path, catalog_dir: str | Path,
               only: Iterable[str] | None = None) -> list[tuple[Profile, Catalog]]:
    """Every profile with its catalog, checked against each other."""
    pdir, cdir = Path(profiles_dir), Path(catalog_dir)
    wanted = set(only or [])
    pairs: list[tuple[Profile, Catalog]] = []
    for path in sorted(pdir.glob("*.json")):
        raw = read_json(path)
        if raw.get("server_key") != path.stem:
            raise ProfileError(f"{path.name}: declares server_key {raw.get('server_key')!r}")
        if wanted and path.stem not in wanted:
            continue
        catalog_path = cdir / Path(f"{path.stem}.json").name
        if not catalog_path.is_file():
            raise ProfileError(f"{path.stem}: no catalog {catalog_path}")
        catalog = load_catalog(catalog_path)
        pairs.append((build_profile(raw, catalog), catalog))
    missing = wanted - {p.server_key for p, _ in pairs}
    if missing:
        raise ProfileError(f"no profile for {sorted(missing)}")
    if not pairs:
        raise ProfileError(f"no vendor profile in {pdir}")
    return pairs


def build_engines(pairs: list[tuple[Profile, Catalog]], *, environment: str,
                  allowed_hosts: frozenset[str], egress_proxy: str | None = None,
                  overrides: dict[str, str] | None = None,
                  app_credentials_dir: str | Path | None = None,
                  inner_transport: Any = None, **engine_kw: Any) -> dict[str, VendorEngine]:
    """One engine per profile; any egress or signing gap stops start-up (fail loud)."""
    if environment not in ENVIRONMENTS:
        raise EgressConfigError(f"--environment must be one of {ENVIRONMENTS}")
    overrides = overrides or {}
    unknown = set(overrides) - {p.server_key for p, _ in pairs}
    if unknown:
        raise EgressConfigError(f"--base-url for unknown server(s) {sorted(unknown)}")
    apps = load_app_credentials(app_credentials_dir, [p.server_key for p, _ in pairs])
    engines: dict[str, VendorEngine] = {}
    for profile, _catalog in pairs:
        key = profile.server_key
        url = check_base_url(overrides.get(key) or profile.base_url(environment),
                             allowed_hosts, what=f"{key} base URL ({environment})")
        if inner_transport is None and needs_proxy(url) and not egress_proxy:
            raise EgressConfigError(f"{key}: {url} is outside the cluster — --egress-proxy "
                                    "is required (no direct Internet egress)")
        if profile.auth["scheme"] == "hmac_sha256_signed" and key not in apps:
            raise EgressConfigError(f"{key}: hmac_sha256_signed needs app_key/app_secret "
                                    "under --app-credentials-dir")
        transport = inner_transport if inner_transport is not None else \
            proxied_transport(egress_proxy if needs_proxy(url) else None)
        engines[key] = VendorEngine(profile, base_url=url, allowed_hosts=allowed_hosts,
                                    inner_transport=transport, app=apps.get(key), **engine_kw)
    return engines


__all__ = ["build_engines", "load_pairs", "parse_overrides"]
