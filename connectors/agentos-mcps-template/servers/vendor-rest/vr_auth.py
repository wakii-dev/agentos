"""Closed set of vendor auth schemes (spec mcp-external-gateway §Design "Shape vendor_profiles").

The vendor token is NEVER held here: the platform client hub resolves the credential bound
to this skill usage (``mcp_credentials``, vault scope ``mcp-ext``) and inserts it per call
in the header the profile names (``auth.token_header``, default ``X-Vendor-Token``). This
module only places it where the vendor expects it. A missing/malformed token is a tool
error BEFORE any vendor request (fail-closed, no service token, no fallback).

WHERE the token goes is DATA: ``auth.token_placement`` = ``{"in": "header"|"query",
"name": <header or parameter>, "prefix": <text before the token, e.g. "Bearer ">}``
(T-1 found four styles across the phase-1 vendors — ``Authorization: Bearer``, query
``access_token``, header ``access_token``, ``x-tts-access-token``, ``Access-Token``; one
field, no vendor branch). When a profile omits it, it is derived from ``scheme`` +
``header_name`` / ``query_param`` (:func:`placement_spec`).

``scheme`` (closed set, platform code written once) says what ELSE the request needs:

* ``oauth2_bearer`` / ``oauth2_query_token`` / ``static_header`` — the token only;
* ``hmac_sha256_signed`` — plus an HMAC-SHA256 request signature from the app secret
  (``auth.signing``, see :func:`sign`).

App secrets (signing + the hidden OAuth tools, ``vr_oauth``) come from a mounted Kubernetes Secret
(``--app-credentials-dir``), read once at start-up; never from a profile, env or log.
"""
from __future__ import annotations

import hashlib
import hmac
import re
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from agentos_mcp_sdk.contract import ToolFailure

SCHEMES = ("oauth2_bearer", "oauth2_query_token", "hmac_sha256_signed", "static_header")
DEFAULT_TOKEN_HEADER = "X-Vendor-Token"
#: Parts a signing profile may concatenate, in the order it lists them.
SIGN_PARTS = ("path", "sorted_params", "body")
APP_CREDENTIAL_FILES = ("app_key", "app_secret")
APP_OPTIONAL_FILE = "client_id"


class AuthSpecError(ValueError):
    """The profile's ``auth`` block is malformed (raised at start-up)."""


@dataclass(frozen=True)
class AppCredentials:
    app_key: str
    app_secret: str
    #: The app's public id on the authorize URL when the vendor names it differently from
    #: the signing key (optional Secret file ``client_id``; empty ⇒ ``app_key``).
    client_id: str = ""

    def __repr__(self) -> str:  # never render the secret
        return "AppCredentials(<redacted>)"


@dataclass(frozen=True)
class Placement:
    """Where this call's token goes: ``bearer`` (for ``Upstream``), headers, query params."""
    bearer: str | None
    headers: dict[str, str]
    params: dict[str, str]


PLACEMENT_IN = ("header", "query")
_NAME_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
#: ``Upstream`` owns ``Authorization`` (it only ever sends ``Bearer <token>``).
_AUTHORIZATION = "authorization"


def placement_spec(auth: dict[str, Any]) -> dict[str, str]:
    """The declared ``token_placement``, or the one ``scheme`` implies."""
    declared = auth.get("token_placement")
    if declared is not None:
        return {"in": declared.get("in"), "name": declared.get("name"),
                "prefix": declared.get("prefix", "")}
    scheme = auth["scheme"]
    if scheme == "oauth2_bearer":
        return {"in": "header", "name": "Authorization", "prefix": "Bearer "}
    if scheme == "oauth2_query_token":
        return {"in": "query", "name": auth.get("query_param") or auth.get("header_name"),
                "prefix": ""}
    name = auth.get("header_name")
    # ``Upstream`` sends Authorization only as "Bearer <token>"
    prefix = "Bearer " if str(name or "").lower() == _AUTHORIZATION else ""
    return {"in": "header", "name": name, "prefix": prefix}


def check_auth(auth: Any, server_key: str) -> dict[str, Any]:
    if not isinstance(auth, dict) or auth.get("scheme") not in SCHEMES:
        raise AuthSpecError(f"{server_key}: auth.scheme must be one of {SCHEMES}")
    tp = auth.get("token_placement")
    if tp is not None and (not isinstance(tp, dict) or set(tp) - {"in", "name", "prefix"}):
        raise AuthSpecError(f"{server_key}: auth.token_placement = {{in, name, prefix}}")
    spec = placement_spec(auth)
    if spec["in"] not in PLACEMENT_IN or not isinstance(spec["name"], str) \
            or not _NAME_RE.match(spec["name"]):
        raise AuthSpecError(f"{server_key}: token placement needs in ∈ {PLACEMENT_IN} and a "
                            "header/parameter name (token_placement, header_name or "
                            "query_param)")
    prefix = spec["prefix"]
    if not isinstance(prefix, str) or len(prefix) > 32 or any(c in prefix for c in "\r\n"):
        raise AuthSpecError(f"{server_key}: token_placement.prefix must be short, one line")
    if spec["in"] == "header" and spec["name"].lower() == _AUTHORIZATION and \
            prefix != "Bearer ":
        raise AuthSpecError(f"{server_key}: token_placement on Authorization must use "
                            "prefix 'Bearer '")
    if auth["scheme"] == "hmac_sha256_signed":
        signing = auth.get("signing")
        if not isinstance(signing, dict) or not signing.get("sign_param"):
            raise AuthSpecError(f"{server_key}: auth.signing.sign_param is required")
        parts = signing.get("string_to_sign") or []
        if not parts or not set(parts) <= set(SIGN_PARTS):
            raise AuthSpecError(f"{server_key}: auth.signing.string_to_sign ⊆ {SIGN_PARTS}")
    return auth


def token_header(auth: dict[str, Any]) -> str:
    return str(auth.get("token_header") or DEFAULT_TOKEN_HEADER)


def call_token(auth: dict[str, Any], headers: dict[str, str]) -> str:
    """The vendor token of THIS call, or ``upstream_unauthorized`` before any request."""
    name = token_header(auth)
    value = (headers.get(name.lower()) or "").strip()
    if not value or any(c in value for c in "\r\n\t "):
        raise ToolFailure(
            "upstream_unauthorized",
            f"Chưa có kết nối tài khoản hãng cho kỹ năng này (thiếu {name}) — chủ sở hữu "
            "nhân viên số cần bấm \"Kết nối\" với hãng trên Portal.")
    return value


def place(auth: dict[str, Any], token: str) -> Placement:
    spec = placement_spec(auth)
    if spec["in"] == "query":
        return Placement(bearer=None, headers={}, params={spec["name"]: spec["prefix"] + token})
    if spec["name"].lower() == _AUTHORIZATION:
        return Placement(bearer=token, headers={}, params={})
    return Placement(bearer=None, headers={spec["name"]: spec["prefix"] + token}, params={})


def sign(auth: dict[str, Any], app: AppCredentials | None, *, path: str,
         params: dict[str, str], body: bytes) -> dict[str, str]:
    """Extra query params for an ``hmac_sha256_signed`` request (``{}`` for other schemes).

    ``auth.signing``: ``app_key_param`` / ``timestamp_param`` (added before signing when
    set), ``exclude_params`` (never signed), ``string_to_sign`` (ordered parts: ``path``,
    ``sorted_params`` = ``k1v1k2v2…`` by key, ``body``), ``wrap_with_secret`` (secret +
    string + secret), ``sign_param`` (where the hex digest goes)."""
    if auth["scheme"] != "hmac_sha256_signed":
        return {}
    if app is None:
        raise ToolFailure("internal", "Thiếu thông tin ứng dụng của hãng để ký yêu cầu.")
    s = auth["signing"]
    extra: dict[str, str] = {}
    if s.get("app_key_param"):
        extra[s["app_key_param"]] = app.app_key
    if s.get("timestamp_param"):
        extra[s["timestamp_param"]] = str(int(time.time()))
    excluded = set(s.get("exclude_params") or []) | {s["sign_param"]}
    signed = {k: v for k, v in {**params, **extra}.items() if k not in excluded}
    pieces = {"path": path,
              "sorted_params": "".join(f"{k}{signed[k]}" for k in sorted(signed)),
              "body": body.decode("utf-8")}
    text = "".join(pieces[p] for p in s["string_to_sign"])
    if s.get("wrap_with_secret"):
        text = f"{app.app_secret}{text}{app.app_secret}"
    digest = hmac.new(app.app_secret.encode(), text.encode(), hashlib.sha256).hexdigest()
    return {**extra, s["sign_param"]: digest}


def load_app_credentials(directory: str | Path | None,
                         server_keys: list[str]) -> dict[str, AppCredentials]:
    """``<dir>/<server_key>/{app_key,app_secret}`` for every listed key that has them."""
    out: dict[str, AppCredentials] = {}
    if not directory:
        return out
    base = Path(directory)
    for key in server_keys:
        folder = base / Path(key).name
        if all((folder / f).is_file() for f in APP_CREDENTIAL_FILES):
            values = [(folder / f).read_text(encoding="utf-8").strip()
                      for f in APP_CREDENTIAL_FILES]
            optional = folder / APP_OPTIONAL_FILE
            client_id = optional.read_text(encoding="utf-8").strip() if optional.is_file() \
                else ""
            if all(values):
                out[key] = AppCredentials(*values, client_id=client_id)
    return out


__all__ = ["APP_CREDENTIAL_FILES", "DEFAULT_TOKEN_HEADER", "PLACEMENT_IN", "SCHEMES",
           "AppCredentials", "AuthSpecError", "Placement", "call_token", "check_auth",
           "load_app_credentials", "place", "placement_spec", "sign", "token_header"]
