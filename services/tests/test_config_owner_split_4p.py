"""Config-owner split characterization — MR !394 Package 4P.

Package 4P carved ``config_llm`` (LLM/model routing + image ingestion) and
``config_integrations`` (tax-domain endpoints + per-tenant integration URLs) VERBATIM
out of ``services.api.config_infra`` so the TLS/browser config owner fits the mandatory
500-LOC gate *before* Package 4A adds the shared TLS context policy.

Nothing about behaviour may change. This suite is the contract for that claim and pins
four things a split can silently break:

1. **Public surface** — every name the pre-split module exported still resolves from
   ``services.api.config_infra`` AND from ``services.api.config``, and both paths hand
   back the SAME object (sixteen modules/tests import from the former; the latter is the
   documented single config surface).
2. **Size gate** — the owner and both carved modules stay under 500 lines, with real
   headroom left in the owner for 4A.
3. **Getter/environment behaviour** — the default when unset, the value when set, and
   the exact truthiness rule per getter, read at CALL time (never frozen at import —
   including in an argument default, a decorator or a class body — and never memoised).
   The TLS flag's rule is pinned literally, including the values that DO NOT enable it
   and the looser rule it must NOT be unified with.
4. **Config-home registration** — the three allowlists that permit ``os.environ`` reads
   (the pre-commit guardrail plus the two SoT guard tests) must name the new modules,
   otherwise the split silently moves env reads outside the config home. Registration is
   checked textually AND behaviourally: the shell guardrail is executed, because it
   carried a second allowlist that the textual check could not see.
"""
from __future__ import annotations

import ast
import inspect
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from services.api import config, config_infra, config_integrations, config_llm
from services.tests._reexport_guard import (
    ReexportOwner,
    wrong_owner_monkeypatch_offenders,
)

_REPO_ROOT = Path(__file__).resolve().parents[2]
_API = _REPO_ROOT / "services" / "api"

# The complete public inventory of the PRE-SPLIT module (transcribed from
# HEAD:services/api/config_infra.py at the time of the split). A name that disappears
# from either import path breaks a caller, so the list is literal, not derived.
_PRE_SPLIT_PUBLIC = (
    "get_temporal_host",
    "get_temporal_namespace",
    "get_signal_reconciler_interval_seconds",
    "get_require_temporal",
    "get_keycloak_internal_url",
    "get_keycloak_client_secret",
    "get_keycloak_admin_client_secret",
    "get_cors_allowed_origins",
    "get_api_base",
    "get_api_internal_url",
    "get_otel_endpoint",
    "get_otel_service_name",
    "get_browser_mode",
    "get_browser_proxy",
    "get_browser_worker_token",
    "get_browser_ignore_https_errors",
    "get_s3_endpoint",
    "get_s3_bucket",
    "get_s3_bucket_if_set",
    "get_vault_key",
    "get_df_backend",
    "get_df_dual_write",
    "get_llm_tier_config",
    "get_scoring_max_images",
    "get_scoring_vision_enabled",
    "get_image_max_bytes",
    "get_image_fetch_timeout_s",
    "get_image_host_allowlist",
    "get_llm_model",
    "get_bi_base_url",
    "get_bi_report_path",
    "get_bi_export_timeout_ms",
    "get_fptshop_bi_url",
    "get_longchau_bi_url",
    "get_cqt_base_url",
    "get_einvoice_portal_origin",
    "get_bi_url_for_tenant",
    "get_fptshop_bi_url_for_tenant",
    "get_longchau_bi_url_for_tenant",
    "get_cqt_base_url_for_tenant",
    "get_einvoice_portal_origin_for_tenant",
)

# Owner file -> its hard budget. The owner keeps headroom because 4A adds policy to it.
_SIZE_BUDGET = {
    "config_infra.py": 500,
    "config_llm.py": 500,
    "config_integrations.py": 500,
}

_CONFIG_HOME_ALLOWLISTS = (
    _REPO_ROOT / "scripts" / "lint-guardrails.sh",
    _REPO_ROOT / "services" / "tests" / "test_sot_guard.py",
    _REPO_ROOT / "services" / "tests" / "test_config_sot_p5_clean.py",
)

_ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")


class TestPublicSurface:
    @pytest.mark.parametrize("name", _PRE_SPLIT_PUBLIC)
    def test_pre_split_name_resolves_from_the_owner(self, name: str) -> None:
        """Sixteen modules/tests import these from ``config_infra``; the split re-exports."""
        assert hasattr(config_infra, name), f"{name} no longer resolves from config_infra"

    @pytest.mark.parametrize("name", _PRE_SPLIT_PUBLIC)
    def test_pre_split_name_resolves_from_the_single_config_surface(self, name: str) -> None:
        assert hasattr(config, name), f"{name} no longer resolves from services.api.config"

    @pytest.mark.parametrize("name", _PRE_SPLIT_PUBLIC)
    def test_both_paths_hand_back_the_same_object(self, name: str) -> None:
        """Identity, not just presence: a copy would make ``monkeypatch.setattr`` on one
        path invisible to callers that imported the other."""
        assert getattr(config_infra, name) is getattr(config, name)

    def test_every_carved_name_is_re_exported_by_the_owner(self) -> None:
        carved: list[str] = []
        missing: list[str] = []
        for mod in (config_llm, config_integrations):
            for name, obj in vars(mod).items():
                if name.startswith("_") or not inspect.isfunction(obj):
                    continue
                if obj.__module__ != mod.__name__:  # only what this module defines
                    continue
                carved.append(name)
                if getattr(config_infra, name, None) is not obj:
                    missing.append(f"{mod.__name__}.{name}")
        assert carved, "no carved public getters found — the split lost its content"
        assert missing == [], f"carved names not re-exported by the owner: {sorted(missing)}"

    def test_the_owner_still_owns_the_browser_tls_getters(self) -> None:
        """4A attaches its policy to the owner, so these must NOT have been carved out."""
        for name in (
            "get_browser_ignore_https_errors",
            "get_browser_mode",
            "get_browser_proxy",
            "get_browser_worker_token",
        ):
            assert getattr(config_infra, name).__module__ == "services.api.config_infra"

    def test_tests_never_monkeypatch_a_carved_getter_through_the_facade(self) -> None:
        """A re-export is an import surface, not a monkeypatch owner (TD-0109).

        Delegates to the shared, source-discovered guard so the SAME rule protects the
        timestamp SoT (``services.time_utils``) and any future re-export facade — no
        second, per-case copy of the AST scan.
        """
        owners = [
            ReexportOwner(
                owner_dotted=module.__name__,
                public_names=frozenset(
                    name
                    for name, obj in vars(module).items()
                    if not name.startswith("_")
                    and inspect.isfunction(obj)
                    and obj.__module__ == module.__name__
                ),
                guidance=(
                    f"patch {module.__name__} (the defining module), "
                    "not the services.api.config_infra re-export"
                ),
            )
            for module in (config_llm, config_integrations)
        ]
        offenders = wrong_owner_monkeypatch_offenders(
            owners, test_root=_REPO_ROOT / "services" / "tests", repo_root=_REPO_ROOT
        )
        assert offenders == [], "wrong monkeypatch owner for config re-export:\n" + "\n".join(offenders)


class TestSizeGate:
    @pytest.mark.parametrize("filename,budget", sorted(_SIZE_BUDGET.items()))
    def test_file_is_within_its_budget(self, filename: str, budget: int) -> None:
        n = len((_API / filename).read_text(encoding="utf-8").splitlines())
        assert n <= budget, f"{filename} is {n} lines, over the {budget} gate"

    def test_the_owner_keeps_headroom_for_package_4a(self) -> None:
        """4A adds the shared TLS context policy to this owner; a split that lands at 499
        would push the next stage straight back over the gate."""
        n = len((_API / "config_infra.py").read_text(encoding="utf-8").splitlines())
        assert n <= 400, f"config_infra.py is {n} lines — too little headroom for 4A"


class TestGetterEnvironmentBehaviour:
    """Spot-checks ACROSS the split seam: the TLS flag's exact truthiness rule (the
    getter Package 4A will build its policy on), plus one carved getter from each new
    module read through the OWNER, to prove a re-exported accessor still resolves the
    environment at call time. Whole-inventory default/override parity for the other
    accessors is owned by ``test_config_sot_p5_clean.py``; this suite does not
    duplicate it."""

    def test_tls_bypass_flag_defaults_to_off_when_unset(self, monkeypatch) -> None:
        monkeypatch.delenv("AGENTOPS_BROWSER_IGNORE_HTTPS_ERRORS", raising=False)
        assert config_infra.get_browser_ignore_https_errors() is False

    @pytest.mark.parametrize("raw", ["true", "TRUE", " true ", "True", "\ttrue\n"])
    def test_tls_bypass_flag_is_enabled_only_by_true_case_and_space_insensitive(
        self, monkeypatch, raw: str
    ) -> None:
        monkeypatch.setenv("AGENTOPS_BROWSER_IGNORE_HTTPS_ERRORS", raw)
        assert config_infra.get_browser_ignore_https_errors() is True

    @pytest.mark.parametrize("raw", ["1", "yes", "on", "y", "TRUE!", "false", "", "   ", "0"])
    def test_tls_bypass_flag_stays_off_for_every_other_value(self, monkeypatch, raw: str) -> None:
        """Pinned deliberately: the rule is ``strip().lower() == "true"``, so the usual
        truthy spellings do NOT enable a certificate bypass. 4A must not widen this."""
        monkeypatch.setenv("AGENTOPS_BROWSER_IGNORE_HTTPS_ERRORS", raw)
        assert config_infra.get_browser_ignore_https_errors() is False

    @pytest.mark.parametrize("raw", ["1", "yes", "on"])
    def test_the_tls_rule_is_deliberately_stricter_than_the_other_bool_flag(
        self, monkeypatch, raw: str
    ) -> None:
        """The asymmetry is the safety property, not an accident: the SAME spelling that
        switches on ``AGENTOPS_REQUIRE_TEMPORAL`` (``1/true/yes/on``) must NOT switch off
        certificate validation. 4A adds a policy layer over the TLS flag and must keep
        the two parsers apart rather than unifying them on the looser rule."""
        monkeypatch.setenv("AGENTOPS_REQUIRE_TEMPORAL", raw)
        monkeypatch.setenv("AGENTOPS_BROWSER_IGNORE_HTTPS_ERRORS", raw)
        assert config_infra.get_require_temporal() is True
        assert config_infra.get_browser_ignore_https_errors() is False

    def test_a_carved_llm_getter_reads_the_environment_at_call_time(self, monkeypatch) -> None:
        monkeypatch.delenv("AGENTOPS_SCORING_MAX_IMAGES", raising=False)
        before = config_infra.get_scoring_max_images()
        monkeypatch.setenv("AGENTOPS_SCORING_MAX_IMAGES", str(before + 3))
        assert config_infra.get_scoring_max_images() == before + 3

    def test_a_carved_integration_getter_reads_the_environment_at_call_time(
        self, monkeypatch
    ) -> None:
        monkeypatch.delenv("AGENTOPS_BI_BASE_URL", raising=False)
        default = config_infra.get_bi_base_url()
        assert default.startswith("https://")
        monkeypatch.setenv("AGENTOPS_BI_BASE_URL", "https://bi.example.test")
        assert config_infra.get_bi_base_url() == "https://bi.example.test"
        assert config.get_bi_base_url() == "https://bi.example.test"

    def test_the_carved_host_allowlist_still_splits_and_normalises(self, monkeypatch) -> None:
        monkeypatch.setenv("AGENTOPS_IMAGE_HOST_ALLOWLIST", " A.Example.TEST , ,b.example.test ")
        assert config_infra.get_image_host_allowlist() == ["a.example.test", "b.example.test"]

    def test_a_blank_allowlist_falls_back_to_the_default(self, monkeypatch) -> None:
        monkeypatch.setenv("AGENTOPS_IMAGE_HOST_ALLOWLIST", "   ")
        assert config_infra.get_image_host_allowlist() == [".fptcloud.com"]


def _os_env_binding_names(tree: ast.AST) -> set[str]:
    """Names bound directly off ``os`` by a ``from os import environ, getenv`` —
    a module-level ``environ.get(...)`` through such a binding is still an
    import-time environment read, but it carries no ``os.`` attribute node."""
    bound: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module == "os":
            for alias in node.names:
                if alias.name in {"environ", "getenv"}:
                    bound.add(alias.asname or alias.name)
    return bound


def _has_postponed_annotations(tree: ast.Module) -> bool:
    """True when the module carries ``from __future__ import annotations``, i.e. every
    annotation is a string at runtime and is therefore NOT evaluated at import."""
    return any(
        isinstance(node, ast.ImportFrom)
        and node.module == "__future__"
        and any(a.name == "annotations" for a in node.names)
        for node in tree.body
    )


def _import_time_expressions(body: list[ast.stmt], annotations_evaluated: bool):
    """Yield the nodes in ``body`` that are EVALUATED AT IMPORT.

    A function's *body* runs at call time (fine), but its **decorators** and its
    **argument defaults** are evaluated when the ``def`` statement executes — so a
    ``def get_x(default=<an env read>)`` freezes the value at import. A class body
    executes at import too. The first version of this guard skipped every
    ``FunctionDef``/``ClassDef`` node wholesale and therefore caught none of those.

    Annotations only count when the module lacks ``from __future__ import
    annotations`` (otherwise they are strings and never evaluated).
    """
    for node in body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            yield from node.decorator_list
            args = node.args
            yield from args.defaults
            yield from (d for d in args.kw_defaults if d is not None)
            if annotations_evaluated:
                for arg in (*args.posonlyargs, *args.args, *args.kwonlyargs):
                    if arg.annotation is not None:
                        yield arg.annotation
        elif isinstance(node, ast.ClassDef):
            yield from node.decorator_list
            yield from _import_time_expressions(node.body, annotations_evaluated)
        else:
            yield node


def _import_time_env_reads(tree: ast.Module) -> list[int]:
    """Line numbers of every environment read evaluated at import time."""
    bound = _os_env_binding_names(tree)
    offenders: list[int] = []
    for node in _import_time_expressions(tree.body, not _has_postponed_annotations(tree)):
        for sub in ast.walk(node):
            if (
                isinstance(sub, ast.Attribute)
                and sub.attr in {"environ", "getenv"}
                and isinstance(sub.value, ast.Name)
                and sub.value.id == "os"
            ):
                offenders.append(sub.lineno)
            elif isinstance(sub, ast.Name) and sub.id in bound:
                offenders.append(sub.lineno)
    return sorted(set(offenders))


# Five shapes that ARE import-time environment reads. The guard above must flag
# every one; the original guard flagged none of them, which is why this sample is
# pinned here (a guard nobody can fail is not a guard).
_IMPORT_TIME_LEAK_SAMPLE = '''
import os
from os import environ, getenv

def get_a(default: str = os.environ.get("A", "frozen")) -> str:  # guardrail-ignore
    return default

def _deco(v):
    return lambda f: f

@_deco(os.environ.get("B", "frozen"))  # guardrail-ignore
def get_b() -> str:
    return "b"

class Frozen:
    VALUE = os.environ.get("C", "frozen")  # guardrail-ignore

D = environ.get("D", "frozen")
E = getenv("E", "frozen")
'''


class TestImportTimeBehaviour:
    def test_the_import_time_guard_catches_every_known_leak_shape(self) -> None:
        """Non-vacuity: prove the detector below is not blind before trusting it."""
        found = _import_time_env_reads(ast.parse(_IMPORT_TIME_LEAK_SAMPLE))
        # default arg, decorator, class body, `from os import environ`, `… getenv`
        assert len(found) == 5, f"guard is blind to some leak shapes; found {found}"

    def test_the_import_time_guard_accepts_a_call_time_read(self) -> None:
        """…and that it does NOT flag the legitimate shape every accessor uses."""
        tree = ast.parse(
            'import os\n\n\ndef get_x(default: str = "d") -> str:\n'
            '    return os.environ.get("X", default)  # guardrail-ignore\n'
        )
        assert _import_time_env_reads(tree) == []

    @pytest.mark.parametrize("module", ["config_infra", "config_llm", "config_integrations"])
    def test_no_environment_read_happens_at_module_level(self, module: str) -> None:
        """Every accessor must read at CALL time. A module-level read — including one
        hidden in an argument default, a decorator or a class body — would freeze a
        value at import and silently ignore a deploy or a ``monkeypatch.setenv``."""
        tree = ast.parse((_API / f"{module}.py").read_text(encoding="utf-8"))
        offenders = _import_time_env_reads(tree)
        assert offenders == [], f"{module}.py reads the environment at import: lines {offenders}"

    @pytest.mark.parametrize("module", ["config_infra", "config_llm", "config_integrations"])
    def test_no_accessor_is_memoised(self, module: str) -> None:
        """No new module-level cache: a memoised accessor would freeze the first value
        it ever returned for the whole process, defeating the call-time contract."""
        tree = ast.parse((_API / f"{module}.py").read_text(encoding="utf-8"))
        cached = [
            f"{node.name} @{ast.unparse(dec)}"
            for node in tree.body
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
            for dec in node.decorator_list
            if "cache" in ast.unparse(dec) or "memo" in ast.unparse(dec)
        ]
        assert cached == [], f"{module}.py memoises an accessor: {cached}"

    @pytest.mark.parametrize("module", ["config_llm", "config_integrations"])
    def test_a_carved_module_does_not_import_the_owner(self, module: str) -> None:
        """No import cycle back through the owner — checked over the WHOLE module by
        AST (a text probe over the region between the first two docstrings would miss
        a bottom-of-file import, which is exactly the style the owner itself uses for
        its re-exports)."""
        tree = ast.parse((_API / f"{module}.py").read_text(encoding="utf-8"))
        offenders: list[str] = []
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                offenders += [a.name for a in node.names if "config_infra" in a.name]
            elif isinstance(node, ast.ImportFrom) and "config_infra" in (node.module or ""):
                offenders.append(node.module or "")
        assert offenders == [], f"{module}.py imports the owner — that would be a cycle"

    @pytest.mark.parametrize("module", ["config_llm", "config_integrations"])
    def test_a_carved_module_loads_without_the_owner(self, module: str) -> None:
        """Runtime proof of the same property in a FRESH interpreter: importing the
        carved module must not drag ``config_infra`` in. Done in a subprocess because
        this test session has already imported the owner."""
        code = (
            "import sys, importlib;"
            f"importlib.import_module('services.api.{module}');"
            "print('services.api.config_infra' in sys.modules)"
        )
        proc = subprocess.run(
            [sys.executable, "-c", code], cwd=_REPO_ROOT,
            capture_output=True, text=True, timeout=120,
        )
        assert proc.returncode == 0, f"import failed: {proc.stderr[-800:]}"
        assert proc.stdout.strip().endswith("False"), (
            f"importing services.api.{module} also loaded config_infra: {proc.stdout!r}"
        )


class TestConfigHomeRegistration:
    @pytest.mark.parametrize("allowlist", _CONFIG_HOME_ALLOWLISTS, ids=lambda p: p.name)
    @pytest.mark.parametrize("module", ["config_llm.py", "config_integrations.py"])
    def test_the_carved_modules_are_registered_as_config_home(
        self, allowlist: Path, module: str
    ) -> None:
        """These modules read ``os.environ`` by design. If a rename or a cleanup drops
        them from an allowlist, the guardrail starts BLOCKING the config home itself —
        or worse, a reviewer 'fixes' it by moving the reads back out."""
        assert module in allowlist.read_text(encoding="utf-8"), (
            f"{module} is not registered in {allowlist.name}"
        )

    @pytest.mark.skipif(shutil.which("bash") is None, reason="bash unavailable")
    def test_the_shell_guardrail_does_not_report_the_config_home(self) -> None:
        """BEHAVIOURAL, not textual: run the whole-tree guardrail and require that no
        ``env access outside config`` finding names a config-home module.

        The parametrised test above only proves the filename appears SOMEWHERE in
        ``lint-guardrails.sh``. That was satisfied by the ``is_config_file`` allowlist
        (staged/pre-commit mode) while the repo-mode scan still carried a second,
        hand-rolled ``grep -v`` list which had NOT been updated — so CI reported all
        seventeen config-home reads as scattered config. Only running the script
        catches that class of drift.
        """
        proc = subprocess.run(
            ["bash", str(_REPO_ROOT / "scripts" / "lint-guardrails.sh")],
            cwd=_REPO_ROOT, capture_output=True, text=True, timeout=300,
        )
        plain = _ANSI_RE.sub("", proc.stdout)
        home = ("config.py", "config_flags.py", "config_tunables.py",
                "config_infra.py", "config_llm.py", "config_integrations.py")
        leaked = [
            line for line in plain.splitlines()
            if "env access outside config" in line
            and any(f"/services/api/{m}:" in line or line.strip().endswith(m) or f"{m}:" in line
                    for m in home)
        ]
        assert leaked == [], (
            "the guardrail reports the config home as scattered config:\n"
            + "\n".join(leaked[:20])
        )
