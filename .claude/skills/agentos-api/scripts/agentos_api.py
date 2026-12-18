#!/usr/bin/env python3
"""agentos_api.py — call the existing AgentOS API as one user, behind fixed gates.

Spec: docs/specs/agentos-api-skill.html. Standard library only (Python 3.12).

Gate order before anything is sent:
  profile file mode (0600) → URL must not name ``agentops`` and must be https (http for
  localhost only) → path is plain and in ``routes.json``
  → a non-GET call needs ``--write`` → ``POST /runs`` needs ``AGENTOS_TIER=ci``.

Exit codes: 0 done · 1 the API answered with an error · 2 refused by a gate / bad usage
· 3 sign-in failed. The script never prints the user name, the password or a token.
"""
from __future__ import annotations

import argparse
import http.client
import json
import os
import random
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import form_upload  # noqa: E402  (sibling module of this script)
import private_file  # noqa: E402  (sibling module of this script)

EXIT_OK, EXIT_API, EXIT_REFUSED, EXIT_LOGIN = 0, 1, 2, 3

SKILL_DIR = Path(__file__).resolve().parent.parent
ROUTES_FILE = SKILL_DIR / "routes.json"
PROFILE_DIR = Path(".config") / "agentos-api"          # under the user's home (older place)
DEFAULT_PROFILE = "ci"
REQUIRED_KEYS = ("AGENTOS_URL", "AGENTOS_USERNAME", "AGENTOS_PASSWORD")

TIMEOUT_S = 60                  # every request
GET_ATTEMPTS = 3                # GET only; a write is never sent twice
BACKOFF_BASE_S = 0.5
RETRY_STATUSES = frozenset({502, 503, 504})
TOKEN_SKEW_S = 30               # renew this long before the token expires
DEFAULT_TTL_S = 60              # when the login answer carries no ``expires_in``
DEFAULT_MAX_BYTES = 20000
MAX_RESPONSE_BYTES = 50 * 1024 * 1024   # a larger answer is refused, never read whole
LOOPBACK_HOSTS = frozenset({"localhost", "127.0.0.1", "::1"})   # plain http only here

#: The one route that only a ``ci`` profile may call (R-7).
CI_ONLY = frozenset({("POST", "/runs")})

MASK = "***"
_SECRET_SUFFIX = re.compile(r"(token|secret|password|passwd|authorization|cookie"
                            r"|(api|private|access)[_-]?key)$", re.IGNORECASE)
_SECRET_ANYWHERE = re.compile(r"secret|password|passwd", re.IGNORECASE)
_JWT = re.compile(r"eyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]+")
_BEARER = re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._~+/=-]{8,}")
_PROFILE_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,62}$")


class Refused(Exception):
    """A gate said no (or the call is malformed) — nothing was sent. Exit 2."""


class LoginFailed(Exception):
    """Sign-in or token renewal did not give a token. Exit 3."""


class ApiError(Exception):
    """The API answered with an HTTP error. Exit 1."""

    def __init__(self, status: int, body: bytes):
        super().__init__(f"HTTP {status}")
        self.status, self.body = status, body


# ── profile ──────────────────────────────────────────────────────────────────

def profile_paths(name: str) -> tuple[Path, Path]:
    if not _PROFILE_NAME.match(name):
        raise Refused(f"profile name {name!r} is not valid (letters, digits, - and _)")
    return private_file.locate(name, SKILL_DIR, Path.home() / PROFILE_DIR)


def _assert_private(path: Path, what: str, *, folder: bool = False) -> None:
    problem = private_file.problem(path, folder=folder)   # mode bits, or the ACL on Windows
    if problem:
        raise Refused(f"{what} {path} {problem}")


def load_profile(name: str) -> dict[str, str]:
    env_path, _ = profile_paths(name)
    if not env_path.is_file():
        raise Refused(f"no profile file: copy env.example of this skill to "
                      f"{SKILL_DIR / ('.env.' + name)}, fill it in and chmod 600")
    _assert_private(env_path, "profile file")
    if env_path.parent != SKILL_DIR:   # whoever can write the skill folder owns the script too
        _assert_private(env_path.parent, "profile directory", folder=True)
    values: dict[str, str] = {}
    for raw in env_path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
            value = value[1:-1]
        values[key.strip()] = value
    missing = [k for k in REQUIRED_KEYS if not values.get(k)]
    if missing:
        raise Refused(f"profile file {env_path} lacks: {', '.join(missing)}")
    values["AGENTOS_URL"] = values["AGENTOS_URL"].rstrip("/")
    return values


def tier_of(profile: dict[str, str]) -> str:
    """``ci`` only when the profile says so; missing or unknown means production."""
    return "ci" if profile.get("AGENTOS_TIER", "").strip().lower() == "ci" else "production"


def check_url(url: str) -> None:
    if "agentops" in url.lower():
        raise Refused("AGENTOS_URL names 'agentops': that is another product, refused")
    parts = urllib.parse.urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise Refused("AGENTOS_URL must be an http(s) URL")
    if parts.scheme == "http" and parts.hostname not in LOOPBACK_HOSTS:
        raise Refused("AGENTOS_URL must be https (plain http would send the password and the "
                      "token unencrypted; http is accepted for localhost only)")
    if parts.username or parts.password or parts.query or parts.fragment:
        raise Refused("AGENTOS_URL must be a bare origin (no user info, query or fragment)")


# ── allowlist + gates ────────────────────────────────────────────────────────

def load_routes() -> list[dict]:
    routes = json.loads(ROUTES_FILE.read_text(encoding="utf-8"))
    if not isinstance(routes, list) or not routes:
        raise Refused(f"{ROUTES_FILE} is not a non-empty list")
    return routes


def _segments(path: str) -> list[str]:
    return path.strip("/").split("/")


def match_route(routes: list[dict], method: str, path: str) -> dict | None:
    want = _segments(path)
    for route in routes:
        have = _segments(route["path"])
        if route["method"] != method or len(have) != len(want):
            continue
        if all(h == w or (h.startswith("{") and h.endswith("}")) for h, w in zip(have, want)):
            return route
    return None


def check_path(path: str) -> None:
    if not path.startswith("/") or path.startswith("/api/"):
        raise Refused("path must start with '/' and carry no '/api' prefix (e.g. /workflows)")
    if any(ch in path for ch in "?#%\\") or not path.isascii() or not path.isprintable() \
            or " " in path:
        raise Refused("path must be plain ASCII: pass parameters with --query k=v")
    if any(seg in ("", ".", "..") for seg in path[1:].split("/")):
        raise Refused("path has an empty, '.' or '..' segment, or a trailing '/'")


def check_gates(routes: list[dict], method: str, path: str, *, write: bool, tier: str) -> dict:
    check_path(path)
    route = match_route(routes, method, path)
    if route is None:
        raise Refused(f"{method} {path} is not in the allowlist (see --routes)")
    if method != "GET" and not write:
        raise Refused(f"{method} {path} changes data: it needs --write, after the user agreed")
    if (route["method"], route["path"]) in CI_ONLY and tier != "ci":
        raise Refused(f"{method} {route['path']} is allowed only for a profile with "
                      "AGENTOS_TIER=ci (missing or unknown tier counts as production)")
    return route


# ── HTTP ─────────────────────────────────────────────────────────────────────

class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Never follow a redirect: the Bearer must not travel to another address."""

    def redirect_request(self, *_args, **_kwargs):
        return None


_OPENER = urllib.request.build_opener(_NoRedirect)


def http_call(method: str, url: str, *, token: str | None = None, body: bytes | None = None,
              attempts: int = 1, content_type: str = "application/json") -> tuple[int, bytes]:
    headers = {"Accept": "application/json", "User-Agent": "agentos-api-skill"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    if body is not None:
        headers["Content-Type"] = content_type
    for attempt in range(1, attempts + 1):
        req = urllib.request.Request(url, data=body, method=method, headers=headers)
        try:
            with _OPENER.open(req, timeout=TIMEOUT_S) as resp:
                if "event-stream" in (resp.headers.get("Content-Type") or "").lower():
                    raise ApiError(0, b"the route answers with a stream; not supported")
                payload = resp.read(MAX_RESPONSE_BYTES + 1)
                if len(payload) > MAX_RESPONSE_BYTES:
                    raise ApiError(0, b"the answer is too large; narrow the request")
                return resp.status, payload
        except urllib.error.HTTPError as exc:
            payload = exc.read(MAX_RESPONSE_BYTES)
            if exc.code in RETRY_STATUSES and attempt < attempts:
                _sleep_backoff(attempt)
                continue
            raise ApiError(exc.code, payload) from None
        except (OSError, http.client.HTTPException) as exc:   # URLError, timeout, TLS, reset
            if attempt < attempts:
                _sleep_backoff(attempt)
                continue
            reason = getattr(exc, "reason", None) or exc
            raise ApiError(0, f"network error: {type(exc).__name__}: {reason}".encode()) from None
    raise AssertionError("unreachable")


def _sleep_backoff(attempt: int) -> None:
    time.sleep(BACKOFF_BASE_S * (2 ** (attempt - 1)) + random.uniform(0, BACKOFF_BASE_S))


# ── token ────────────────────────────────────────────────────────────────────

def _read_cache(path: Path, base_url: str) -> dict:
    if not path.is_file():
        return {}
    _assert_private(path, "token cache")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except ValueError:
        return {}
    return data if isinstance(data, dict) and data.get("url") == base_url else {}


def _write_cache(path: Path, base_url: str, grant: dict) -> dict:
    token = grant.get("access_token")
    if not isinstance(token, str) or not token:
        raise LoginFailed("the sign-in answer carries no access token")
    try:
        ttl = float(grant.get("expires_in") or DEFAULT_TTL_S)
    except (TypeError, ValueError):
        ttl = DEFAULT_TTL_S
    data = {"url": base_url, "access_token": token,
            "refresh_token": grant.get("refresh_token") or "",
            "expires_at": time.time() + ttl}
    # Born 0600 under a private name, then moved into place: never readable by others,
    # never a half-written cache, never written through a link.
    tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    tmp.unlink(missing_ok=True)                     # a leftover of a killed run
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0), 0o600)
    private_file.restrict(tmp)   # Windows: explicit ACL, not the process default (#3389)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(data, fh)
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)
    return data


def _grant(base_url: str, route: str, payload: dict, what: str) -> dict:
    try:
        _, raw = http_call("POST", f"{base_url}/api/auth/{route}",
                           body=json.dumps(payload).encode())
    except ApiError as exc:
        hint = " (wrong user name or password?)" if exc.status == 401 and route == "login" else ""
        # Only a plain ``detail`` string is shown: a validation answer can echo the input.
        detail = _parse(exc.body)
        detail = detail.get("detail") if isinstance(detail, dict) else detail
        shown = f" — {render(detail, 300)}" if isinstance(detail, str) and detail else ""
        raise LoginFailed(f"{what} failed: HTTP {exc.status}{hint}{shown}") from None
    grant = _parse(raw)
    if not isinstance(grant, dict):
        raise LoginFailed(f"{what} failed: the answer is not a JSON object")
    return grant


def get_token(profile: dict[str, str], cache_path: Path, *, force: bool = False) -> str:
    """Reuse the cached token, else renew it, else sign in. ``force`` skips the reuse."""
    base_url = profile["AGENTOS_URL"]
    cache = _read_cache(cache_path, base_url)
    if not force and cache.get("access_token") and \
            float(cache.get("expires_at") or 0) - TOKEN_SKEW_S > time.time():
        return cache["access_token"]
    if cache.get("refresh_token"):
        try:
            grant = _grant(base_url, "refresh", {"refresh_token": cache["refresh_token"]},
                           "token renewal")
            return _write_cache(cache_path, base_url, grant)["access_token"]
        except LoginFailed:
            pass                                    # an expired refresh token: sign in again
    grant = _grant(base_url, "login", {"username": profile["AGENTOS_USERNAME"],
                                       "password": profile["AGENTOS_PASSWORD"]}, "sign-in")
    return _write_cache(cache_path, base_url, grant)["access_token"]


def call_api(profile: dict[str, str], cache_path: Path, method: str, path: str,
             query: list[tuple[str, str]], body: bytes | None,
             content_type: str = "application/json") -> tuple[int, bytes]:
    url = f"{profile['AGENTOS_URL']}/api{path}"
    if query:
        url += "?" + urllib.parse.urlencode(query)
    attempts = GET_ATTEMPTS if method == "GET" else 1
    token = get_token(profile, cache_path)
    try:
        return http_call(method, url, token=token, body=body, attempts=attempts,
                         content_type=content_type)
    except ApiError as exc:
        if exc.status != 401:
            raise
    # 401 = the API refused the token before doing anything: renew once and resend.
    token = get_token(profile, cache_path, force=True)
    return http_call(method, url, token=token, body=body, attempts=attempts,
                     content_type=content_type)


# ── output ───────────────────────────────────────────────────────────────────

def _is_secret_key(key: str) -> bool:
    return bool(_SECRET_SUFFIX.search(key) or _SECRET_ANYWHERE.search(key))


def mask(value, key: str = ""):
    """Hide the value of every secret-like key; numbers, booleans and null stay."""
    if key and _is_secret_key(key) and value not in (None, "", [], {}) \
            and not isinstance(value, (bool, int, float)):
        return MASK
    if isinstance(value, dict):
        return {k: mask(v, str(k)) for k, v in value.items()}
    if isinstance(value, list):
        return [mask(v) for v in value]
    return value


def _parse(raw: bytes):
    text = raw.decode("utf-8", errors="replace")
    try:
        return json.loads(text)
    except ValueError:
        return text


def render(data, max_bytes: int) -> str:
    text = data if isinstance(data, str) else json.dumps(mask(data), ensure_ascii=False, indent=1)
    text = _BEARER.sub(f"Bearer {MASK}", _JWT.sub(MASK, text))
    raw = text.encode("utf-8")
    if len(raw) <= max_bytes:
        return text
    cut = raw[:max_bytes].decode("utf-8", errors="ignore")
    return (f"{cut}\n... [cut: {max_bytes} of {len(raw)} bytes shown; narrow the request "
            "or raise --max-bytes]")


def error_view(status: int, raw: bytes) -> dict:
    body = _parse(raw)
    view: dict = {"http_status": status}
    if isinstance(body, dict):
        keys = ("code", "title", "detail", "resolution", "location", "errors", "trace_id",
                # what a refused publish of a draft says to do next (review #3320)
                "reason", "next", "version_id", "test_runs")
        picked = {k: body[k] for k in keys if body.get(k) is not None}
        view.update(picked or {"body": body})
    else:
        view["body"] = body
    return view


# ── command line ─────────────────────────────────────────────────────────────

def _read_body(source: str | None) -> bytes | None:
    if source is None:
        return None
    try:
        text = sys.stdin.read() if source == "-" else Path(source).read_text(encoding="utf-8")
    except OSError as exc:
        raise Refused(f"--data file cannot be read: {exc}") from None
    try:
        data = json.loads(text)
    except ValueError as exc:
        raise Refused(f"--data is not valid JSON: {exc}") from None
    hidden = _masked_paths(data)
    if hidden:
        raise Refused(f"--data carries the masked value {MASK!r} at {', '.join(hidden[:5])}: "
                      "this script hid the real value when it printed the answer, so sending "
                      "it back would overwrite the value — put the real value back")
    return json.dumps(data).encode("utf-8")


def _masked_paths(value, path: str = "") -> list[str]:
    """Paths whose value is exactly the mask :func:`mask` prints."""
    if value == MASK:
        return [path or "(body)"]
    if isinstance(value, dict):
        return [p for k, v in value.items() for p in _masked_paths(v, f"{path}.{k}" if path else str(k))]
    if isinstance(value, list):
        return [p for i, v in enumerate(value) for p in _masked_paths(v, f"{path}[{i}]")]
    return []


def _parse_query(pairs: list[str]) -> list[tuple[str, str]]:
    out = []
    for pair in pairs:
        key, sep, value = pair.partition("=")
        if not sep or not key:
            raise Refused(f"--query takes k=v, got {pair!r}")
        out.append((key, value))
    return out


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        prog="agentos_api.py",
        description="Call an allowlisted AgentOS API route as the profile's user.")
    ap.add_argument("method", nargs="?", help="GET | POST | PUT | PATCH")
    ap.add_argument("path", nargs="?", help="API path without /api, e.g. /workflows")
    ap.add_argument("--profile", help="profile name (default: $AGENTOS_PROFILE, else ci)")
    ap.add_argument("--query", action="append", default=[], metavar="k=v")
    ap.add_argument("--data", metavar="FILE|-", help="JSON body from a file, or - for stdin")
    ap.add_argument("--form", action="append", default=[], metavar="name=value",
                    help="multipart text field (routes marked multipart only)")
    ap.add_argument("--file", action="append", default=[], metavar="name=path",
                    help="multipart file field (routes marked multipart only)")
    ap.add_argument("--write", action="store_true",
                    help="allow a non-GET call (only after the user agreed to the change)")
    ap.add_argument("--max-bytes", type=int, default=DEFAULT_MAX_BYTES,
                    help=f"cut the output at this size (default {DEFAULT_MAX_BYTES})")
    ap.add_argument("--routes", action="store_true", help="print the allowlist and exit")
    ap.add_argument("--whoami", action="store_true",
                    help="GET /auth/me; prints only the display name and the roles")
    return ap


def run(argv: list[str]) -> int:
    ap = build_parser()
    args = ap.parse_args(argv)
    if args.max_bytes < 1:
        raise Refused("--max-bytes must be at least 1")
    routes = load_routes()
    if args.routes:
        for route in routes:
            flag = "write" if route.get("write") else "read "
            print(f"{flag}  {route['method']:<5} {route['path']}  — {route.get('note', '')}")
        return EXIT_OK
    if args.whoami:
        method, path = "GET", "/auth/me"
    elif args.method and args.path:
        method, path = args.method.upper(), args.path
    else:
        raise Refused("give <METHOD> <path>, or --routes, or --whoami (see --help)")

    profile_name = (args.profile
                    or os.environ.get("AGENTOS_PROFILE")  # guardrail-ignore: profile picker of a dev CLI outside services/, spec agentos-api-skill §Design
                    or DEFAULT_PROFILE)
    profile = load_profile(profile_name)                       # gate 1: file mode
    check_url(profile["AGENTOS_URL"])                          # gate 2: not agentops
    route = check_gates(routes, method, path, write=args.write,        # gates 3-5
                        tier=tier_of(profile))
    query = _parse_query(args.query)
    body, ctype = _read_body(args.data), "application/json"
    if args.form or args.file:
        body, ctype = form_upload.build(route, args.form, args.file, body)
    if method == "GET" and body is not None:
        raise Refused("a GET call takes no --data")

    _, cache_path = profile_paths(profile_name)
    _, raw = call_api(profile, cache_path, method, path, query, body, ctype)
    data = _parse(raw)
    if args.whoami and isinstance(data, dict):
        data = {"name": data.get("name"), "roles": data.get("roles")}
    print(render(data, args.max_bytes))
    return EXIT_OK


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdin, sys.stdout, sys.stderr):   # UTF-8 JSON, also on a Windows pipe
        stream.reconfigure(encoding="utf-8")
    try:
        return run(sys.argv[1:] if argv is None else argv)
    except (Refused, form_upload.MultipartError) as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return EXIT_REFUSED
    except LoginFailed as exc:
        print(f"login: {exc}", file=sys.stderr)
        return EXIT_LOGIN
    except ApiError as exc:
        print(render(error_view(exc.status, exc.body), DEFAULT_MAX_BYTES))
        return EXIT_API


if __name__ == "__main__":
    sys.exit(main())
