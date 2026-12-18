"""KB settings admin (spec kb-v2-port T-16 / R-23).

Each test is red when its piece is reverted:
  * the registry holds every non-secret KB key T-3 declared and NONE of the secrets /
    the L3-gated claim prune;
  * typed validation is strict (bool ≠ int, "5" ≠ 5, range, enum, pattern);
  * runtime resolution is DB override → env seed → code default, a corrupt row is
    never served, and a DB save is visible to the next read without a redeploy;
  * the admin API: default-DENY, unknown key 400, read-only / out-of-range 422,
    audit row per write, cross-field refusal (rerank ON without an endpoint).
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from services.api.app import app, get_store
from services.api.auth import make_dev_token
from services.runtime import kb_settings_store as kbs
from services.runtime.admin_settings import (
    SettingDef, SettingValueError, coerce_setting, parse_setting, serialize_setting,
)
from services.runtime.governance_policy_store import PLATFORM_TENANT
from services.runtime.tenant_config_store import set_value

_ADMIN = "admin.platform"
_NON_ADMIN = "finance.approver"

_EDITABLE = {
    "kb.ingest.max_concurrency", "kb.faq.max_per_section", "kb.faq.near_dup_tau",
    "kb.ocr.enabled", "kb.ocr.dpi", "kb.ocr.max_pages", "kb.ocr.jpeg_quality",
    "kb.rerank.backend", "kb.rerank.model", "kb.rerank.top_k", "kb.rerank.timeout_s",
    "kb.rerank.max_doc_chars", "kb.answer.condition_audit",
    "kb.answer.evidence_gate_decision",
    # kb-faq-admin-restore R-2/R-3/R-5 (admin/DB-only, no env seed)
    "kb.faq.prompt_variant", "kb.faq.reasoning_effort", "kb.faq.max_tokens",
    "kb.faq.context", "kb.faq.answer_min_words", "kb.faq.faq_tier_tenants",
    # R-16 (aspect-driven generation)
    "kb.faq.generation_mode", "kb.faq.aspect_k", "kb.faq.faqs_per_aspect",
    "kb.faq.max_per_section_aspect",
    # kb-learning-loop R-3 / OQ-3 (nightly regression replay cap)
    "kb.regression.max_cases_per_night",
    # ocr-core-quality R-2 (vision budget per image, admin/DB-only)
    "kb.ocr.image_tokens", "kb.ocr.image_tokens_dense", "kb.ocr.dense_min_megapixels",
    "kb.ocr.image_tokens_retry",
    # ocr-core-quality R-10 (tiled read of dense landscape images, admin/DB-only)
    "kb.ocr.tile_layout",
    # ocr-core-quality R-14 (loop stop: tile output cap + server-side repetition stop)
    "kb.ocr.tile_max_tokens", "kb.ocr.repetition_stop_count",
    # ocr-core-quality R-15 (how many tiles of one image are read at the same time)
    "kb.ocr.tile_parallel",
}
_READ_ONLY = {"kb.rerank.base_url", "kb.embedding.backend"}


def _bust() -> None:
    from services.runtime.sot_cache import invalidate
    invalidate("tenant_config")


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    for d in kbs.KB_SETTINGS:
        monkeypatch.delenv(d.env_key, raising=False)
    _bust()
    yield
    _bust()


@pytest.fixture
def client():
    return TestClient(app, raise_server_exceptions=False)


def _hdr(user: str) -> dict:
    return {"Authorization": f"Bearer {make_dev_token(user)}"}


def _row(client, key: str) -> dict:
    rows = client.get("/admin/kb-settings", headers=_hdr(_ADMIN)).json()["settings"]
    return next(r for r in rows if r["key"] == key)


def _audits() -> list[dict]:
    rows = get_store().list_audit(page_size=200)[0]
    return [r for r in rows if r.get("event_type") == "admin.kb_setting.set"]


# ── registry ────────────────────────────────────────────────────────────────

class TestRegistry:
    def test_editable_and_read_only_sets(self):
        assert {d.key for d in kbs.KB_SETTINGS if not d.read_only} == _EDITABLE
        assert {d.key for d in kbs.KB_SETTINGS if d.read_only} == _READ_ONLY

    def test_secrets_and_claim_prune_are_never_registered(self):
        envs = {d.env_key for d in kbs.KB_SETTINGS}
        assert not envs & {"AGENTOS_RERANK_API_KEY", "AGENTOS_KB_CHECK_PASSWORD",
                           "AGENTOS_KB_CLAIM_PRUNE"}

    def test_every_seed_resolves_without_env(self):
        for d in kbs.KB_SETTINGS:
            value = d.seed_resolver()
            if not d.read_only and d.key != "kb.rerank.model":
                # the code default must itself be a valid value of its own definition
                assert coerce_setting(d, value) == value, d.key

    def test_ocr_bounds_match_the_config_ceilings(self):
        from services.api import config_tunables as ct
        dpi = kbs.get_setting_def("kb.ocr.dpi")
        assert (dpi.minimum, dpi.maximum) == (ct.KB_OCR_DPI_MIN, ct.KB_OCR_DPI_MAX)
        assert kbs.get_setting_def("kb.ocr.jpeg_quality").maximum == ct.KB_OCR_JPEG_QUALITY_MAX


# ── typed validation ────────────────────────────────────────────────────────

_INT = SettingDef("x", "X", "int", "g", lambda: 1, minimum=1, maximum=10)
_FLOAT = SettingDef("y", "Y", "float", "g", lambda: 0.5, minimum=0.0, maximum=1.0,
                    min_exclusive=True)
_BOOL = SettingDef("z", "Z", "bool", "g", lambda: True)
_ENUM = SettingDef("e", "E", "enum", "g", lambda: "off", choices=("off", "vllm"))


class TestCoerce:
    @pytest.mark.parametrize("defn,value", [
        (_INT, True), (_INT, "5"), (_INT, 2.5), (_INT, 0), (_INT, 11), (_INT, float("nan")),
        (_FLOAT, 0.0), (_FLOAT, 1.01), (_FLOAT, "0.5"),
        (_BOOL, 1), (_BOOL, "true"), (_ENUM, "mock"), (_ENUM, 1),
    ])
    def test_rejects(self, defn, value):
        with pytest.raises(SettingValueError):
            coerce_setting(defn, value)

    def test_accepts_and_round_trips(self):
        for defn, value in [(_INT, 10), (_INT, 4.0), (_FLOAT, 1), (_BOOL, False),
                            (_ENUM, " vllm ")]:
            canon = coerce_setting(defn, value)
            assert parse_setting(defn, serialize_setting(defn, canon)) == canon

    def test_model_pattern(self):
        model = kbs.get_setting_def("kb.rerank.model")
        assert coerce_setting(model, "BAAI/bge-reranker-v2-m3") == "BAAI/bge-reranker-v2-m3"
        with pytest.raises(SettingValueError):
            coerce_setting(model, "x; rm -rf /")


# ── runtime resolution ──────────────────────────────────────────────────────

class TestEffective:
    def test_code_default_then_env_then_db(self, monkeypatch):
        store = get_store()
        assert kbs.effective("kb.ocr.dpi", store) == 150
        monkeypatch.setenv("AGENTOS_KB_OCR_DPI", "200")
        assert kbs.effective("kb.ocr.dpi", store) == 200
        kbs.set_setting(store, "kb.ocr.dpi", 300)
        assert kbs.effective("kb.ocr.dpi", store) == 300  # live, no redeploy

    def test_api_process_resolves_the_app_store_without_bind(self):
        kbs.set_setting(get_store(), "kb.faq.max_per_section", 7)
        assert kbs.effective("kb.faq.max_per_section") == 7

    def test_corrupt_row_is_never_served(self, client):
        set_value(get_store(), PLATFORM_TENANT, "kb.ocr.dpi", "9999")
        assert kbs.effective("kb.ocr.dpi", get_store()) == 150
        row = _row(client, "kb.ocr.dpi")
        assert (row["source"], row["value"], row["stored_raw"]) == ("invalid", 150, "9999")

    def test_unknown_key_is_a_code_bug(self):
        with pytest.raises(KeyError):
            kbs.effective("kb.nope")


# ── admin API ───────────────────────────────────────────────────────────────

class TestAdminApi:
    def test_default_deny(self, client):
        assert client.get("/admin/kb-settings").status_code in (401, 403)
        assert client.get("/admin/kb-settings", headers=_hdr(_NON_ADMIN)).status_code == 403
        r = client.put("/admin/kb-settings/kb.ocr.dpi", json={"value": 200},
                       headers=_hdr(_NON_ADMIN))
        assert r.status_code == 403

    def test_list_shape_and_sources(self, client, monkeypatch):
        monkeypatch.setenv("AGENTOS_KB_OCR_MAX_PAGES", "40")
        rows = client.get("/admin/kb-settings", headers=_hdr(_ADMIN)).json()["settings"]
        assert {r["key"] for r in rows} == _EDITABLE | _READ_ONLY
        by = {r["key"]: r for r in rows}
        assert (by["kb.ocr.max_pages"]["value"], by["kb.ocr.max_pages"]["source"]) == (40, "env")
        assert by["kb.ocr.dpi"]["source"] == "default"
        assert by["kb.rerank.base_url"]["read_only"] is True
        assert by["kb.rerank.backend"]["choices"] == ["off", "vllm", "tei"]

    def test_put_saves_audits_and_reports_db(self, client):
        r = client.put("/admin/kb-settings/kb.ocr.dpi", json={"value": 200},
                       headers=_hdr(_ADMIN))
        assert r.status_code == 200, r.text
        assert (r.json()["value"], r.json()["source"]) == (200, "db")
        audit = _audits()[0]
        assert audit["payload"]["key"] == "kb.ocr.dpi"
        assert (audit["payload"]["before"], audit["payload"]["after"]) == (150, 200)

    @pytest.mark.parametrize("key,value", [
        ("kb.ocr.dpi", 401), ("kb.ocr.dpi", "200"), ("kb.ocr.enabled", 1),
        ("kb.faq.near_dup_tau", 0), ("kb.rerank.backend", "mock"),
        ("kb.rerank.base_url", "http://evil.example"), ("kb.embedding.backend", "local"),
    ])
    def test_invalid_or_read_only_is_422_and_not_saved(self, client, key, value):
        r = client.put(f"/admin/kb-settings/{key}", json={"value": value},
                       headers=_hdr(_ADMIN))
        assert r.status_code == 422, r.text
        assert _row(client, key)["source"] != "db"
        assert _audits() == []

    def test_unknown_key_is_400(self, client):
        r = client.put("/admin/kb-settings/kb.claim_prune", json={"value": True},
                       headers=_hdr(_ADMIN))
        assert r.status_code == 400
        assert r.json()["code"] == "UNKNOWN_FLAG"

    def test_rerank_on_needs_a_deployed_endpoint(self, client, monkeypatch):
        r = client.put("/admin/kb-settings/kb.rerank.backend", json={"value": "vllm"},
                       headers=_hdr(_ADMIN))
        assert r.status_code == 422
        monkeypatch.setenv("AGENTOS_RERANK_BASE_URL", "http://agentos-vllm-rerank:8000/v1")
        r = client.put("/admin/kb-settings/kb.rerank.backend", json={"value": "vllm"},
                       headers=_hdr(_ADMIN))
        assert r.status_code == 200, r.text
        assert kbs.effective("kb.rerank.backend", get_store()) == "vllm"


class TestEvidenceGateDecisionSwitch:
    """TD-0716: the KB switch for the evidence gate's decision path — default OFF
    (= v2), editable, audited, and independent of the global decision tier."""

    def test_get_lists_it_default_off_even_with_the_global_tier_on(
            self, client, monkeypatch):
        monkeypatch.setenv("LLM_DECISION_ENABLED", "1")
        row = _row(client, "kb.answer.evidence_gate_decision")
        assert (row["kind"], row["group"], row["read_only"]) == ("bool", "answer", False)
        assert (row["value"], row["source"]) == (False, "default")
        assert row["env_key"] == "AGENTOS_KB_EVIDENCE_GATE_DECISION"

    def test_env_seed_only_true_or_1_enables(self, monkeypatch):
        from services.api.config_flags_extra import kb_evidence_gate_decision_enabled
        for raw, want in (("1", True), ("true", True), (" TRUE ", True), ("0", False),
                          ("yes", False), ("", False)):
            monkeypatch.setenv("AGENTOS_KB_EVIDENCE_GATE_DECISION", raw)
            assert kb_evidence_gate_decision_enabled() is want

    def test_put_true_is_audited_and_live(self, client):
        r = client.put("/admin/kb-settings/kb.answer.evidence_gate_decision",
                       json={"value": True}, headers=_hdr(_ADMIN))
        assert r.status_code == 200, r.text
        assert (r.json()["value"], r.json()["source"]) == (True, "db")
        audit = _audits()[0]
        assert audit["payload"]["key"] == "kb.answer.evidence_gate_decision"
        assert (audit["payload"]["before"], audit["payload"]["after"]) == (False, True)
        assert kbs.effective("kb.answer.evidence_gate_decision", get_store()) is True


class TestFaqVariantSettings:
    """kb-faq-admin-restore R-5 / OQ-4: the FAQ variant knobs are data — listed in the
    "Kho văn bản" panel (group ``ingest``), validated, audited, live without a redeploy."""

    _DEFAULTS = {"kb.faq.prompt_variant": "A", "kb.faq.reasoning_effort": "none",
                 "kb.faq.max_tokens": 4096, "kb.faq.context": True,
                 "kb.faq.answer_min_words": 2}

    def test_listed_with_defaults_and_choices(self, client):
        for key, value in self._DEFAULTS.items():
            row = _row(client, key)
            assert (row["group"], row["read_only"]) == ("ingest", False), key
            assert (row["value"], row["source"]) == (value, "default"), key
        assert _row(client, "kb.faq.prompt_variant")["choices"] == ["A", "B"]
        assert _row(client, "kb.faq.reasoning_effort")["choices"] == ["none", "low", "medium"]

    @pytest.mark.parametrize("key,value", [
        ("kb.faq.prompt_variant", "C"), ("kb.faq.reasoning_effort", "high"),
        ("kb.faq.max_tokens", 100), ("kb.faq.max_tokens", "4096"),
        ("kb.faq.context", "on"), ("kb.faq.answer_min_words", 0),
    ])
    def test_invalid_is_422(self, client, key, value):
        r = client.put(f"/admin/kb-settings/{key}", json={"value": value}, headers=_hdr(_ADMIN))
        assert r.status_code == 422, r.text
        assert _audits() == []

    def test_put_variant_is_audited_and_read_by_the_generator(self, client):
        from services.runtime.knowledge import faq_gen_context, faq_gen_prompts

        for key, value in (("kb.faq.prompt_variant", "B"), ("kb.faq.reasoning_effort", "low"),
                           ("kb.faq.max_tokens", 8192), ("kb.faq.context", False)):
            r = client.put(f"/admin/kb-settings/{key}", json={"value": value},
                           headers=_hdr(_ADMIN))
            assert r.status_code == 200, r.text
        assert {a["payload"]["key"] for a in _audits()} >= {
            "kb.faq.prompt_variant", "kb.faq.reasoning_effort", "kb.faq.max_tokens",
            "kb.faq.context"}
        opts = faq_gen_context.derive_options()
        assert opts.system_prompt == faq_gen_prompts.SYSTEM_PROMPT_B
        assert opts.tool is faq_gen_prompts.PROPOSE_TOOL_B
        assert opts.extra_body == {"reasoning_effort": "low"}
        assert (opts.max_tokens, opts.include_context) == (8192, False)


class TestOcrImageBudgetSettings:
    """ocr-core-quality R-2: the vision budget knobs are admin/DB-only data in group
    ``ocr``; every default keeps today's behaviour (280; retry 1120); bad values 422."""

    _DEFAULTS = {"kb.ocr.image_tokens": "280", "kb.ocr.image_tokens_dense": "280",
                 "kb.ocr.dense_min_megapixels": 1.5, "kb.ocr.image_tokens_retry": "1120"}

    def test_listed_with_defaults_and_choices(self, client):
        for key, value in self._DEFAULTS.items():
            row = _row(client, key)
            assert (row["group"], row["read_only"], row["env_key"]) == ("ocr", False, ""), key
            assert (row["value"], row["source"]) == (value, "default"), key
        for key in ("kb.ocr.image_tokens", "kb.ocr.image_tokens_dense",
                    "kb.ocr.image_tokens_retry"):
            assert _row(client, key)["choices"] == ["70", "140", "280", "560", "1120"], key

    @pytest.mark.parametrize("key,value", [
        ("kb.ocr.image_tokens", "300"), ("kb.ocr.image_tokens", 560),
        ("kb.ocr.image_tokens_dense", "2240"), ("kb.ocr.image_tokens_retry", ""),
        ("kb.ocr.dense_min_megapixels", 0), ("kb.ocr.dense_min_megapixels", "1.5"),
        ("kb.ocr.dense_min_megapixels", 101),
    ])
    def test_invalid_is_422(self, client, key, value):
        r = client.put(f"/admin/kb-settings/{key}", json={"value": value}, headers=_hdr(_ADMIN))
        assert r.status_code == 422, r.text
        assert _audits() == []

    def test_put_is_audited_and_read_by_the_budget_rule(self, client):
        from services.runtime.ai.image_budget import image_tokens_for, retry_image_tokens

        for key, value in (("kb.ocr.image_tokens", "560"), ("kb.ocr.image_tokens_dense", "1120"),
                           ("kb.ocr.dense_min_megapixels", 2.0),
                           ("kb.ocr.image_tokens_retry", "560")):
            r = client.put(f"/admin/kb-settings/{key}", json={"value": value},
                           headers=_hdr(_ADMIN))
            assert r.status_code == 200, r.text
        assert {a["payload"]["key"] for a in _audits()} >= set(self._DEFAULTS)
        assert image_tokens_for((2000, 1000)) == 1120
        assert image_tokens_for((1999, 1000)) == 560
        assert retry_image_tokens() == 560


class TestOcrTileLayoutSetting:
    """ocr-core-quality R-10: ``kb.ocr.tile_layout`` is admin/DB-only, default ``off``
    (one call per image, as before); an unknown layout is 422; a save is audited."""

    def test_listed_off_by_default_with_the_measured_choices(self, client):
        row = _row(client, "kb.ocr.tile_layout")
        assert (row["group"], row["read_only"], row["env_key"]) == ("ocr", False, "")
        assert (row["value"], row["source"]) == ("off", "default")
        assert row["choices"] == ["off", "grid_3x2"]

    @pytest.mark.parametrize("value", ["grid_2x2", "strips_3", "", 3])
    def test_unknown_layout_is_422(self, client, value):
        r = client.put("/admin/kb-settings/kb.ocr.tile_layout", json={"value": value},
                       headers=_hdr(_ADMIN))
        assert r.status_code == 422, r.text
        assert _audits() == []

    def test_put_is_audited_and_read_live(self, client):
        r = client.put("/admin/kb-settings/kb.ocr.tile_layout", json={"value": "grid_3x2"},
                       headers=_hdr(_ADMIN))
        assert r.status_code == 200, r.text
        assert [a["payload"]["key"] for a in _audits()] == ["kb.ocr.tile_layout"]
        assert kbs.effective("kb.ocr.tile_layout", get_store()) == "grid_3x2"


class TestOcrLoopStopSettings:
    """ocr-core-quality R-14 (#2986): the tile output cap and the server-side repetition
    stop are admin/DB-only ints in group ``ocr``; out-of-range is 422; a save is audited."""

    _DEFAULTS = {"kb.ocr.tile_max_tokens": 1500, "kb.ocr.repetition_stop_count": 60}

    def test_listed_with_the_measured_defaults(self, client):
        for key, value in self._DEFAULTS.items():
            row = _row(client, key)
            assert (row["group"], row["read_only"], row["env_key"]) == ("ocr", False, ""), key
            assert (row["kind"], row["value"], row["source"]) == ("int", value, "default"), key

    @pytest.mark.parametrize("key,value", [
        ("kb.ocr.tile_max_tokens", 199), ("kb.ocr.tile_max_tokens", 3001),
        ("kb.ocr.tile_max_tokens", "1500"),
        ("kb.ocr.repetition_stop_count", -1), ("kb.ocr.repetition_stop_count", 19),
        ("kb.ocr.repetition_stop_count", 501),
    ])
    def test_invalid_is_422(self, client, key, value):
        r = client.put(f"/admin/kb-settings/{key}", json={"value": value}, headers=_hdr(_ADMIN))
        assert r.status_code == 422, r.text
        assert _audits() == []

    def test_put_is_audited_and_read_live(self, client):
        for key, value in (("kb.ocr.tile_max_tokens", 1200),
                           ("kb.ocr.repetition_stop_count", 0)):
            r = client.put(f"/admin/kb-settings/{key}", json={"value": value},
                           headers=_hdr(_ADMIN))
            assert r.status_code == 200, r.text
            assert kbs.effective(key, get_store()) == value
        assert {a["payload"]["key"] for a in _audits()} == set(self._DEFAULTS)


class TestOcrTileParallelSetting:
    """ocr-core-quality R-15 (#2995): how many tiles of one image are read at the same
    time is an admin/DB-only int in group ``ocr``; out-of-range is 422; a save is audited."""

    _KEY = "kb.ocr.tile_parallel"

    def test_listed_with_the_default(self, client):
        row = _row(client, self._KEY)
        assert (row["group"], row["read_only"], row["env_key"]) == ("ocr", False, "")
        assert (row["kind"], row["value"], row["source"]) == (
            "int", kbs.OCR_TILE_PARALLEL_DEFAULT, "default")

    @pytest.mark.parametrize("value", [0, 7, -1, "3", 2.5])
    def test_invalid_is_422(self, client, value):
        r = client.put(f"/admin/kb-settings/{self._KEY}", json={"value": value},
                       headers=_hdr(_ADMIN))
        assert r.status_code == 422, r.text
        assert _audits() == []

    def test_put_is_audited_and_read_live(self, client):
        r = client.put(f"/admin/kb-settings/{self._KEY}", json={"value": 1},
                       headers=_hdr(_ADMIN))
        assert r.status_code == 200, r.text
        assert [a["payload"]["key"] for a in _audits()] == [self._KEY]
        assert kbs.effective(self._KEY, get_store()) == 1
