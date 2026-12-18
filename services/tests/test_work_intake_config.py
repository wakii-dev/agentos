"""Đăng ký Oshin số — permissions + central config (spec work-intake R-1, R-9, R-11, R-14; T-3).

Each test is red when its rule is removed:
  * the three permission keys + their code defaults (OQ-2: manage = admin + every lead role
    DERIVED from LEGACY_ROLE_MAP, admin-class; view_all = admin, not admin-class);
  * the kill switch (default ON, ``false`` ⇒ off);
  * the file caps (10 MiB / 50 MiB / 20 / 5) and the 180-day file retention, env-overridable,
    junk ⇒ default, never 0;
  * the duplicate τ (0.80 / 0.88), out-of-range or junk ⇒ default; warn > strong ⇒ both
    defaults + one warning.
"""
from __future__ import annotations

import pytest

from services.api import config_flags_extra, config_run_limits, config_tunables
from services.api import permissions as perms
from services.api.auth import IMPLICIT_ROLES, VALID_ROLES
from services.api.legacy_role_map import LEGACY_ROLE_MAP

_LEADS = tuple(r for r, pair in LEGACY_ROLE_MAP.items()
               if pair is not None and pair[1] == "lead" and r in VALID_ROLES)


class TestPermissions:
    def test_submit_is_every_signed_in_person(self):
        assert perms.default_roles("work_intake.submit") == perms._BASELINE_ROLES
        assert "tenant.member" in perms.default_roles("work_intake.submit")
        assert not perms.is_admin_floor("work_intake.submit")
        assert not perms.is_open_to_all("work_intake.submit")

    def test_manage_is_admin_plus_every_derived_lead_role(self):
        roles = perms.default_roles("work_intake.manage")
        assert roles == ("platform.admin", *perms._DOMAIN_LEAD_ROLES)
        # Derived, not hand-listed: equals the lead roles of LEGACY_ROLE_MAP right now.
        assert set(roles) == {"platform.admin", *_LEADS}
        assert _LEADS, "no lead role in LEGACY_ROLE_MAP — the derivation would be vacuous"
        assert perms.is_admin_floor("work_intake.manage")
        assert not set(roles) & IMPLICIT_ROLES  # never tenant.member

    def test_view_all_is_admin_only_and_not_admin_class(self):
        assert perms.default_roles("work_intake.view_all") == perms._ADMIN_ONLY
        assert not perms.is_admin_floor("work_intake.view_all")  # editable on /admin/rbac

    def test_registry_still_valid(self):
        perms._assert_defaults_valid()  # raises on any invalid default


class TestKillSwitch:
    def test_default_on(self, monkeypatch):
        monkeypatch.delenv("AGENTOS_WORK_INTAKE_ENABLED", raising=False)
        assert config_flags_extra.work_intake_enabled() is True

    @pytest.mark.parametrize("raw,expected", [("false", False), ("0", False), ("off", False),
                                              ("TRUE", True), ("1", True), ("", True)])
    def test_env(self, monkeypatch, raw, expected):
        monkeypatch.setenv("AGENTOS_WORK_INTAKE_ENABLED", raw)
        assert config_flags_extra.work_intake_enabled() is expected


class TestTeachBridgeSwitch:
    def test_default_off(self, monkeypatch):  # D43
        monkeypatch.delenv("AGENTOS_WORK_INTAKE_TEACH_BRIDGE_ENABLED", raising=False)
        assert config_run_limits.work_intake_teach_bridge_enabled() is False

    @pytest.mark.parametrize("raw,expected", [("1", True), ("TRUE", True), ("true", True),
                                              ("0", False), ("false", False), ("", False)])
    def test_env(self, monkeypatch, raw, expected):
        monkeypatch.setenv("AGENTOS_WORK_INTAKE_TEACH_BRIDGE_ENABLED", raw)
        assert config_run_limits.work_intake_teach_bridge_enabled() is expected


_INT_KNOBS = [
    ("AGENTOS_WORK_INTAKE_MAX_FILE_BYTES", config_run_limits.get_work_intake_max_file_bytes,
     10 * 1024 * 1024),
    ("AGENTOS_WORK_INTAKE_MAX_TICKET_BYTES", config_run_limits.get_work_intake_max_ticket_bytes,
     50 * 1024 * 1024),
    ("AGENTOS_WORK_INTAKE_MAX_FILES", config_run_limits.get_work_intake_max_files, 20),
    ("AGENTOS_WORK_INTAKE_MAX_FILES_PER_STEP", config_run_limits.get_work_intake_max_files_per_step,
     5),
    ("AGENTOS_WORK_INTAKE_ATTACHMENT_RETENTION_DAYS",
     config_run_limits.get_work_intake_attachment_retention_days, 180),
    ("AGENTOS_WORK_INTAKE_DRAFT_IDLE_DAYS", config_run_limits.get_work_intake_draft_idle_days,
     180),
]


class TestLimitsAndRetention:
    @pytest.mark.parametrize("env,getter,default", _INT_KNOBS)
    def test_default(self, monkeypatch, env, getter, default):
        monkeypatch.delenv(env, raising=False)
        assert getter() == default

    @pytest.mark.parametrize("env,getter,default", _INT_KNOBS)
    def test_env_override_and_junk(self, monkeypatch, env, getter, default):
        monkeypatch.setenv(env, "7")
        assert getter() == 7
        monkeypatch.setenv(env, "lots")
        assert getter() == default
        monkeypatch.setenv(env, "0")
        assert getter() == 1  # never 0: a 0 cap would refuse every file silently

    def test_teach_lesson_seeds_keep_their_import_path(self):
        # Moved to config_run_limits for the size budget; config_tunables re-exports them
        # (teach_lesson_settings resolves the seed by name on config_tunables).
        assert config_tunables.get_teach_lesson_token_budget is (
            config_run_limits.get_teach_lesson_token_budget)
        assert config_tunables.get_teach_lesson_idle_timeout_min is (
            config_run_limits.get_teach_lesson_idle_timeout_min)


_WARN_ENV = "AGENTOS_WORK_INTAKE_DUP_TAU_WARN"
_STRONG_ENV = "AGENTOS_WORK_INTAKE_DUP_TAU_STRONG"
#: (env, getter, default, an in-order override: stays on its side of the other default)
_TAUS = [
    (_WARN_ENV, config_tunables.get_work_intake_dup_tau_warn, 0.80, 0.85),
    (_STRONG_ENV, config_tunables.get_work_intake_dup_tau_strong, 0.88, 0.9),
]


class TestDuplicateThresholds:
    @pytest.fixture(autouse=True)
    def _clean(self, monkeypatch):
        monkeypatch.delenv(_WARN_ENV, raising=False)
        monkeypatch.delenv(_STRONG_ENV, raising=False)
        monkeypatch.setattr(config_run_limits, "_TAU_INVERTED_LOGGED", set())

    @pytest.mark.parametrize("env,getter,default,override", _TAUS)
    def test_default(self, env, getter, default, override):
        assert getter() == default

    @pytest.mark.parametrize("env,getter,default,override", _TAUS)
    @pytest.mark.parametrize("raw", ["0", "-0.1", "1.5", "x", ""])
    def test_out_of_range_or_junk_is_default(self, monkeypatch, env, getter, default,
                                             override, raw):
        monkeypatch.setenv(env, raw)
        assert getter() == default

    @pytest.mark.parametrize("env,getter,default,override", _TAUS)
    def test_env_override(self, monkeypatch, env, getter, default, override):
        monkeypatch.setenv(env, str(override))
        assert getter() == override

    def test_equal_pair_is_kept(self, monkeypatch):
        monkeypatch.setenv(_WARN_ENV, "0.9")
        monkeypatch.setenv(_STRONG_ENV, "0.9")
        assert (config_tunables.get_work_intake_dup_tau_warn(),
                config_tunables.get_work_intake_dup_tau_strong()) == (0.9, 0.9)

    def test_inverted_pair_falls_back_to_both_defaults_and_logs_once(self, monkeypatch, caplog):
        # P3-1: warn > strong would mark a match ``strong`` but not ``possible``.
        monkeypatch.setenv(_WARN_ENV, "0.95")
        monkeypatch.setenv(_STRONG_ENV, "0.85")
        with caplog.at_level("WARNING", logger=config_run_limits.__name__):
            for _ in range(2):
                assert config_tunables.get_work_intake_dup_tau_warn() == 0.80
                assert config_tunables.get_work_intake_dup_tau_strong() == 0.88
        inverted = [r for r in caplog.records if "inverted" in r.getMessage()]
        assert len(inverted) == 1
