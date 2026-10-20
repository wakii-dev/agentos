"""Portal detection (R-05 / T-06).

Given a job analysis (data sources detected from the uploaded doc) plus any chat
refinement text, work out which login portals the workflow will need a captured
session for. Each detected portal is matched against the ``portal_catalog`` so
the builder can gate recording on an existing session (R-06) and the runtime can
bind/replay it (R-03). Matching is deterministic fuzzy (catalog tokens vs. the
job's own text) — no per-request LLM call, so it is cheap, testable and stable.

Output: ``required_sessions[]`` where each item is either
  - a catalog match: ``{source_system, display_name, login_url, success_pattern,
    matched: True}`` — a session for this portal is required, and
  - an unmatched portal-looking source: ``{source_system: <suggested slug>,
    display_name, matched: False, suggest_add: True, mention}`` — the user should
    add it to the catalog first.
"""
from __future__ import annotations

import re
from typing import Any

from services.runtime.text_utils import slugify_vi

# A data source looks like an auth-gated portal when it is explicitly a portal,
# or its text mentions logging in to a web system.
_PORTAL_HINT = re.compile(
    r"(?i)(portal|đăng nhập|\blogin\b|\bcổng\b|merchant|web app|webapp|website|\bsso\b)"
)
# Non-portal access methods that never need a browser login session.
# ``device_recording``: the login happens on the person's own machine (BYOT) — the
# server never needs a portal session for it (spec tax-reconciliation-onboarding R-6).
_DEVICE_ACCESS = {"device_recording"}
_NON_PORTAL_ACCESS = {"upload", "sql_query", *_DEVICE_ACCESS}


def _slug(name: str) -> str:
    """Derive a catalog source_system key from a free-text portal name.

    Vietnamese-aware (BUG #1): "Cổng thanh toán" → "cong_thanh_toan", not
    "c_ng_thanh_to_n" with the accented letters dropped.
    """
    return slugify_vi(name, fallback="portal")


def _token_matches(token: str, haystack: str) -> bool:
    """Does ``token`` occur in ``haystack``?

    Bare alphanumeric tokens (no space, no dot — e.g. ``alepay``, ``erp``) are
    matched on word boundaries so a short source_system can't false-positive
    inside an unrelated word (e.g. ``erp`` in "ent**erp**rise"). Tokens that
    already carry structure (a host like ``report.frt.vn`` or a multi-word
    display name like ``alepay merchant``) are specific enough to match as a
    plain substring."""
    if not token:
        return False
    if token.isalnum():  # bare key — anchor to word boundaries
        return re.search(rf"(?<![a-z0-9]){re.escape(token)}(?![a-z0-9])", haystack) is not None
    return token in haystack


def _catalog_tokens(portal: dict) -> list[str]:
    """Specific, low-false-positive match tokens for a catalog entry: the
    source_system (and de-underscored forms), the login_url host, and the full
    display_name. Deliberately NOT individual host words (e.g. 'report') — those
    are too common in finance docs and would over-match."""
    toks: set[str] = set()
    src = (portal.get("source_system") or "").lower().strip()
    if src:
        toks.add(src)
        toks.add(src.replace("_", " "))
        toks.add(src.replace("_", ""))
    dn = (portal.get("display_name") or "").lower().strip()
    if dn:
        toks.add(dn)
    url = portal.get("login_url") or ""
    m = re.search(r"https?://([^/]+)", url.lower())
    if m:
        toks.add(m.group(1))  # full host, e.g. report.frt.vn
    return [t for t in toks if len(t) >= 3]


def _is_portal_source(ds: dict) -> bool:
    if (ds.get("access_method") or "").lower() == "portal":
        return True
    if (ds.get("access_method") or "").lower() in _NON_PORTAL_ACCESS:
        return False
    blob = f"{ds.get('name', '')} {ds.get('description', '')}"
    return bool(_PORTAL_HINT.search(blob))


def detect_required_portals(
    analysis: dict[str, Any], portals: list[dict], *, extra_text: str = "",
) -> list[dict]:
    """Return the list of login sessions this job needs.

    ``analysis`` — the job_analyzer/refiner output (uses ``data_sources``).
    ``portals`` — the portal_catalog (vault.list_portals()).
    ``extra_text`` — optional chat refinement message (R-05: detect from doc AND
    chat). Catalog mentions in the chat count even if not yet a data_source.
    """
    data_sources = analysis.get("data_sources") or []
    # Haystack = every data source's text + the chat message, lowercased.
    parts: list[str] = []
    for ds in data_sources:
        if str(ds.get("access_method") or "").lower() in _DEVICE_ACCESS:
            continue  # logged in on the person's machine — never a server session
        parts.append(str(ds.get("name", "")))
        parts.append(str(ds.get("description", "")))
        parts.append(str(ds.get("access_method", "")))
    parts.append(extra_text or "")
    haystack = " ".join(parts).lower()

    required: list[dict] = []
    matched_keys: set[str] = set()

    # 1) Catalog-driven matches — a portal in the catalog mentioned by this job.
    for portal in portals:
        src = (portal.get("source_system") or "").lower().strip()
        if not src or src in matched_keys:
            continue
        if any(_token_matches(tok, haystack) for tok in _catalog_tokens(portal)):
            matched_keys.add(src)
            required.append({
                "source_system": src,
                "display_name": portal.get("display_name") or src,
                "login_url": portal.get("login_url"),
                "success_pattern": portal.get("success_pattern"),
                "matched": True,
            })

    # 2) Portal-looking data sources not in the catalog — suggest adding them.
    for ds in data_sources:
        if not _is_portal_source(ds):
            continue
        name = str(ds.get("name", "")).strip()
        text = f"{name} {ds.get('description', '')}".lower()
        # Skip if this source already corresponds to a matched catalog entry.
        if any(any(_token_matches(tok, text) for tok in _catalog_tokens(p))
               for p in portals if (p.get("source_system") or "").lower() in matched_keys):
            continue
        slug = _slug(name)
        if slug in matched_keys:
            continue
        matched_keys.add(slug)
        required.append({
            "source_system": slug,
            "display_name": name or slug,
            "login_url": None,
            "matched": False,
            "suggest_add": True,
            "mention": name,
        })

    return required
