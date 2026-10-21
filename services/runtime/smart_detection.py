"""Smart detection engine — auto-tags recording steps with phase boundaries and dynamic params.

Stage 1 deliverable D5 — Worker Browser Recording (Phase B+C).
"""
from __future__ import annotations

import re

_DATE_PATTERNS = [
    re.compile(r"\d{1,2}[/\-\.]\d{1,2}[/\-\.]\d{2,4}"),
    re.compile(r"\d{4}[/\-\.]\d{1,2}[/\-\.]\d{1,2}"),
]

_OTP_KEYWORDS = re.compile(r"otp|mã|pin|code|xác.?nhận|verify", re.IGNORECASE)

_DOWNLOAD_KEYWORDS = re.compile(r"xuất|export|tải|download|kết.?xuất", re.IGNORECASE)

# ── Date-picker "mechanics" click detection (widget-agnostic) ────────────────
# A calendar-cell / month-nav / popup-open click is identified STRUCTURALLY — by a
# brittle positional selector, a bare day-number label, or month-nav / calendar-open
# semantics — NOT by a per-widget CSS allowlist. These clicks are only dropped when
# they immediately precede a captured date value (effect-anchored), so a legitimate
# click that merely happens before a date is never removed.
_POSITIONAL_SEL = re.compile(r":nth-(child|of-type)\(|\bnth-")
_DAY_NUMBER = re.compile(r"^\s*\d{1,2}\s*$")
_DAY_SELECTOR = re.compile(r"(^|=|>|\s)\d{1,2}\s*$")
_NAV_GLYPH = re.compile(r"[«»‹›◄►⟨⟩]|prev|next|previous|trước|sau|tháng|month|year|năm", re.IGNORECASE)
# `pick.*date` would match phrases like "pick the order date" — kept tight to
# explicit calendar/datepicker vocabulary so it never over-matches business labels.
_CAL_OPEN = re.compile(r"calendar|datepicker|date.?picker|lịch|chọn ngày", re.IGNORECASE)

# A click carries a STABLE identity when the recorder gave it a data-testid /
# aria-label / role-name / id-anchored css selector. Real calendar cells & month-nav
# arrows in every widget (Telerik, ant, native) have NONE of these — their only
# selectors are a bare text ("15", "»") and a positional css. So the day-number /
# nav-glyph heuristics fire ONLY on identity-less clicks, sparing a legitimately
# identified button that merely happens to be labelled "15" or "Next" (pagination,
# a numbered tab, a step button) from being dropped before a date input.
_STABLE_STRATEGIES = {"data-testid", "aria-label", "role-name"}

# Auth-flow callback/redirect URLs (OIDC/OAuth standard, portal-agnostic). The login
# phase of an SSO portal ends NOT at the first navigate after the password (that is
# still the IdP→app redirect, e.g. ``/signin-oidc?code=…&state=…`` whose code is
# single-use), but at the first navigate to a REAL app page. Replaying a consumed
# OIDC callback re-runs the handshake (hangs / re-login), so the boundary must skip
# these. Matched by W3C-standard markers — no per-portal host list.
_AUTH_CALLBACK_RE = re.compile(
    r"signin-oidc|/connect/(authorize|token|endsession)|/oauth2?/|/callback|/account/login|/saml",
    re.IGNORECASE,
)


def _is_auth_callback_url(url: str | None) -> bool:
    """True if ``url`` is an auth-flow callback/redirect (OIDC/OAuth) rather than a
    real app page — so the login-phase boundary skips past it. Generic: standard
    OIDC/OAuth path markers, plus the auth-code redirect signature (``code`` + ``state``
    query params together), which no normal app navigation carries."""
    if not isinstance(url, str) or not url:
        return False
    u = url.lower()
    if _AUTH_CALLBACK_RE.search(u):
        return True
    return "code=" in u and "state=" in u


def _click_has_stable_identity(step: dict) -> bool:
    """True if the recorder captured a stable (non-positional, non-bare-text) selector."""
    for sel in step.get("selectors") or []:
        strat = (sel.get("strategy") or "").strip().lower()
        val = (sel.get("value") or "").strip()
        if strat in _STABLE_STRATEGIES and val:
            return True
        # An id-anchored css (`#foo` / `#foo > a`) is a stable identity too. The
        # recorder only emits `#id...` when the id resolved a unique node.
        if strat == "css" and val.startswith("#") and not _POSITIONAL_SEL.search(val):
            return True
    return False


def _click_is_picker_mechanic(step: dict) -> bool:
    """True if a click step looks like date-picker mechanics (cell / nav / open).

    Widget-agnostic and STRUCTURAL: a click is mechanics when its only selector is a
    brittle positional css (a bare cell), OR — for an identity-less click — its label is
    a bare day-number / month-nav glyph. An explicit calendar/datepicker word in the
    label always qualifies (popup-open trigger). A click that the recorder gave a stable
    identity (id / aria-label / data-testid) is NEVER treated as a day-cell or nav arrow,
    so a real numbered or "Next" button is preserved even right before a date input."""
    if step.get("action") != "click":
        return False
    sels = [(x.get("value") or "").strip() for x in (step.get("selectors") or [])]
    desc = (step.get("description_auto") or "").strip()
    primary = sels[0] if sels else ""
    # No stable selector — the recorder lists stable selectors first, so a positional
    # primary means the element had no id/text/aria (a bare calendar cell).
    if primary and _POSITIONAL_SEL.search(primary):
        return True
    # Explicit calendar/datepicker vocabulary → popup-open trigger, drop regardless of
    # identity (an aria-label "open the calendar" on a real button is exactly the trigger).
    blob = desc + " " + " ".join(sels)
    if _CAL_OPEN.search(blob):
        return True
    # Day-number / month-nav heuristics are AMBIGUOUS with real business controls
    # (a "15" tab, a "Next" pager), so they apply ONLY to identity-less clicks — which
    # is precisely what calendar cells & nav arrows are across all widgets.
    if _click_has_stable_identity(step):
        return False
    if _DAY_NUMBER.match(desc) or any(_DAY_SELECTOR.search(s) for s in sels):
        return True
    return bool(_NAV_GLYPH.search(blob))


def _drop_picker_mechanic_clicks(steps: list[dict]) -> list[dict]:
    """Effect-based, widget-agnostic cleanup: drop the contiguous run of picker-mechanic
    clicks ENDING immediately before each captured ``date_field`` step. Replay sets the
    date value directly, so these clicks (calendar cells, month nav, popup open) are pure
    noise that breaks replay with brittle positional/hover selectors."""
    drop: set[int] = set()
    for i, s in enumerate(steps):
        if "date_field" not in (s.get("tags") or []):
            continue
        j = i - 1
        while j >= 0 and steps[j].get("action") == "click" and _click_is_picker_mechanic(steps[j]):
            drop.add(j)
            j -= 1
    if not drop:
        return steps
    return [s for k, s in enumerate(steps) if k not in drop]


def _date_field_id(step: dict) -> str | None:
    """The element id behind a date_field step's primary id-selector, if any."""
    for sel in step.get("selectors") or []:
        v = (sel.get("value") or "").strip()
        if v.startswith("#"):
            return v[1:].split(">")[0].split()[0].strip() or None
    return None


def _same_picker(a: str, b: str) -> bool:
    """True if two element ids name the SAME logical date picker — one is a prefix of
    the other at a separator boundary (e.g. `cbo_fromDate` ⊂ `cbo_fromDate_dateInput`).
    Boundary check avoids falsely merging `date1` with `date10`. Convention-agnostic."""
    lo, hi = (a, b) if len(a) <= len(b) else (b, a)
    return a != b and hi.startswith(lo) and (len(hi) == len(lo) or hi[len(lo)] in "_-")


def _dedup_date_fields(steps: list[dict]) -> list[dict]:
    """Collapse duplicate date_field steps from the SAME picker (e.g. a widget's visible
    display input + its hidden ISO mirror). Keeps the more specific (longer-id) field —
    the visible one the user typed into / that replay targets. Belt to the recorder's
    visibility skip; both widget-agnostic."""
    df = [(i, _date_field_id(s)) for i, s in enumerate(steps) if "date_field" in (s.get("tags") or [])]
    drop: set[int] = set()
    for a in range(len(df)):
        ia, ida = df[a]
        if not ida or ia in drop:
            continue
        for b in range(a + 1, len(df)):
            ib, idb = df[b]
            if not idb or ib in drop:
                continue
            if _same_picker(ida, idb):
                drop.add(ia if len(ida) < len(idb) else ib)  # drop the shorter (base/mirror)
    return [s for k, s in enumerate(steps) if k not in drop] if drop else steps


def detect_phases(steps: list[dict]) -> list[dict]:
    """Analyze steps and add `tags` field + insert login phase boundary marker.

    Returns a new list (does not mutate input). IDEMPOTENT (TD-0217): re-detecting an
    already-detected recording yields the same steps — a tag is added only when absent,
    and incoming ``__login_phase_end`` markers are dropped and re-derived, so a re-run
    never duplicates tags or stacks a second boundary.
    """
    result: list[dict] = []
    login_boundary_inserted = False
    had_sensitive_input = False

    def _tag(step: dict, tag: str) -> None:
        if tag not in step["tags"]:
            step["tags"].append(tag)

    for step in steps:
        if step.get("action") == "__login_phase_end":
            continue  # re-derived below from the steps themselves
        s = {**step, "tags": list(step.get("tags", []))}

        action = s.get("action", "")
        sensitive = s.get("sensitive", False)
        value = s.get("value") or ""
        selectors = s.get("selectors", [])
        selector_text = " ".join(sel.get("value", "") for sel in selectors)

        # Track sensitive input for login boundary detection
        if action == "input" and sensitive:
            had_sensitive_input = True
            # OTP detection
            if _OTP_KEYWORDS.search(selector_text):
                _tag(s, "otp")

        # Login boundary: the first navigate after sensitive input that lands on a
        # REAL app page — auth-flow callbacks (OIDC ``/signin-oidc?code=…``) are still
        # part of login (their code is single-use), so skip them and set the boundary
        # before the first genuine app navigation. Replaying a consumed callback hangs
        # the handshake / re-logs-in, defeating the injected session.
        if (action == "navigate" and had_sensitive_input and not login_boundary_inserted
                and not _is_auth_callback_url(s.get("url"))):
            login_boundary_inserted = True
            # Insert marker BEFORE this navigate
            result.append({"action": "__login_phase_end", "seq": -1, "selectors": [], "value": None, "tags": ["login_boundary"], "sensitive": False, "dynamic": False, "timeout_seconds": 0, "description_auto": "Login phase boundary", "page_index": 0})

        # Date field detection
        if action == "input" and not sensitive and any(p.search(value) for p in _DATE_PATTERNS):
            _tag(s, "date_field")
            s["dynamic"] = True
            # RD-3: capture the portal's date format from the literal so a resolved
            # relative date is rendered in the SAME format the field expects.
            fmt = infer_date_format(value)
            if fmt:
                s["date_format"] = fmt

        # Download detection
        if action == "download":
            _tag(s, "likely_download")
        elif action == "click":
            click_text = s.get("description_auto", "") + " " + selector_text
            if _DOWNLOAD_KEYWORDS.search(click_text):
                _tag(s, "likely_download")

        result.append(s)

    # Effect-based, widget-agnostic removal of date-picker mechanic clicks (calendar
    # cells / month nav / popup open) that immediately precede a captured date value.
    result = _drop_picker_mechanic_clicks(result)

    # Collapse same-picker duplicate date fields (visible input + hidden ISO mirror).
    result = _dedup_date_fields(result)

    # Renumber seq
    for i, s in enumerate(result):
        s["seq"] = i

    return result


# ── Date format capture (relative-date-inputs RD-3) ──────────────────────────
#: Parse a captured date literal into (part1, sep, part2, sep, part3).
_DATE_FORMAT_RE = re.compile(r"^\s*(\d{1,4})([/\-.])(\d{1,2})([/\-.])(\d{1,4})\s*$")


def infer_date_format(literal: str) -> str:
    """Infer a date-format token string from a captured date literal.

    Returns e.g. ``dd/MM/yyyy`` (day-first), ``yyyy-MM-dd`` (ISO), preserving the
    literal's separator and component padding. Empty string when no date is detected.

    AMBIGUITY (spec Pass 1 F3): a single sample "08/07/2026" cannot distinguish
    dd/MM from MM/dd. Portals here are Vietnamese, so year-last defaults to
    DAY-FIRST (``dd/MM/yyyy``); the operator confirms/overrides in the recording
    editor and the schedule UI (the format travels on the declared input). We never
    silently pick MM/dd for a VN portal, which would fetch the wrong period.
    """
    if not isinstance(literal, str):
        return ""
    m = _DATE_FORMAT_RE.match(literal)
    if not m:
        return ""
    p1, sep1, p2, sep2, p3 = m.group(1), m.group(2), m.group(3), m.group(4), m.group(5)
    if sep1 != sep2:  # mixed separators → cannot form a clean token
        return ""
    mm = "MM" if len(p2) == 2 else "M"
    if len(p1) == 4:  # ISO: year-first
        dd = "dd" if len(p3) == 2 else "d"
        return f"yyyy{sep1}{mm}{sep2}{dd}"
    if len(p3) == 4:  # year-last → day-first (VN default)
        dd = "dd" if len(p1) == 2 else "d"
        return f"{dd}{sep1}{mm}{sep2}yyyy"
    return ""


def date_param_name(index: int) -> str:
    """Runtime param name for the Nth date_field in a recording.

    A search form's first date is the range start, the second the range end;
    names are English identifiers (project convention) so they read cleanly in
    DSL/templates as ``{{runtime.date_from}}`` / ``{{runtime.date_to}}``.
    """
    if index == 0:
        return "date_from"
    if index == 1:
        return "date_to"
    return f"date_{index + 1}"


def suggest_dynamic_params(steps: list[dict]) -> list[dict]:
    """Suggest a runtime-param binding for each date_field step, in order:
    the 1st date -> date_from, the 2nd -> date_to, the rest -> date_N."""
    suggestions: list[dict] = []
    date_index = 0
    for step in steps:
        if "date_field" in step.get("tags", []):
            param = date_param_name(date_index)
            suggestions.append({
                "seq": step.get("seq"),
                "field": "value",
                "current": step.get("value"),
                "suggested": f"{{{{runtime.{param}}}}}",
                "param": param,
                "reason": "date_field",
            })
            date_index += 1
    return suggestions
