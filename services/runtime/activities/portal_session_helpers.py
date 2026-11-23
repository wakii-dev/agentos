"""Pure helpers of ``portal_session_api`` (HR-07b G-1: R-1, R-2, R-17) — no I/O.

Token-cookie pick + offline JWT claims/freshness, ``{{session.claim.*}}`` query fill,
row extraction, same-origin, host-scoped ``Cookie`` header / ``storage_state`` and the
"rows may remain" read of a list page. Re-exported by ``portal_session_api``. Errors
name keys/paths only, never a cookie, token or claim value (R-17).
"""
from __future__ import annotations

import base64
import json
import numbers
import re
from email.utils import parsedate_to_datetime
from http.cookies import CookieError, SimpleCookie
from typing import Any
from urllib.parse import urlsplit

from ..operation_errors import OperationError

#: A token is "fresh" only with MORE than this many seconds left (R-2).
FRESH_MARGIN_S = 300


class PortalSessionError(OperationError):
    """A ``portal_session_api`` config/structure error — deterministic, never retried.
    Messages name keys/paths only, never a cookie, token or claim value."""


def domain_match(host: str, domain: Any) -> bool:
    """RFC 6265 §5.1.3 domain-match (a leading dot is ignored). A single-label domain
    (``com``, ``.com``, ``localhost``) never matches: a cookie scoped to a whole TLD
    would be replayed by a browser to every site under it (supercookie)."""
    dom = str(domain or "").strip().lstrip(".").lower()
    host = (host or "").lower()
    if "." not in dom:
        return False
    return host == dom or host.endswith("." + dom)


def _b64_json(segment: str) -> Any:
    return json.loads(base64.urlsafe_b64decode(segment + "=" * (-len(segment) % 4)))


def token_claims(jwt: Any) -> dict:
    """The JWT's claims, read WITHOUT verifying the signature (the portal verifies it;
    here they only decide freshness + fill the query). Not a JWT ⇒ ``token_not_jwt``."""
    parts = jwt.split(".") if isinstance(jwt, str) else []
    if len(parts) != 3 or not parts[1]:
        raise PortalSessionError("token_not_jwt: cookie token không phải JWT")
    try:
        claims = _b64_json(parts[1])
    except (ValueError, TypeError) as exc:
        raise PortalSessionError("token_not_jwt: cookie token không phải JWT") from exc
    if not isinstance(claims, dict):
        raise PortalSessionError("token_not_jwt: cookie token không phải JWT")
    return claims


def _exp(claims: dict) -> float | None:
    exp = claims.get("exp")
    return None if isinstance(exp, bool) or not isinstance(exp, (int, float)) else float(exp)


def _cookie_exp(cookie: dict) -> float:
    try:
        return _exp(token_claims(cookie.get("value"))) or float("-inf")
    except PortalSessionError:
        return float("-inf")


def pick_token_cookie(cookies: list[dict], *, name: str, host: str) -> dict:
    """The ``name`` cookie of ``host`` (domain-match) with the latest JWT ``exp``."""
    found = [c for c in cookies or [] if isinstance(c, dict) and c.get("name") == name
             and domain_match(host, c.get("domain"))]
    if not found:
        raise PortalSessionError(f"token_cookie_missing: phiên không có cookie {name!r} "
                                 "của cổng")
    return max(found, key=_cookie_exp)


def token_fresh(claims: dict, *, now: float, margin_s: int = FRESH_MARGIN_S) -> bool:
    """True when the token has MORE than ``margin_s`` seconds left."""
    exp = _exp(claims or {})
    return exp is not None and exp - now > margin_s


_CLAIM_RE = re.compile(r"\{\{\s*session\.claim\.([A-Za-z0-9_.-]+)\s*\}\}")


def _claim(claims: dict, path: str) -> Any:
    cur: Any = claims
    for seg in path.split("."):
        if not isinstance(cur, dict) or seg not in cur:
            raise PortalSessionError(f"claim_missing:{path}")
        cur = cur[seg]
    # An empty claim would silently WIDEN a filter (owner="" ⇒ everyone's rows).
    if cur is None or cur == "" or cur == [] or cur == {}:
        raise PortalSessionError(f"claim_missing:{path}")
    return cur


def fill_claims(query: dict, claims: dict) -> dict:
    """Replace every ``{{session.claim.a.b}}`` with the token claim (a whole-string
    placeholder keeps the claim's JSON type, e.g. a list). Missing ⇒ ``claim_missing``."""
    def fill(value: Any) -> Any:
        if isinstance(value, str):
            whole = _CLAIM_RE.fullmatch(value)
            if whole:
                return _claim(claims, whole.group(1))
            return _CLAIM_RE.sub(lambda m: _text(_claim(claims, m.group(1))), value)
        if isinstance(value, dict):
            return {k: fill(v) for k, v in value.items()}
        if isinstance(value, list):
            return [fill(v) for v in value]
        return value
    return fill(dict(query or {}))


def _text(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (dict, list)):
        return json.dumps(value, separators=(",", ":"), ensure_ascii=False)
    return str(value)


def encode_query(query: dict) -> dict[str, str]:
    """Query values as strings; a dict/list value becomes compact JSON (AD-6)."""
    return {str(k): _text(v) for k, v in (query or {}).items() if v is not None}


#: A ``{column}`` slot of a per-row ``path`` (R-22). ``{{session.claim.…}}`` (query only) never
#: matches: its inner ``{session.claim…}`` is not a bare identifier between braces.
_SLOT_RE = re.compile(r"\{([A-Za-z_][A-Za-z0-9_]*)\}")
#: What a slot value may be: one opaque path segment (an id), never ``/``, ``..``, ``?``, ``%``.
_SLOT_VALUE_RE = re.compile(r"[A-Za-z0-9_-]{1,128}")


def path_slots(path: str) -> list[str]:
    """The ``{column}`` slots of ``path``, in order, each once."""
    return list(dict.fromkeys(_SLOT_RE.findall(str(path or ""))))


def fill_path(path: str, row: dict) -> str:
    """``path`` with every ``{column}`` replaced by that column of ``row`` (R-22). A value
    must be a string or an integer matching :data:`_SLOT_VALUE_RE` — else raise naming the
    column only (``slot_missing`` / ``slot_value_invalid``), never the value."""
    def value(match: "re.Match[str]") -> str:
        col = match.group(1)
        raw = row.get(col) if isinstance(row, dict) else None
        if isinstance(raw, bool) or not isinstance(raw, (str, numbers.Integral)):
            raise PortalSessionError(f"slot_missing:{col} (dòng không có giá trị dùng được)")
        text = str(raw)
        if not _SLOT_VALUE_RE.fullmatch(text):
            raise PortalSessionError(f"slot_value_invalid:{col} (chỉ chữ, số, _ và -; "
                                     "1–128 ký tự)")
        return text
    return _SLOT_RE.sub(value, str(path or ""))


#: ``rows_path`` naming the body itself: an API that answers a bare JSON list (eContract
#: answers its list endpoints this way, T-6 run_dde62c0fc2a64910).
ROOT_PATH = "."


def _walk(body: Any, path: str) -> tuple[Any, Any]:
    """``(container of the last segment, value at path)``; :data:`ROOT_PATH` = the body
    itself (no container); missing ⇒ raise (keys only)."""
    if str(path or "").strip() == ROOT_PATH:
        return None, body
    parent, cur = None, body
    for seg in str(path or "").split("."):
        if not isinstance(cur, dict) or seg not in cur:
            keys = list(body)[:10] if isinstance(body, dict) else type(body).__name__
            raise PortalSessionError(f"rows_path_missing:{path}; khoá cấp 1: {keys}")
        parent, cur = cur, cur[seg]
    return parent, cur


def rows_at(body: Any, path: str) -> list[dict]:
    """The row list at dotted ``path`` in the JSON body. Missing ⇒ raise naming ≤10
    top-level keys (never values)."""
    _, cur = _walk(body, path)
    if not isinstance(cur, list) or not all(isinstance(r, dict) for r in cur):
        raise PortalSessionError(f"rows_not_objects:{path} không phải danh sách đối tượng")
    return [dict(r) for r in cur]


def _int(value: Any) -> int | None:
    return None if isinstance(value, bool) or not isinstance(value, int) else value


def more_rows(body: Any, path: str, *, pages: int, rows: int) -> bool:
    """Whether rows may remain after ``pages`` pages / ``rows`` rows, read from a
    recognisable total in the LAST page body (top level, or beside the rows list):
    Spring-style ``last`` (bool) first, then ``totalPages``, then ``totalElements``.
    No recognisable total ⇒ ``True`` — a full last page is treated as "rows may remain"
    (fail loud on ``max_pages`` rather than silently truncate)."""
    parent = _walk(body, path)[0] if isinstance(body, dict) else None
    for holder in (body, parent):
        if not isinstance(holder, dict):
            continue
        if isinstance(holder.get("last"), bool):
            return not holder["last"]
        if (total_pages := _int(holder.get("totalPages"))) is not None:
            return pages < total_pages
        if (total_rows := _int(holder.get("totalElements"))) is not None:
            return rows < total_rows
    return True


def _origin(url: Any) -> tuple[str, str, int] | None:
    try:
        parts = urlsplit(str(url or "").strip())
        port = parts.port
    except ValueError:
        return None
    scheme, host = parts.scheme.lower(), (parts.hostname or "").lower()
    if scheme not in ("http", "https") or not host:
        return None
    return scheme, host, port or (443 if scheme == "https" else 80)


def same_origin(url: str, login_url: str) -> bool:
    """Scheme + host + effective port equal (RFC 6454)."""
    mine = _origin(url)
    return mine is not None and mine == _origin(login_url)


def cookie_header(cookies: list[dict], host: str, *, token: dict | None = None) -> str:
    """``Cookie`` header from the cookies of ``host`` only — never every cookie. With
    ``token`` (the :func:`pick_token_cookie` choice), that cookie is the ONLY one sent
    under its name: other same-name cookies (e.g. a stale parent-domain copy) are
    dropped, so the server reads the token the freshness check was made on."""
    name = (token or {}).get("name")
    parts: list[str] = []
    for c in cookies or []:
        if not (isinstance(c, dict) and c.get("name") and domain_match(host, c.get("domain"))):
            continue
        if name is not None and c.get("name") == name:
            continue
        parts.append(f"{c['name']}={c.get('value') or ''}")
    if name is not None:
        parts.append(f"{name}={token.get('value') or ''}")
    return "; ".join(parts)


def _cookie_expiry(morsel: Any, now: float) -> float:
    """Playwright ``expires`` (epoch seconds, ``-1`` = session cookie) of a Set-Cookie."""
    max_age = str(morsel.get("max-age") or "").strip()
    if max_age:
        try:
            return now + int(max_age)
        except ValueError:
            pass
    raw = str(morsel.get("expires") or "").strip()
    if raw:
        try:
            return parsedate_to_datetime(raw).timestamp()
        except (TypeError, ValueError, IndexError):
            pass
    return -1.0


#: Set-Cookie ``SameSite`` → Playwright's spelling (absent / unknown ⇒ the browser default).
_SAME_SITE = {"strict": "Strict", "lax": "Lax", "none": "None"}


def _same_cookie(a: dict, b: dict) -> bool:
    return (a.get("name") == b.get("name")
            and str(a.get("domain") or "").lstrip(".").lower()
            == str(b.get("domain") or "").lstrip(".").lower()
            and (a.get("path") or "/") == (b.get("path") or "/"))


def merge_set_cookies(state: dict, set_cookies: list[str], *, host: str, now: float) -> bool:
    """Merge the ``Set-Cookie`` lines of a portal response into ``state["cookies"]`` (R-3:
    a gateway portal renews its token server-side this way). Only cookies of ``host``
    (no ``Domain`` = host-only, or a ``Domain`` that domain-matches ``host``) are kept —
    a cookie for another domain is ignored, never stored. Same name + domain + path ⇒
    replaced; ``Max-Age <= 0`` or a past ``Expires`` ⇒ removed. ``True`` when the cookie
    jar changed. Values never reach a log or an error."""
    cookies = [c for c in (state.get("cookies") or []) if isinstance(c, dict)]
    changed = False
    for line in set_cookies or []:
        jar = SimpleCookie()
        try:
            jar.load(str(line))
        except CookieError:
            continue
        for name, morsel in jar.items():
            domain = str(morsel.get("domain") or "").strip()
            if domain and not domain_match(host, domain):
                continue
            new = {"name": name, "value": morsel.value,
                   "domain": "." + domain.lstrip(".") if domain else host,
                   "path": morsel.get("path") or "/",
                   "expires": _cookie_expiry(morsel, now),
                   "httpOnly": bool(morsel.get("httponly")),
                   "secure": bool(morsel.get("secure")),
                   "sameSite": _SAME_SITE.get(str(morsel.get("samesite") or "").lower(),
                                              "Lax")}
            old = next((c for c in cookies if _same_cookie(c, new)), None)
            gone = 0 <= new["expires"] <= now
            if gone:
                if old is not None:
                    cookies.remove(old)
                    changed = True
                continue
            if old is None:
                cookies.append(new)
                changed = True
            elif old.get("value") != new["value"]:
                cookies[cookies.index(old)] = {**old, **new}
                changed = True
    state["cookies"] = cookies
    return changed


def host_storage_state(state: dict, *, host: str, origin_url: str) -> dict:
    """``state`` narrowed to the portal: cookies that domain-match ``host`` (same rule
    as :func:`cookie_header`) and ``origins`` entries on ``origin_url``'s origin. A
    browser context also holds e.g. IdP cookies, which the session write refuses."""
    out = dict(state or {})
    out["cookies"] = [c for c in out.get("cookies") or []
                      if isinstance(c, dict) and domain_match(host, c.get("domain"))]
    portal = _origin(origin_url)
    out["origins"] = [o for o in out.get("origins") or []
                      if isinstance(o, dict) and _origin(o.get("origin")) == portal]
    return out


__all__ = [
    "FRESH_MARGIN_S", "PortalSessionError", "cookie_header", "domain_match",
    "encode_query", "fill_claims", "fill_path", "host_storage_state", "merge_set_cookies",
    "more_rows", "path_slots", "pick_token_cookie", "rows_at", "same_origin", "token_claims",
    "token_fresh",
]
