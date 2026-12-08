"""config-sot P5 — single-config-home guard + infra accessor behavior.

Covers the BACKEND config-cleanup half of P5 (program spec
docs/specs/config-sot-migration-program.html §2 B7, §4 P5):

  * GUARD: no raw ``os.environ`` / ``os.getenv`` survives in production code
    under ``services/`` except inside the config home (``config*.py``) and a
    small, justified allowlist. This enforces the single-config-home rule.
  * BEHAVIOR PARITY: every new infra accessor reads its env var DYNAMICALLY
    (a ``monkeypatch.setenv`` is picked up at call time) and returns the
    documented default when unset — so existing env-override / monkeypatch
    tests keep working unchanged.
  * SPLIT INTEGRITY: config.py stays the single import surface — every name
    moved to ``config_infra`` / ``config_flags`` is still importable from
    ``services.api.config``.
"""
from __future__ import annotations

import ast
import re
from pathlib import Path

import pytest

from services.api import config


# ── Repo layout ──────────────────────────────────────────────────────────────
_REPO_ROOT = Path(__file__).resolve().parents[2]
_SERVICES = _REPO_ROOT / "services"

# Files/dirs exempt from the single-config-home guard, each with a justification.
#
#   - services/api/config*.py        — the config home itself (owns the reads).
#   - services/tests/**              — tests legitimately set/read env.
#   - services/sdk/**                — the domain-pack SDK CLI must stay
#                                      dependency-free of the API config module.
#   - services/runtime/perf/benchmark_harness.py
#                                    — a pytest-benchmark wrapper that TEMPORARILY
#                                      writes AGENTOS_DF_BACKEND to drive
#                                      get_df_backend() under each backend, then
#                                      restores it. Test/dev harness env mutation,
#                                      not a production config read.
#   - services/runtime/ai/eval/kb_release_check.py
#                                    — ops CLI (runbook Phase 9–10): reads
#                                      KB_CHECK_PASSWORD once in main() so the login
#                                      credential never travels on argv (`ps`-readable),
#                                      injected into a pure resolve_password(..., env).
#                                      Not served by the API — routing it through app
#                                      Settings would add a dev-tool secret to the
#                                      production config surface. Mirrors the entry in
#                                      services/tests/test_sot_guard.py.
_ALLOWLIST_SUBSTRINGS = (
    "/services/api/config.py",
    "/services/api/config_infra.py",
    # MR!394 Package 4P carved these two out of config_infra VERBATIM so the
    # TLS/browser config owner fits the 500-LOC gate; both are config home.
    "/services/api/config_llm.py",
    "/services/api/config_integrations.py",
    "/services/api/config_flags.py",
    # Carved out of config.py the same way: it owns the env reads for the live
    # integration flags, the analyzer mode, and the Postgres session timeouts. Already
    # registered in ``scripts/lint-guardrails.sh`` (``is_config_file``); the omission
    # HERE made this scan report the config home itself.
    "/services/api/config_flags_extra.py",
    "/services/api/config_tunables.py",
    # Carved out of config_tunables VERBATIM (merge of origin/ci, size budget): map
    # fan-out bounds + artifact retention seeds — config home, in ``is_config_file`` too.
    "/services/api/config_run_limits.py",
    # TD-0114 [P3] carved the pydantic-missing ``_Fallback`` out of config.py VERBATIM
    # so that app-wide module fits the 500-LOC gate; it is the config home (it owns the
    # os.environ reads that mirror every Settings field on the fallback path).
    "/services/api/config_fallback.py",
    "/services/tests/",
    "/services/sdk/",
    "/services/runtime/perf/benchmark_harness.py",
    "/services/runtime/ai/eval/kb_release_check.py",
    # kb-v2-port T-18 (v2 a51e47ba delta): the golden runner is the SAME class and the
    # same ONE rule (R-11) — KB_CHECK_PASSWORD read once in main() and injected into the
    # pure ``kb_eval_auth.resolve_password(..., env)``; otherwise the password goes on argv.
    "/services/runtime/ai/eval/kb_golden_run.py",
    # ETL v2→v3 (T-33) config home: owns the SOURCE-side reads (v2 DSN + v2 object
    # store credentials). A one-off migration job's secrets must not be added to the
    # serving platform's Settings surface. Mirrors services/tests/test_sot_guard.py.
    "/services/runtime/etl_v2/config.py",
    # Device layer (v3-device-execution) config home: owns the Edge signing key / kid /
    # gateway URL reads, fail-loud with no default (rules §6.3). Already a config file
    # for ``scripts/lint-guardrails.sh`` (``*config.py``) — same class of slip as above.
    "/services/runtime/devices/config.py",
    # Intent golden eval CLIs (T-15) — endpoint/model/api-key/test-DSN read once in
    # main() so a run can target an arbitrary endpoint. Same class as kb_release_check.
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

# Matches a real attribute access on the ``os`` module env API, e.g.
# ``os.environ`` / ``os.getenv`` / ``os.environ.get`` — but NOT the substring
# inside a comment/docstring (we strip those via AST below).
_OS_ENV_RE = re.compile(r"\bos\s*\.\s*(environ|getenv)\b")


def _is_allowlisted(path: Path) -> bool:
    p = path.as_posix()
    return any(sub in p for sub in _ALLOWLIST_SUBSTRINGS)


def _code_without_strings_and_comments(source: str) -> str:
    """Return source with string literals + docstrings blanked out so the guard
    regex only sees executable code (a module docstring may legitimately mention
    ``os.environ`` in prose)."""
    try:
        tree = ast.parse(source)
    except SyntaxError:
        # If a file does not parse on this interpreter, fall back to raw text;
        # the guard then errs on the side of flagging (never hides a real read).
        return source

    # Collect (lineno, col, end_lineno, end_col) spans of every string literal.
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
    # Strip line comments too (regex can't see code-vs-comment otherwise).
    return re.sub(r"#.*", "", blanked)


def test_no_raw_os_environ_outside_config_home():
    """No production module under services/ reads os.environ/os.getenv directly;
    every such read goes through a config.py accessor (single-config-home)."""
    offenders: list[str] = []
    for py in _SERVICES.rglob("*.py"):
        if _is_allowlisted(py):
            continue
        if "__pycache__" in py.as_posix():
            continue
        source = py.read_text(encoding="utf-8", errors="replace")
        if "os.environ" not in source and "os.getenv" not in source:
            continue
        code = _code_without_strings_and_comments(source)
        for i, line in enumerate(code.splitlines(), start=1):
            if _OS_ENV_RE.search(line):
                offenders.append(f"{py.relative_to(_REPO_ROOT)}:{i}: {line.strip()}")

    assert not offenders, (
        "Raw os.environ/os.getenv read found outside the config home "
        "(route it through a services.api.config accessor, or add to the "
        "documented allowlist):\n  " + "\n  ".join(offenders)
    )


# ── Infra accessor behavior parity ───────────────────────────────────────────

# (accessor name, env var, sample override value, expected-default-when-unset)
_INFRA_STR_ACCESSORS = [
    ("get_temporal_host", "AGENTOS_TEMPORAL_HOST", "temporal:7233", None),
    ("get_temporal_namespace", "AGENTOS_TEMPORAL_NAMESPACE", "tax-ns", "default"),
    ("get_keycloak_internal_url", "AGENTOS_KEYCLOAK_INTERNAL_URL", "http://kc:8080", ""),
    ("get_api_base", "AGENTOS_API_BASE", "http://api:9000", "http://localhost:8000"),
    (
        "get_api_internal_url",
        "AGENTOS_API_INTERNAL_URL",
        "http://api.internal:8000",
        "http://agentos-api.ho-agentos.svc.cluster.local:8000",
    ),
    ("get_otel_endpoint", "OTEL_EXPORTER_OTLP_ENDPOINT", "http://otel:4317", ""),
    ("get_otel_service_name", "OTEL_SERVICE_NAME", "svc-x", "ho-agentos-api"),
    ("get_browser_worker_token", "BROWSER_WORKER_INTERNAL_TOKEN", "tok-123", ""),
    ("get_s3_endpoint", "AGENTOS_S3_ENDPOINT", "http://minio:9000", None),
    ("get_s3_bucket", "AGENTOS_S3_BUCKET", "my-bucket", "agentos-artifacts"),
    ("get_s3_bucket_if_set", "AGENTOS_S3_BUCKET", "my-bucket", None),
    ("get_browser_proxy", "BROWSER_PROXY", "http://proxy:3128", None),
    ("get_vault_key", "AGENTOPS_VAULT_KEY", "k" * 44, None),
    ("get_df_backend", "AGENTOS_DF_BACKEND", "polars", "pandas"),
    ("get_bi_base_url", "AGENTOS_BI_BASE_URL", "https://bi.x", "https://bi.fptshop.com.vn"),
    ("get_bi_report_path", "AGENTOS_BI_REPORT_PATH", "/x.aspx", "/MIS/FAF/FAF001.aspx"),
    ("get_einvoice_portal_origin", "AGENTOS_EINVOICE_PORTAL_ORIGIN", "https://e.x", "https://einvoice-app.frt.vn"),
]


@pytest.mark.parametrize("name,env,override,default", _INFRA_STR_ACCESSORS)
def test_infra_accessor_dynamic_and_default(monkeypatch, name, env, override, default):
    accessor = getattr(config, name)
    # Default when unset.
    monkeypatch.delenv(env, raising=False)
    assert accessor() == default
    # Picks up a monkeypatch.setenv at CALL time (not frozen at import).
    monkeypatch.setenv(env, override)
    assert accessor() == override


def test_browser_mode_lowercases(monkeypatch):
    monkeypatch.delenv("AGENTOS_BROWSER_MODE", raising=False)
    assert config.get_browser_mode() == "mock"
    monkeypatch.setenv("AGENTOS_BROWSER_MODE", "LIVE")
    assert config.get_browser_mode() == "live"


def test_cors_allowed_origins_parses_and_strips(monkeypatch):
    monkeypatch.delenv("AGENTOS_CORS_ALLOWED_ORIGINS", raising=False)
    assert config.get_cors_allowed_origins() == [
        "http://localhost:3000",
        "http://localhost:5173",
    ]
    monkeypatch.setenv("AGENTOS_CORS_ALLOWED_ORIGINS", " https://a.test , ,https://b.test ")
    assert config.get_cors_allowed_origins() == ["https://a.test", "https://b.test"]


def test_df_dual_write_flag(monkeypatch):
    monkeypatch.delenv("AGENTOS_DF_DUAL_WRITE", raising=False)
    assert config.get_df_dual_write() is False
    monkeypatch.setenv("AGENTOS_DF_DUAL_WRITE", "1")
    assert config.get_df_dual_write() is True
    monkeypatch.setenv("AGENTOS_DF_DUAL_WRITE", "0")
    assert config.get_df_dual_write() is False


def test_bi_export_timeout_ms_is_int(monkeypatch):
    monkeypatch.delenv("AGENTOS_BI_EXPORT_TIMEOUT_MS", raising=False)
    assert config.get_bi_export_timeout_ms() == 3600000
    monkeypatch.setenv("AGENTOS_BI_EXPORT_TIMEOUT_MS", "120000")
    assert config.get_bi_export_timeout_ms() == 120000


def test_keycloak_client_secret_is_chain_scoped(monkeypatch):
    monkeypatch.delenv("AGENTOS_KEYCLOAK_CLIENT_SECRET_FPTSHOP", raising=False)
    assert config.get_keycloak_client_secret("fptshop") == ""
    monkeypatch.setenv("AGENTOS_KEYCLOAK_CLIENT_SECRET_FPTSHOP", "s3cr3t")
    assert config.get_keycloak_client_secret("fptshop") == "s3cr3t"
    # Different chain → different (unset) var.
    assert config.get_keycloak_client_secret("longchau") == ""


def test_cqt_base_url_caller_default_preserved(monkeypatch):
    monkeypatch.delenv("AGENTOS_CQT_BASE_URL", raising=False)
    # cqt_client default (no trailing slash) vs chain default (trailing slash):
    assert config.get_cqt_base_url() == "https://hoadondientu.gdt.gov.vn"
    assert (
        config.get_cqt_base_url(default="https://hoadondientu.gdt.gov.vn/")
        == "https://hoadondientu.gdt.gov.vn/"
    )


def test_llm_model_routing_default_and_override(monkeypatch):
    monkeypatch.delenv("LLM_MODEL_LIGHT", raising=False)
    assert config.get_llm_model("light") == "claude-haiku-4-5-20251001"
    assert config.get_llm_model("standard") == "claude-sonnet-4-6"
    assert config.get_llm_model("heavy") == "claude-opus-4-7"
    monkeypatch.setenv("LLM_MODEL_LIGHT", "claude-custom")
    assert config.get_llm_model("light") == "claude-custom"


# ── Split integrity: single import surface ───────────────────────────────────
_REEXPORTED_NAMES = [
    # config_infra
    "get_temporal_host", "get_temporal_namespace", "get_keycloak_internal_url",
    "get_keycloak_client_secret", "get_cors_allowed_origins", "get_api_base",
    "get_api_internal_url", "get_otel_endpoint", "get_otel_service_name",
    "get_browser_mode", "get_browser_proxy", "get_browser_worker_token",
    "get_s3_endpoint", "get_s3_bucket", "get_s3_bucket_if_set", "get_vault_key",
    "get_df_backend", "get_df_dual_write", "get_llm_model", "get_bi_base_url",
    "get_bi_report_path", "get_bi_export_timeout_ms", "get_fptshop_bi_url",
    "get_longchau_bi_url", "get_cqt_base_url", "get_einvoice_portal_origin",
    # config_flags (split out of config.py in P5)
    "ff_rerun_skill_enabled", "frtai_resubmit_live", "redaction_enabled",
    "redaction_strict", "ai_synthetic_only", "fptchat_enabled",
    "get_memory_runtime_enabled", "strict_output_schema", "get_vector_backend",
    "get_store_tiering_enabled", "get_embedding_backend",
    # core accessors that stayed in config.py
    "get_db_url", "settings",
]


@pytest.mark.parametrize("name", _REEXPORTED_NAMES)
def test_config_single_import_surface(name):
    assert hasattr(config, name), f"services.api.config must re-export {name}"


def test_db_url_dynamic(monkeypatch):
    monkeypatch.setenv("AGENTOS_DB_URL", "postgresql://u:p@h:5432/d")
    assert config.get_db_url() == "postgresql://u:p@h:5432/d"
