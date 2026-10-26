"""Load and check a vendor profile against its tool catalog (fail loud, at start-up).

A profile (one ``vendor_profiles`` row, seeded from
``services/runtime/workforce_seed/vendor_profiles/<server_key>.json``) says HOW to reach a
vendor; the catalog (``catalog.json`` shape = ``tools/mcp_mock/fixtures/<server_key>.json``)
says WHAT each tool is (schemas, effects, idempotency). Both are data. This module refuses
any pair that disagrees, so a profile can never publish a tool the catalog does not
describe, or a write the governance fields do not cover:

* every catalog tool has exactly one profile mapping and vice versa;
* a write declares ``audience`` (public | direct | none), its ``egress_classes`` and
  ``idempotency: "required"``; a read has ``audience: "none"``;
* a tool that returns user-generated content (``untrusted_content``) declares
  ``provenance`` (const ``external_untrusted``) in its output schema;
* every ``{placeholder}`` of the path is a profile var, ``account_ref`` or a REQUIRED
  string argument; every ``$.`` reference of the request names an argument or
  ``$.account_ref`` (the account header, never an argument);
* a tool with ``requires_consent`` takes a required ``consent_ref`` (the hub checks it);
* ``errors.map`` values are SDK error codes.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from agentos_mcp_sdk.contract import ERROR_CODES, SERVER_KEY_RE, Catalog
from vr_auth import check_auth
from vr_mapping import ACCOUNT_PLACEHOLDER, check_template, placeholders

KINDS = ("vendor_rest", "vendor_mcp")
#: Where each kind keeps its per-environment URL (contracts/schemas/vendor-profile.schema.json).
URL_FIELD = {"vendor_rest": "base_url_by_env", "vendor_mcp": "mcp_url_by_env"}
AUDIENCES = ("public", "direct", "none")
METHODS = ("GET", "POST", "PUT", "PATCH", "DELETE")
#: ``Upstream`` (the one HTTP door) sends JSON bodies only.
BODY_ENCODINGS = ("json",)
PROVENANCE_FIELD = "provenance"
PROVENANCE_UNTRUSTED = "external_untrusted"
ENVIRONMENTS = ("ci", "uat", "prod")


class ProfileError(ValueError):
    """The profile is malformed or disagrees with its catalog."""


@dataclass(frozen=True)
class ToolMap:
    name: str
    method: str
    path: str
    query: dict[str, Any]
    body: Any
    body_encoding: str
    returns: Any
    audience: str
    egress_classes: tuple[str, ...]
    idempotency: str
    untrusted_content: bool
    idempotency_header: str | None
    #: catalog ``effects == "write"`` — never repeated by the adapter (no vendor offers an
    #: idempotency key: T-1)
    write: bool = False


@dataclass(frozen=True)
class Profile:
    server_key: str
    kind: str
    raw: dict[str, Any]
    auth: dict[str, Any]
    variables: dict[str, Any]
    tools: dict[str, ToolMap]
    rate_limit: dict[str, Any]
    errors: dict[str, Any]
    timeout_s: float

    def base_url(self, environment: str) -> str:
        """``base_url_by_env`` (vendor_rest) / ``mcp_url_by_env`` (vendor_mcp) of ``environment``."""
        field_name = URL_FIELD[self.kind]
        url = (self.raw.get(field_name) or {}).get(environment)
        if not url:
            raise ProfileError(f"{self.server_key}: no {field_name}.{environment}")
        return str(url)


def _refs(tpl: Any) -> list[str]:
    if isinstance(tpl, str) and tpl.startswith("$."):
        return [tpl]
    if isinstance(tpl, dict):
        if set(tpl) == {"$const"}:
            return []
        return [r for v in tpl.values() for r in _refs(v)]
    if isinstance(tpl, list):
        return [r for v in tpl for r in _refs(v)]
    return []


def uses_account(path: str, query: Any, body: Any) -> bool:
    """True when a tool's request needs the account header (path or ``$.account_ref``)."""
    refs = _refs(query) + _refs(body)
    return ACCOUNT_PLACEHOLDER in placeholders(path) or any(
        r.split(".")[1].split("[")[0] == ACCOUNT_PLACEHOLDER for r in refs)


def _tool(server_key: str, name: str, raw: Any, catalog: Catalog,
          variables: dict[str, Any], account_header: str | None) -> ToolMap:
    where = f"{server_key}.{name}"
    if not isinstance(raw, dict):
        raise ProfileError(f"{where}: tool mapping must be an object")
    spec = catalog.tools[name]
    audience = raw.get("audience", "none")
    if audience not in AUDIENCES:
        raise ProfileError(f"{where}: audience must be one of {AUDIENCES}")
    idem = raw.get("idempotency", "none")
    if spec.effects == "write":
        if idem != "required":
            raise ProfileError(f"{where}: a write needs idempotency: \"required\"")
        if spec.idempotency != "key":
            raise ProfileError(f"{where}: catalog idempotency must be \"key\" for a write")
        if not isinstance(raw.get("egress_classes"), list):
            raise ProfileError(f"{where}: a write declares egress_classes (data classes "
                               "allowed to leave)")
    elif audience != "none":
        raise ProfileError(f"{where}: a read has audience \"none\"")
    untrusted = bool(raw.get("untrusted_content"))
    if untrusted:
        prop = (spec.output_schema.get("properties") or {}).get(PROVENANCE_FIELD) or {}
        if prop.get("const") != PROVENANCE_UNTRUSTED or \
                PROVENANCE_FIELD not in (spec.output_schema.get("required") or []):
            raise ProfileError(f"{where}: untrusted_content needs a required output field "
                               f"{PROVENANCE_FIELD!r} with const {PROVENANCE_UNTRUSTED!r}")
    method = str(raw.get("method") or "").upper()
    if method not in METHODS:
        raise ProfileError(f"{where}: method must be one of {METHODS}")
    path = raw.get("path")
    if not isinstance(path, str) or not path.startswith("/") or ".." in path or "//" in path:
        raise ProfileError(f"{where}: path must be an absolute template without '..'")
    props = spec.input_schema.get("properties") or {}
    required = set(spec.input_schema.get("required") or [])
    for ph in placeholders(path):
        if ph in variables or ph == ACCOUNT_PLACEHOLDER:
            continue
        if ph not in required or (props.get(ph) or {}).get("type") != "string":
            raise ProfileError(f"{where}: path placeholder {{{ph}}} must be a var, "
                               f"{ACCOUNT_PLACEHOLDER} or a required string argument")
    query, body = raw.get("query") or {}, raw.get("body")
    if not isinstance(query, dict):
        raise ProfileError(f"{where}: query must be an object")
    for part, tpl in (("query", query), ("body", body), ("returns", raw.get("returns"))):
        try:
            check_template(tpl, f"{where}.{part}")
        except ValueError as exc:
            raise ProfileError(str(exc)) from exc
    if ACCOUNT_PLACEHOLDER in props:
        raise ProfileError(f"{where}: {ACCOUNT_PLACEHOLDER!r} is reserved for the account "
                           "header and cannot be an argument")
    for ref in _refs(query) + _refs(body):
        root = ref.split(".")[1].split("[")[0]
        if root not in props and root != ACCOUNT_PLACEHOLDER:
            raise ProfileError(f"{where}: {ref} does not name an input argument")
    if uses_account(path, query, body) and not account_header:
        raise ProfileError(f"{where}: uses {ACCOUNT_PLACEHOLDER} but auth.account_header "
                           "is not set")
    if raw.get("requires_consent") and "consent_ref" not in required:
        raise ProfileError(f"{where}: requires_consent needs a required consent_ref argument")
    encoding = raw.get("body_encoding", "json")
    if encoding not in BODY_ENCODINGS:
        raise ProfileError(f"{where}: body_encoding must be one of {BODY_ENCODINGS}")
    if body is not None and method == "GET":
        raise ProfileError(f"{where}: a GET has no body")
    if raw.get("returns") is None:
        raise ProfileError(f"{where}: returns is required")
    if spec.effects == "write" and method == "GET":
        raise ProfileError(f"{where}: a write cannot be a GET (the HTTP door repeats GETs)")
    return ToolMap(name, method, path, query, body, encoding, raw["returns"], audience,
                   tuple(raw.get("egress_classes") or ()), idem, untrusted,
                   raw.get("idempotency_header"), spec.effects == "write")


def _relay_tool(spec: Any) -> ToolMap:
    """A ``vendor_mcp`` tool: the profile carries no tool mapping (schema: ``tools`` is
    vendor_rest only), so governance comes from the catalog, fail-closed — every write is
    keyed and treated as reaching the public; a tool whose output schema declares
    ``provenance`` is untrusted content."""
    write = spec.effects == "write"
    if write and spec.idempotency != "key":
        raise ProfileError(f"{spec.name}: catalog idempotency must be \"key\" for a write")
    prop = (spec.output_schema.get("properties") or {}).get(PROVENANCE_FIELD) or {}
    return ToolMap(spec.name, "POST", "", {}, None, "json", None,
                   "public" if write else "none", (), "required" if write else "none",
                   prop.get("const") == PROVENANCE_UNTRUSTED, None, write)


def build_profile(raw: dict[str, Any], catalog: Catalog) -> Profile:
    key = raw.get("server_key")
    if not isinstance(key, str) or not SERVER_KEY_RE.match(key):
        raise ProfileError(f"server_key {key!r} must match {SERVER_KEY_RE.pattern}")
    if key != catalog.server_key:
        raise ProfileError(f"profile {key!r} is paired with catalog {catalog.server_key!r}")
    kind = raw.get("kind")
    if kind not in KINDS:
        raise ProfileError(f"{key}: kind must be one of {KINDS}")
    envs = raw.get(URL_FIELD[kind])
    if not isinstance(envs, dict) or not envs or not set(envs) <= set(ENVIRONMENTS):
        raise ProfileError(f"{key}: {URL_FIELD[kind]} must map a subset of {ENVIRONMENTS}")
    other = URL_FIELD["vendor_mcp" if kind == "vendor_rest" else "vendor_rest"]
    if other in raw or (kind == "vendor_mcp" and "tools" in raw):
        raise ProfileError(f"{key}: a {kind} profile has no {other!r}"
                           + (" and no 'tools'" if kind == "vendor_mcp" else ""))
    try:
        auth = check_auth(raw.get("auth"), key)
    except ValueError as exc:
        raise ProfileError(str(exc)) from exc
    variables = dict(raw.get("vars") or {})
    if kind == "vendor_mcp":
        tools = {n: _relay_tool(spec) for n, spec in catalog.tools.items()}
    else:
        tools_raw = raw.get("tools") or {}
        if set(tools_raw) != set(catalog.tools):
            raise ProfileError(f"{key}: profile tools {sorted(tools_raw)} != catalog tools "
                               f"{sorted(catalog.tools)}")
        tools = {n: _tool(key, n, t, catalog, variables, auth.get("account_header"))
                 for n, t in tools_raw.items()}
    errors = dict(raw.get("errors") or {})
    bad = {c for c in (errors.get("map") or {}).values() if c not in ERROR_CODES}
    if bad:
        raise ProfileError(f"{key}: errors.map uses unknown codes {sorted(bad)}")
    if errors.get("code_path"):
        try:
            check_template(errors["code_path"], f"{key}.errors.code_path")
        except ValueError as exc:
            raise ProfileError(str(exc)) from exc
    return Profile(server_key=key, kind=kind, raw=raw, auth=auth, variables=variables,
                   tools=tools, rate_limit=dict(raw.get("rate_limit") or {}), errors=errors,
                   timeout_s=float(raw.get("timeout_s") or 15.0))


def read_json(path: str | Path) -> dict[str, Any]:
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ProfileError(f"{path}: cannot read JSON: {exc}") from exc
    if not isinstance(data, dict):
        raise ProfileError(f"{path}: must hold a JSON object")
    return data


__all__ = ["AUDIENCES", "ENVIRONMENTS", "KINDS", "PROVENANCE_FIELD", "PROVENANCE_UNTRUSTED",
           "Profile", "ProfileError", "ToolMap", "build_profile", "read_json", "uses_account"]
