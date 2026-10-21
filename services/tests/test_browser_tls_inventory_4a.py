"""Shared browser TLS context policy — Package 4A, the STRUCTURAL half.

The behavioural contract (decision matrix, audit trail, alertable counter) lives in
``test_browser_tls_policy_4a.py``. This module proves the other half — that the policy is
the ONLY place a certificate-validation decision is made — structurally, over the real
production packages:

1. **One decision point** — an alias-aware AST inventory. Every context creator
   (``new_context``, ``launch_persistent_context``, and a ``Browser``-level ``new_page``,
   which creates an implicit context taking the same options) must take its kwargs from the
   policy helper, and no module other than the policy may write ``ignore_https_errors``.
2. **No second route** — no production module may disable validation another way: a
   Chromium launch switch (``--ignore-certificate-errors`` &c., which the in-process
   fallback DOES forward via ``launch_args``) or a non-browser escape hatch
   (``verify=False``, ``ssl._create_unverified_context``, ``CERT_NONE``,
   ``NODE_TLS_REJECT_UNAUTHORIZED``).
3. **The walker is not vacuous** — both halves are proven against synthetic sources: every
   import form of the helper is recognised, and every way of obtaining an unwrapped context
   is reported. The inventory and its anti-vacuity guard share ONE walker, so a walker that
   stopped matching cannot leave the "zero offenders" assertion passing trivially.
4. **The creator that was missed** — the tax-domain BI client built a context with no policy
   at all before 4A, so it is pinned by name.
"""
from __future__ import annotations

import ast
import re
from pathlib import Path

import pytest

_REPO_ROOT = Path(__file__).resolve().parents[2]
_PRODUCTION_PACKAGES = ("services/api", "services/runtime", "services/domain")
_POLICY_MODULE = "services/runtime/browser_context_opts.py"

#: The helper the inventory accepts as "policy-applied". A creator may reach it under an
#: alias, so the inventory resolves aliases rather than matching this name textually.
_POLICY_HELPER = "apply_tls_opts"

# ── The inventory: one decision point, proven structurally ────────────────────

#: Playwright methods that create a browser context outright. ``new_page`` is handled
#: separately below: the same name exists on ``BrowserContext`` (no arguments — fine) and
#: on ``Browser``, where it creates an IMPLICIT context that takes the SAME options, i.e.
#: an unwrapped creator.
_CONTEXT_CREATOR_METHODS = ("new_context", "launch_persistent_context")

#: Chromium switches that disable certificate validation at LAUNCH level. The policy is a
#: CONTEXT option, so a launch flag would route around it completely — and the in-process
#: fallback (``browser_pool_client.acquire_browser(launch_args=…)``) does forward args, so
#: this is a reachable surface even though no production caller uses it today.
_FORBIDDEN_LAUNCH_FLAGS = (
    "--ignore-certificate-errors",
    "--ignore-certificate-errors-spki-list",
    "--ignore-ssl-errors",
    "--allow-insecure-localhost",
)

#: The non-browser ways to stop verifying certificates. A production module that reaches a
#: portal over ``httpx``/``requests``/raw ``ssl`` would bypass the browser policy entirely,
#: so the same refusal has to hold there.
_FORBIDDEN_TLS_PRIMITIVES = (
    re.compile(r"verify\s*=\s*False"),
    re.compile(r"_create_unverified_context"),
    re.compile(r"\bCERT_NONE\b"),
    re.compile(r"check_hostname\s*=\s*False"),
    re.compile(r"NODE_TLS_REJECT_UNAUTHORIZED"),
)


def _iter_production_files() -> list[Path]:
    out: list[Path] = []
    for pkg in _PRODUCTION_PACKAGES:
        for py in (_REPO_ROOT / pkg).rglob("*.py"):
            if "__pycache__" in py.as_posix():
                continue
            out.append(py)
    return out


def _production_sources() -> list[tuple[str, str]]:
    """``(repo-relative path, source)`` for every production module except the policy."""
    out: list[tuple[str, str]] = []
    for path in _iter_production_files():
        rel = path.relative_to(_REPO_ROOT).as_posix()
        if rel == _POLICY_MODULE:
            continue
        out.append((rel, path.read_text(encoding="utf-8")))
    return out


def _policy_aliases(tree: ast.AST) -> set[str]:
    """Every local name that resolves to the policy helper, in ALL import forms.

    ``from …browser_context_opts import apply_tls_opts [as f]`` · ``from services.runtime
    import browser_context_opts [as m]`` · ``import services.runtime.browser_context_opts
    [as bco]``. The un-aliased module import is called by its FULL dotted path, so both
    spellings are registered — otherwise a legitimate creator is reported as an offender.
    """
    aliases: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            module = node.module or ""
            for a in node.names:
                if module.endswith("browser_context_opts") and a.name == _POLICY_HELPER:
                    aliases.add(a.asname or a.name)
                elif a.name == "browser_context_opts":
                    # ``from services.runtime import browser_context_opts [as m]``
                    aliases.add(f"{a.asname or a.name}.{_POLICY_HELPER}")
        elif isinstance(node, ast.Import):
            for a in node.names:
                if not a.name.endswith("browser_context_opts"):
                    continue
                if a.asname:
                    aliases.add(f"{a.asname}.{_POLICY_HELPER}")
                else:
                    # ``import a.b.browser_context_opts`` → called as a.b.…helper(…)
                    aliases.add(f"{a.name}.{_POLICY_HELPER}")
                    aliases.add(f"{a.name.split('.')[-1]}.{_POLICY_HELPER}")
    return aliases


def _call_name(func: ast.AST) -> str:
    if isinstance(func, ast.Name):
        return func.id
    if isinstance(func, ast.Attribute):
        base = _call_name(func.value)
        return f"{base}.{func.attr}" if base else func.attr
    return ""


def _is_context_creator(node: ast.Call) -> bool:
    """True when this call creates a browser context (so the policy must be applied)."""
    if not isinstance(node.func, ast.Attribute):
        return False
    if node.func.attr in _CONTEXT_CREATOR_METHODS:
        return True
    if node.func.attr == "new_page":
        # ``BrowserContext.new_page()`` takes no arguments; anything with arguments is
        # ``Browser.new_page(**options)`` — an implicit context with its own TLS options.
        if node.args or node.keywords:
            return True
        # Fail-safe direction, matching the policy itself: a receiver is exempt only when
        # it PROVES it is a BrowserContext (whose TLS decision was already made when the
        # context was built). An unrecognised receiver — ``b``, ``bro``, ``browser`` — is
        # treated as a Browser, i.e. an unwrapped implicit-context creator.
        tail = _call_name(node.func).rsplit(".", 1)[0].rsplit(".", 1)[-1].lower()
        return not ("context" in tail or "ctx" in tail)
    return False


#: Constructors that PROVE their result is not a Playwright object: a receiver bound from
#: one of these, in the same function, owns a ``new_page`` that has nothing to do with
#: TLS (PyMuPDF ``Document.new_page(width=, height=)`` draws a PDF page). Data, not a
#: per-file exception; the fail-safe default for every other receiver is unchanged.
_NON_BROWSER_CONSTRUCTORS = frozenset({"pymupdf.open", "fitz.open"})


def _non_browser_receivers(scope: ast.AST) -> set[str]:
    """Names bound in ``scope`` (one function, or the module) from a non-browser constructor."""
    names: set[str] = set()
    for node in ast.walk(scope):
        if (
            isinstance(node, ast.Assign)
            and isinstance(node.value, ast.Call)
            and _call_name(node.value.func) in _NON_BROWSER_CONSTRUCTORS
        ):
            names.update(t.id for t in node.targets if isinstance(t, ast.Name))
    return names


def _proven_non_browser(node: ast.Call, scopes: list[tuple[ast.AST, set[str]]]) -> bool:
    """True when ``node`` is ``<name>.new_page(...)`` and ``<name>`` was bound from a
    non-browser constructor in the innermost function that contains the call."""
    if node.func.attr != "new_page" or not isinstance(node.func.value, ast.Name):
        return False
    owner = None
    for scope, names in scopes:  # innermost wins: scopes are listed outermost first
        if any(child is node for child in ast.walk(scope)):
            owner = names
    return owner is not None and node.func.value.id in owner


def _classify_source(rel: str, src: str) -> tuple[list[str], list[str]]:
    """``(creators, unwrapped)`` for one module — ONE walker, so the inventory test and
    its anti-vacuity guard cannot disagree about what a creator is."""
    tree = ast.parse(src)
    aliases = _policy_aliases(tree)
    scopes = [
        (fn, _non_browser_receivers(fn))
        for fn in ast.walk(tree)
        if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef))
    ]
    creators: list[str] = []
    unwrapped: list[str] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call) or not _is_context_creator(node):
            continue
        if _proven_non_browser(node, scopes):
            continue
        where = f"{rel}:{node.lineno}"
        creators.append(where)
        applied = any(
            kw.arg is None
            and isinstance(kw.value, ast.Call)
            and _call_name(kw.value.func) in aliases
            for kw in node.keywords  # only ``**<call>`` can carry the policy
        )
        if not applied:
            unwrapped.append(where)
    return creators, unwrapped


def _inventory() -> tuple[list[str], list[str]]:
    creators: list[str] = []
    unwrapped: list[str] = []
    for rel, src in _production_sources():
        found, bad = _classify_source(rel, src)
        creators.extend(found)
        unwrapped.extend(bad)
    return sorted(creators), sorted(unwrapped)


#: The creator names that, obtained DYNAMICALLY, escape the static inventory above.
_DYNAMIC_CREATOR_NAMES = set(_CONTEXT_CREATOR_METHODS) | {"new_page"}


def _dynamic_creator_getattrs(rel: str, src: str) -> list[str]:
    """``getattr(x, "<creator>")`` sites — the DYNAMIC form the static AST inventory
    (``_is_context_creator``) cannot see, because the call's ``func`` is a ``getattr`` call,
    not an ``ast.Attribute`` (TD-0114a). ONE matcher, shared by the production guard and its
    anti-vacuity proof, so a matcher that stopped working cannot leave the guard passing
    trivially (same discipline as the inventory walker)."""
    out: list[str] = []
    for node in ast.walk(ast.parse(src)):
        if (
            isinstance(node, ast.Call)
            and _call_name(node.func) == "getattr"
            and len(node.args) >= 2
            and isinstance(node.args[1], ast.Constant)
            and node.args[1].value in _DYNAMIC_CREATOR_NAMES
        ):
            out.append(f"{rel}:{node.lineno}:getattr(...,{node.args[1].value!r})")
    return out


_WRAPPED_SNIPPETS = {
    "from-import": "from services.runtime.browser_context_opts import apply_tls_opts\n"
    "async def f(b): return await b.new_context(**apply_tls_opts({'a': 1}))\n",
    "from-import-aliased": "from services.runtime.browser_context_opts import "
    "apply_tls_opts as _tls\nasync def f(b): return await b.new_context(**_tls())\n",
    "relative-from-import": "from .browser_context_opts import apply_tls_opts\n"
    "async def f(b): return await b.new_context(**apply_tls_opts())\n",
    "module-from-import": "from services.runtime import browser_context_opts\n"
    "async def f(b): return await b.new_context(**browser_context_opts.apply_tls_opts())\n",
    "module-from-import-aliased": "from services.runtime import browser_context_opts as m\n"
    "async def f(b): return await b.new_context(**m.apply_tls_opts())\n",
    "module-import": "import services.runtime.browser_context_opts\n"
    "async def f(b):\n"
    "    return await b.new_context(**services.runtime.browser_context_opts.apply_tls_opts())\n",
    "module-import-aliased": "import services.runtime.browser_context_opts as bco\n"
    "async def f(b): return await b.new_context(**bco.apply_tls_opts())\n",
}

_UNWRAPPED_SNIPPETS = {
    "bare": "async def f(b): return await b.new_context()\n",
    "plain-kwargs": "async def f(b): return await b.new_context(viewport=None)\n",
    "spread-of-a-plain-dict": "async def f(b, kw): return await b.new_context(**kw)\n",
    "spread-of-a-foreign-call": "def other(): return {}\n"
    "async def f(b): return await b.new_context(**other())\n",
    "imported-but-not-used": "from services.runtime.browser_context_opts import apply_tls_opts\n"
    "async def f(b): return await b.new_context()\n",
    "browser-level-new-page": "async def f(browser): return await browser.new_page()\n",
    "browser-attr-new-page": "async def f(s): return await s._browser.new_page()\n",
    "renamed-browser-var-new-page": "async def f(bro): return await bro.new_page()\n",
    "new-page-with-options": "async def f(x): return await x.new_page(ignore_https_errors=True)\n",
    "persistent-context": "async def f(p): return await p.chromium.launch_persistent_context('/tmp')\n",
}


class TestOneDecisionPoint:
    def test_the_inventory_reports_zero_unwrapped_production_context_creators(self) -> None:
        assert _inventory()[1] == []

    def test_the_inventory_actually_finds_the_known_creators(self) -> None:
        """Anti-vacuity, sharing the SAME walker as the test above (a copied walker would
        keep passing while the real one silently stopped matching)."""
        creators = _inventory()[0]
        assert len(creators) >= 7, creators
        files = {c.split(":")[0] for c in creators}
        assert "services/domain/tax_reconciliation/bi_client.py" in files
        assert "services/runtime/browser_session.py" in files
        assert "services/runtime/session_probe.py" in files

    @pytest.mark.parametrize("form", sorted(_WRAPPED_SNIPPETS))
    def test_every_import_form_of_the_policy_helper_is_recognised(self, form: str) -> None:
        """Alias resolution, proven per form. A missed form fails the build on a creator
        that IS compliant — conservative, but still a defect."""
        creators, unwrapped = _classify_source("synthetic.py", _WRAPPED_SNIPPETS[form])
        assert creators, form
        assert unwrapped == [], form

    @pytest.mark.parametrize("form", sorted(_UNWRAPPED_SNIPPETS))
    def test_an_unwrapped_creator_cannot_slip_past_the_walker(self, form: str) -> None:
        """The adversarial half: each of these is a way to obtain a context (or an
        implicit one via ``Browser.new_page``) without the policy. All must be reported."""
        _, unwrapped = _classify_source("synthetic.py", _UNWRAPPED_SNIPPETS[form])
        assert len(unwrapped) == 1, form

    @pytest.mark.parametrize("receiver", ["context", "ctx", "self._context", "self._ctx"])
    def test_a_context_level_new_page_is_not_a_false_positive(self, receiver: str) -> None:
        """``BrowserContext.new_page()`` inherits the context's TLS decision — the policy
        was already applied when the context was built, so it must NOT be reported. These
        are the receiver spellings the production creators actually use."""
        creators, _ = _classify_source(
            "synthetic.py", f"async def f(context, ctx, self):\n    return {receiver}.new_page()\n"
        )
        assert creators == []

    def test_a_pymupdf_document_new_page_is_not_a_browser_context(self) -> None:
        """``pymupdf.open()`` returns a PDF document; its ``new_page(width=, height=)`` draws a
        page and creates no browser context (kb-v2-port: the golden synth renderer)."""
        src = (
            "import pymupdf\n"
            "def render():\n"
            "    doc = pymupdf.open()\n"
            "    return doc.new_page(width=100.0, height=200.0)\n"
        )
        assert _classify_source("synthetic.py", src) == ([], [])

    def test_the_non_browser_proof_does_not_leak_to_another_function(self) -> None:
        """The proof is per function: the same name bound to a Browser elsewhere, or a
        different receiver in the same function, is still an unwrapped creator."""
        src = (
            "import pymupdf\n"
            "def render():\n"
            "    doc = pymupdf.open()\n"
            "    doc.new_page(width=1.0, height=1.0)\n"
            "    return browser.new_page(viewport=None)\n"
            "async def leak(doc):\n"
            "    return await doc.new_page(ignore_https_errors=True)\n"
        )
        _, unwrapped = _classify_source("synthetic.py", src)
        assert unwrapped == ["synthetic.py:5", "synthetic.py:7"]

    def test_only_the_policy_module_sets_the_bypass_option(self) -> None:
        """The Playwright option itself may be written in exactly one production module.
        Anything else means a creator is making its own TLS decision again.

        Matched as the option/kwarg form (``ignore_https_errors=`` or the quoted key), not
        as a bare substring: the config home legitimately contains the ACCESSOR name
        ``get_browser_ignore_https_errors``, which is an input to the policy, not a
        decision. That distinction is exactly what the sibling test below enforces."""
        option = re.compile(r"""(?:\bignore_https_errors\s*=|["']ignore_https_errors["'])""")
        offenders = []
        for rel, text in _production_sources():
            # Ignore the accessor's own name so only real option writes are reported.
            if option.search(text.replace("get_browser_ignore_https_errors", "")):
                offenders.append(rel)
        assert offenders == []

    def test_no_production_module_disables_validation_with_a_launch_flag(self) -> None:
        """The policy is a CONTEXT option; a Chromium launch switch would bypass it. The
        in-process fallback forwards ``launch_args``, so this surface is reachable."""
        offenders = [
            f"{rel}:{flag}"
            for rel, text in _production_sources()
            for flag in _FORBIDDEN_LAUNCH_FLAGS
            if flag in text
        ]
        assert offenders == []

    def test_no_production_module_disables_validation_outside_the_browser(self) -> None:
        """``httpx``/``requests``/``ssl``/Node escape hatches: a portal reached over one of
        these would never touch the browser policy, so the refusal must hold there too."""
        offenders = [
            f"{rel}:{pattern.pattern}"
            for rel, text in _production_sources()
            for pattern in _FORBIDDEN_TLS_PRIMITIVES
            if pattern.search(text)
        ]
        assert offenders == []

    def test_the_bi_client_creator_is_routed_through_the_policy(self) -> None:
        """Pinned by name: before 4A this creator built a context with NO policy, so it
        kept full validation on CI while every sibling had the gated bypass. A regression
        here is the exact defect 4A closed."""
        src = (_REPO_ROOT / "services/domain/tax_reconciliation/bi_client.py").read_text(
            encoding="utf-8"
        )
        assert "new_context(**apply_tls_opts())" in src

    def test_no_production_module_reads_the_bridge_flag_directly(self) -> None:
        """The flag is an input to the POLICY, not to a call site: a creator that read it
        itself could apply the bypass without the environment gate."""
        offenders = [
            rel
            for rel, text in _production_sources()
            if rel not in ("services/api/config_infra.py", "services/api/config.py")
            and "get_browser_ignore_https_errors" in text
        ]
        assert offenders == []

    def test_no_production_module_obtains_a_creator_via_dynamic_getattr(self) -> None:
        """TD-0114a: the inventory above matches STATIC ``.new_context`` /
        ``.launch_persistent_context`` / ``Browser.new_page`` attribute calls. A dynamic
        ``getattr(browser, "new_context")(**kw)`` obtains the SAME creator while slipping
        past that walker (the call's ``func`` is a ``getattr`` call, not an ``Attribute``),
        reintroducing an un-policed context. No production caller needs the dynamic form, so
        forbid it outright — that keeps the static inventory sufficient."""
        offenders: list[str] = []
        for rel, src in _production_sources():
            offenders.extend(_dynamic_creator_getattrs(rel, src))
        assert offenders == [], offenders

    def test_the_dynamic_getattr_guard_is_not_vacuous(self) -> None:
        """Anti-vacuity, sharing the SAME matcher as the guard above: prove it fires on a
        real dynamic-getattr creator, so a broken matcher cannot leave the zero-offenders
        assertion passing trivially."""
        hits = _dynamic_creator_getattrs(
            "synthetic.py", 'async def f(b, kw): return await getattr(b, "new_context")(**kw)\n'
        )
        assert len(hits) == 1 and "new_context" in hits[0]
        # A getattr of an unrelated attribute must NOT be reported.
        assert _dynamic_creator_getattrs("synthetic.py", 'x = getattr(b, "title")\n') == []
