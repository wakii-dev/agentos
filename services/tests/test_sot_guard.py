"""SoT anti-regression guard — lock in the config-SoT migration so nobody can
silently reintroduce hardcoded config / registries / role tuples (the
"không bao giờ back lại" guarantee).

Spec: ``docs/specs/sot-closeout-and-caching-layer.html`` §4 (Part B — guard chống
tái phát). Keep-code boundary: ``docs/architecture/sot-keep-code-boundary.html``.

This is an **AST guard over production code** (``services/`` excluding
``tests/``, ``sdk/`` and the config home). It asserts three properties; each
check is conservative and carries an EXPLICIT, COMMENTED allowlist so it is
reliable on the current clean tree (a guard that fails on legit code is worse
than no guard). When a shape was too noisy to detect reliably we narrowed it and
say so in the docstring — we do not ship a flaky check.

  A. No raw ``os.environ`` / ``os.getenv`` outside the config home + allowlist.
     (Shares the implementation with ``test_config_sot_p5_clean`` — re-asserted
     here so the SoT guard is a single, self-contained gate.)

  B. No NEW module-level role-group TUPLE/LIST/SET literal in
     ``services/api/routes_*.py`` / ``app.py`` (a ``_*_ROLES = (...)`` of role
     strings). Endpoint role gates must go through ``require_permission(key)``
     (the RBAC matrix, DB-overridable) — NOT a hoisted module constant that a future edit can quietly
     grow into a parallel, un-auditable RBAC source. One legitimate WebSocket
     gate is allowlisted with justification.

  C. (narrowed, high-signal) No NEW module-level dict keyed by VERTICAL names
     (finance/hr/cskh/…) in ``services/runtime`` outside the known seed/heuristic
     sources. A vertical-keyed dict is the shape of a hardcoded catalog of a
     migrated concept (domains / NIST profiles / redaction policies now live in
     Postgres). The known seed + onboarding-heuristic dicts are allowlisted by
     (file, name); anything NEW of that shape fails, pointing at the SoT stores.
"""
from __future__ import annotations

import ast
import re
from pathlib import Path

import pytest

from services.api.auth import VALID_ROLES

# ── Repo layout ──────────────────────────────────────────────────────────────
_REPO_ROOT = Path(__file__).resolve().parents[2]
_SERVICES = _REPO_ROOT / "services"
_API = _SERVICES / "api"
_RUNTIME = _SERVICES / "runtime"

_BOUNDARY_DOC = "docs/architecture/sot-keep-code-boundary.html"
_ADDING_DOC = "docs/architecture/adding-config.html"


# ─────────────────────────────────────────────────────────────────────────────
# Check A — single config home (no raw os.environ / os.getenv)
# ─────────────────────────────────────────────────────────────────────────────
# Files/dirs exempt from the single-config-home guard, each with a justification.
#   - services/api/config*.py        — the config home itself (owns the reads).
#   - services/tests/**              — tests legitimately set/read env.
#   - services/sdk/**                — the domain-pack SDK CLI must stay
#                                      dependency-free of the API config module.
#   - services/runtime/perf/benchmark_harness.py
#                                    — a pytest-benchmark wrapper that TEMPORARILY
#                                      writes AGENTOS_DF_BACKEND then restores it
#                                      (test/dev harness env mutation, not a prod read).
#   - services/runtime/ai/eval/kb_release_check.py
#                                    — ops CLI (runbook Phase 9–10), same class as the
#                                      sdk/benchmark harnesses: it reads KB_CHECK_PASSWORD
#                                      ONCE in main() so the login credential never has to
#                                      travel on argv (readable via `ps`). The read is a
#                                      pure-function injection (`resolve_password(..., env)`);
#                                      nothing here is served by the API, so routing it
#                                      through app Settings would add a dev-tool secret to
#                                      the production config surface instead of removing one.
_ENV_ALLOWLIST_SUBSTRINGS = (
    "/services/api/config.py",
    "/services/api/config_infra.py",
    # TD-0114 split _Fallback (the pydantic-missing settings shim) out of config.py
    # VERBATIM into config_fallback.py so config.py fits the LOC gate; its os.environ
    # reads ARE the config home (the last-resort settings source when pydantic is absent).
    "/services/api/config_fallback.py",
    # MR!394 Package 4P carved these two out of config_infra VERBATIM so the
    # TLS/browser config owner fits the 500-LOC gate; both are config home.
    "/services/api/config_llm.py",
    "/services/api/config_integrations.py",
    "/services/api/config_flags.py",
    # Carved out of config.py the same way: it owns the env reads for the live
    # integration flags, the analyzer mode, and the Postgres session timeouts. It is
    # already registered in ``scripts/lint-guardrails.sh`` (``is_config_file``); the
    # omission HERE made this guard block the config home itself — same class of slip
    # as the TD-0114 ``config_fallback.py`` omission above.
    "/services/api/config_flags_extra.py",
    "/services/api/config_tunables.py",
    # Carved out of config_tunables VERBATIM (merge of origin/ci, size budget): map
    # fan-out bounds + artifact retention seeds — config home, in ``is_config_file`` too.
    "/services/api/config_run_limits.py",
    "/services/tests/",
    "/services/sdk/",
    "/services/runtime/perf/benchmark_harness.py",
    "/services/runtime/ai/eval/kb_release_check.py",
    # kb-v2-port T-18 (v2 a51e47ba delta): the golden runner is the SAME class and the
    # same ONE rule (R-11) — KB_CHECK_PASSWORD read once in main() and injected into the
    # pure ``kb_eval_auth.resolve_password(..., env)``; otherwise the password goes on argv.
    "/services/runtime/ai/eval/kb_golden_run.py",
    # ETL v2→v3 (T-33): this file IS the ETL's config home and owns every read of
    # the SOURCE side — the v2 database DSN and the v2 object-store credentials.
    # Those belong to a one-off migration job, not to the serving platform, so
    # routing them through app Settings would permanently add v2 migration secrets
    # to the production config surface (the same argument as kb_release_check
    # above). It is already registered as a config file in
    # ``scripts/lint-guardrails.sh`` (``is_config_file`` matches ``*config.py``);
    # the omission HERE is the same class of slip as config_flags_extra.py.
    "/services/runtime/etl_v2/config.py",
    # Device layer (v3-device-execution) config home: owns the Edge signing key / kid /
    # gateway URL reads, fail-loud with no default (rules §6.3). Already a config file
    # for ``scripts/lint-guardrails.sh`` (``*config.py``) — same class of slip as above.
    "/services/runtime/devices/config.py",
    # Intent golden eval CLIs (T-15), same class as kb_release_check: each reads an
    # endpoint / model / api-key / test DSN once in ``main()`` so a run can target an
    # arbitrary endpoint from the shell, and nothing here is served by the API.
    "/services/runtime/ai/eval/intent_golden_generate.py",
    "/services/runtime/ai/eval/intent_golden_run.py",
    # kb-faq-admin-restore T-1/T-2 (#1607): the FAQ-generation golden CLIs are the SAME
    # class as kb_golden_run — offline eval tools, nothing served by the API. ``build``
    # reads the read-only source DSN / bucket keys once in ``main()`` and injects the
    # mapping into ``kb_faq_golden_source.require(env, name)``; ``run`` hands
    # ``os.environ`` to the ONE password rule ``kb_eval_auth.resolve_password``.
    # Routing them through Settings would add CI-DB / eval-bucket credentials to the
    # serving platform's config surface.
    "/services/runtime/ai/eval/kb_faq_golden_build.py",
    "/services/runtime/ai/eval/kb_faq_golden_run.py",
    # Cowork App Center config home (#2747), in ``is_config_file`` (``*config.py``) too; the
    # omission here blocked conformance-gate on the 2026-12-08 prod release (#2856, #2857).
    "/services/api/cowork_appcenter_config.py",
)

# Real attribute access on the os env API (``os.environ`` / ``os.getenv`` /
# ``os.environ.get``) — matched only after string/comment blanking below.
_OS_ENV_RE = re.compile(r"\bos\s*\.\s*(environ|getenv)\b")


def _iter_py(root: Path):
    for py in root.rglob("*.py"):
        if "__pycache__" in py.as_posix():
            continue
        yield py


def _code_without_strings_and_comments(source: str) -> str:
    """Return source with string literals + docstrings blanked out so a guard
    regex only sees executable code (a docstring may legitimately mention
    ``os.environ`` / a role name in prose)."""
    try:
        tree = ast.parse(source)
    except SyntaxError:
        # If a file does not parse on this interpreter, fall back to raw text;
        # the guard then errs on the side of flagging (never hides a real read).
        return source

    spans: list[tuple[int, int, int, int]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            if (
                node.lineno is not None
                and node.end_lineno is not None
                and node.col_offset is not None
                and node.end_col_offset is not None
            ):
                spans.append(
                    (node.lineno, node.col_offset, node.end_lineno, node.end_col_offset)
                )

    lines = source.splitlines()
    for (ls, cs, le, ce) in spans:
        if ls == le:
            line = lines[ls - 1]
            lines[ls - 1] = line[:cs] + (" " * (ce - cs)) + line[ce:]
        else:
            lines[ls - 1] = lines[ls - 1][:cs]
            for i in range(ls, le - 1):
                lines[i] = ""
            lines[le - 1] = lines[le - 1][ce:]

    blanked = "\n".join(lines)
    return re.sub(r"#.*", "", blanked)


def test_no_raw_os_environ_outside_config_home():
    """No production module under services/ reads os.environ/os.getenv directly;
    every such read goes through a services.api.config accessor (single config home)."""
    offenders: list[str] = []
    for py in _iter_py(_SERVICES):
        p = py.as_posix()
        if any(sub in p for sub in _ENV_ALLOWLIST_SUBSTRINGS):
            continue
        source = py.read_text(encoding="utf-8", errors="replace")
        if "os.environ" not in source and "os.getenv" not in source:
            continue
        code = _code_without_strings_and_comments(source)
        for i, line in enumerate(code.splitlines(), start=1):
            if _OS_ENV_RE.search(line):
                offenders.append(f"{py.relative_to(_REPO_ROOT)}:{i}: {line.strip()}")

    assert not offenders, (
        "Raw os.environ/os.getenv read found outside the config home. Route it "
        "through a services.api.config accessor (add the var to Settings first), "
        f"or extend the documented allowlist. See {_BOUNDARY_DOC} / {_ADDING_DOC}:\n  "
        + "\n  ".join(offenders)
    )


# ─────────────────────────────────────────────────────────────────────────────
# Check B — no module-level role-group tuple in routes/app
# ─────────────────────────────────────────────────────────────────────────────
# A module-level name -> (tuple|list|set|frozenset) of role strings is a parallel,
# un-auditable RBAC source. Endpoint gates MUST go through require_permission(key)
# (DB-overridable matrix), which is not a module-level _ROLES constant, so it
# does not trip this check.
#
# A string element is "role-like" iff it is in VALID_ROLES OR matches the role
# id shape ``namespace.name`` (lowercase, dotted) — this deliberately does NOT
# match file extensions like ``.docx`` (leading dot, no left-hand segment) so the
# check stays false-positive-free.
_ROLE_ID_RE = re.compile(r"^[a-z][a-z0-9_]*\.[a-z][a-z0-9_]*$")

# Allowlist: (file relative to services/api, variable name) → justification.
# Empty after role-parameterization P1: the browser WebSocket auth path used to
# hoist its allowed roles into the module constant ``_WS_ALLOWED_ROLES`` (the sole
# exemption); it now resolves them from the RBAC matrix via the
# ``_ws_allowed_roles()`` FUNCTION (``get_roles("sessions.manage")``), so there is
# no parallel module-level role tuple left to exempt. Any NEW entry must be a
# genuine, reviewed exception — never a parallel RBAC catalog.
_ROLE_TUPLE_ALLOWLIST: frozenset[tuple[str, str]] = frozenset()


def _module_level_assignments(tree: ast.Module):
    """Yield (target_name, value_node, lineno) for each module-level assignment."""
    for node in tree.body:
        if isinstance(node, ast.Assign):
            for tgt in node.targets:
                if isinstance(tgt, ast.Name):
                    yield tgt.id, node.value, node.lineno
        elif isinstance(node, ast.AnnAssign) and node.value is not None:
            if isinstance(node.target, ast.Name):
                yield node.target.id, node.value, node.lineno


def _string_collection_elts(value: ast.AST) -> list[str] | None:
    """If ``value`` is a tuple/list/set/frozenset(...) of *only* string literals,
    return that list of strings; else None. Returns None when any element is a
    non-string (so a mixed/dynamic collection is never misjudged)."""
    elts: list[ast.expr] | None = None
    if isinstance(value, (ast.Tuple, ast.List, ast.Set)):
        elts = list(value.elts)
    elif (
        isinstance(value, ast.Call)
        and isinstance(value.func, ast.Name)
        and value.func.id == "frozenset"
        and value.args
        and isinstance(value.args[0], (ast.Tuple, ast.List, ast.Set))
    ):
        elts = list(value.args[0].elts)
    if elts is None or not elts:
        return None
    out: list[str] = []
    for e in elts:
        if isinstance(e, ast.Constant) and isinstance(e.value, str):
            out.append(e.value)
        else:
            return None
    return out


def _is_role_like(s: str) -> bool:
    return s in VALID_ROLES or bool(_ROLE_ID_RE.match(s))


def test_no_module_level_role_tuple_in_routes():
    """No NEW module-level role-group tuple in routes_*.py / app.py — endpoint
    gates go through require_permission(key)."""
    files = sorted(_API.glob("routes_*.py")) + [_API / "app.py"]
    offenders: list[str] = []
    for f in files:
        if not f.exists():
            continue
        try:
            tree = ast.parse(f.read_text(encoding="utf-8"))
        except SyntaxError:  # pragma: no cover - syntactically broken prod file
            continue
        rel = f.name
        for name, value, lineno in _module_level_assignments(tree):
            strs = _string_collection_elts(value)
            if not strs:
                continue
            # Require EVERY element to be role-like and at least one to be a known
            # VALID_ROLE — keeps the check high-signal (a list of mixed strings, or
            # of dotted non-roles like file extensions, is ignored).
            if not all(_is_role_like(s) for s in strs):
                continue
            if not any(s in VALID_ROLES for s in strs):
                continue
            if (rel, name) in _ROLE_TUPLE_ALLOWLIST:
                continue
            offenders.append(
                f"{f.relative_to(_REPO_ROOT)}:{lineno}: {name} = {strs}"
            )

    assert not offenders, (
        "Module-level role-group tuple found in a routes file. Do NOT hoist role "
        "sets into a module constant — gate the endpoint with require_permission("
        "'<key>') (the DB-overridable RBAC matrix). "
        "If this is a genuine non-Depends "
        f"gate (e.g. a WebSocket handshake), add it to _ROLE_TUPLE_ALLOWLIST with "
        f"a justification. See {_BOUNDARY_DOC}:\n  " + "\n  ".join(offenders)
    )


# ─────────────────────────────────────────────────────────────────────────────
# Check C — no NEW vertical-keyed catalog dict in services/runtime
# ─────────────────────────────────────────────────────────────────────────────
# A module-level dict literal keyed by VERTICAL names is the shape of a hardcoded
# catalog of a migrated concept (domains, NIST profiles, redaction policies now
# live in Postgres SoT). We flag a NEW one outside the known seed/heuristic
# sources. This is deliberately NARROW + high-signal: only the vertical-keyed-dict
# shape is checked (there are exactly five in the clean tree, all allowlisted by
# (file, name)). We intentionally do NOT also flag "a list of role/skill_type
# strings" — none exist in runtime today, so such a check would have nothing to
# anchor against and could only add false-positive risk. The keep-code boundary
# doc + the require_permission/store patterns are the durable guard for those.
_VERTICAL_NAMES = frozenset({"finance", "hr", "cskh", "general", "tax"})
_MIN_VERTICAL_KEYS = 2  # ≥2 vertical keys ⇒ it's a per-vertical catalog, not incidental

# Allowlist of KNOWN, legitimate vertical-keyed dicts — (path suffix, var name):
#   - the SoT SEED sources (the DB is seeded FROM these; they are the single
#     source the migration materialises):
#       * governance/vertical_detector._VERTICAL_KEYWORDS  — vertical detection seed
#       * migrations/domains._VERTICAL_KEYWORDS            — same seed, used by the migration
#       * governance/nist_profile_loader._PROFILES         — NIST profile seed
#   - onboarding HEURISTIC helpers (suggestion engines, not config catalogs —
#     they propose a starting point a human then edits; not read as runtime SoT):
#       * onboarding/pack_suggester.VERTICAL_KEYWORDS
#       * onboarding/redaction_suggester.VERTICAL_POLICIES
_VERTICAL_DICT_ALLOWLIST: frozenset[tuple[str, str]] = frozenset({
    ("runtime/governance/vertical_detector.py", "_VERTICAL_KEYWORDS"),
    ("runtime/migrations/domains.py", "_VERTICAL_KEYWORDS"),
    ("runtime/governance/nist_profile_loader.py", "_PROFILES"),
    ("runtime/onboarding/pack_suggester.py", "VERTICAL_KEYWORDS"),
    ("runtime/onboarding/redaction_suggester.py", "VERTICAL_POLICIES"),
})


def _rel_runtime(path: Path) -> str:
    """Path relative to services/, posix — e.g. ``runtime/governance/x.py``."""
    return path.relative_to(_SERVICES).as_posix()


def test_no_new_vertical_keyed_catalog_in_runtime():
    """No NEW module-level dict keyed by vertical names in services/runtime —
    per-vertical config lives in the DB SoT stores (domains/nist/redaction)."""
    offenders: list[str] = []
    for f in _iter_py(_RUNTIME):
        rel = _rel_runtime(f)
        try:
            tree = ast.parse(f.read_text(encoding="utf-8"))
        except SyntaxError:  # pragma: no cover
            continue
        for name, value, lineno in _module_level_assignments(tree):
            if not isinstance(value, ast.Dict):
                continue
            keys = [
                k.value
                for k in value.keys
                if isinstance(k, ast.Constant) and isinstance(k.value, str)
            ]
            vmatch = [k for k in keys if k in _VERTICAL_NAMES]
            if len(vmatch) < _MIN_VERTICAL_KEYS:
                continue
            if (rel, name) in _VERTICAL_DICT_ALLOWLIST:
                continue
            offenders.append(f"{rel}:{lineno}: {name} keyed by {sorted(set(vmatch))}")

    assert not offenders, (
        "NEW vertical-keyed dict found in services/runtime — this is the shape of "
        "a hardcoded per-vertical catalog. Per-vertical config is SoT in Postgres: "
        "use the domains store / nist store / domain_redaction store (admin-managed, "
        "seed-then-load), not a hardcoded dict. If this is a genuine new seed source, "
        "add it to _VERTICAL_DICT_ALLOWLIST with a justification. See "
        f"{_BOUNDARY_DOC}:\n  " + "\n  ".join(offenders)
    )


# ─────────────────────────────────────────────────────────────────────────────
# Meta — the guard's own allowlists must stay anchored to real code
# ─────────────────────────────────────────────────────────────────────────────
def test_role_tuple_allowlist_entries_exist():
    """Every _ROLE_TUPLE_ALLOWLIST entry must point at a real module-level
    assignment — so a deleted/renamed constant can't leave a dead exemption that
    silently re-permits a future role tuple of the same name."""
    stale: list[str] = []
    for rel, name in _ROLE_TUPLE_ALLOWLIST:
        f = _API / rel
        if not f.exists():
            stale.append(f"{rel}:{name} (file missing)")
            continue
        tree = ast.parse(f.read_text(encoding="utf-8"))
        names = {n for n, _v, _l in _module_level_assignments(tree)}
        if name not in names:
            stale.append(f"{rel}:{name} (no such module-level assignment)")
    assert not stale, (
        "Stale _ROLE_TUPLE_ALLOWLIST entries (remove them — the exemption no longer "
        "anchors to real code):\n  " + "\n  ".join(stale)
    )


def test_vertical_dict_allowlist_entries_exist():
    """Every _VERTICAL_DICT_ALLOWLIST entry must point at a real vertical-keyed
    dict — a stale exemption would silently re-permit a hardcoded catalog."""
    stale: list[str] = []
    for rel, name in _VERTICAL_DICT_ALLOWLIST:
        f = _SERVICES / rel
        if not f.exists():
            stale.append(f"{rel}:{name} (file missing)")
            continue
        tree = ast.parse(f.read_text(encoding="utf-8"))
        found = False
        for n, v, _l in _module_level_assignments(tree):
            if n == name and isinstance(v, ast.Dict):
                found = True
                break
        if not found:
            stale.append(f"{rel}:{name} (no such module-level dict)")
    assert not stale, (
        "Stale _VERTICAL_DICT_ALLOWLIST entries (remove them):\n  "
        + "\n  ".join(stale)
    )


@pytest.mark.parametrize("doc", [_BOUNDARY_DOC, _ADDING_DOC])
def test_boundary_docs_exist(doc):
    """The guard's failure messages point developers at these docs — they must
    exist so the actionable advice is real."""
    assert (_REPO_ROOT / doc).is_file(), f"missing authoritative doc: {doc}"
