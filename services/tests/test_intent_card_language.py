"""TD-1964 / T-19b: ``intent.card_language_mode`` — a tenant setting written only through
the typed admin registry (audited by the admin route), read per turn by
``intent.config.load`` and used by Stage B to render the approved cards."""
from __future__ import annotations

import pytest

from services.runtime.admin_settings import SettingValueError
from services.runtime.intent import card_language, stage_a, stage_b
from services.runtime.intent import config as intent_config


def _tenant_value(monkeypatch, value):
    monkeypatch.setattr(intent_config, "_tenant_text",
                        lambda key, tenant: value if key == intent_config.KEY_CARD_LANGUAGE_MODE
                        else None)


def test_the_default_is_vietnamese(monkeypatch):
    _tenant_value(monkeypatch, None)
    assert intent_config.load("t").card_language_mode == "vi"


@pytest.mark.parametrize("stored, mode", [("en", "en"), (" Bilingual ", "bilingual")])
def test_the_tenant_value_is_read_per_turn(monkeypatch, stored, mode):
    _tenant_value(monkeypatch, stored)
    assert intent_config.load("t").card_language_mode == mode


def test_a_stored_value_that_is_not_a_mode_is_refused_loudly(monkeypatch):
    from services.runtime.intent import metrics

    errors: list = []
    monkeypatch.setattr(metrics, "count_error", lambda stage, code: errors.append((stage, code)))
    _tenant_value(monkeypatch, "fr")
    assert intent_config.load("t").card_language_mode == "vi"
    assert errors == [("config", "card_language_mode")]


def test_the_modes_are_the_renderers_modes():
    from services.runtime.capabilities.card_render import LANGUAGE_MODES

    assert intent_config.card_language_modes() == LANGUAGE_MODES
    assert card_language.CARD_LANGUAGE_SETTING.choices == LANGUAGE_MODES


def test_stage_b_renders_the_cards_in_the_tenant_mode(monkeypatch):
    """RED when Stage B ignores the setting (card_titles called with the default)."""
    from services.runtime.intent import decision

    seen: dict = {}

    def titles(conn, *, tenant_id, labels, mode="vi"):
        seen["mode"] = mode
        return {}

    def choose(**kw):
        seen["titles"] = kw["titles"]
        return None   # tier unavailable: the band logic is not under test here

    monkeypatch.setattr(stage_b, "card_titles", titles)
    monkeypatch.setattr(decision, "choose_label", choose)
    short = (stage_a.Scored("workflow:wf_a", 0.9, "task", 0.9, 0.9),)
    settings = intent_config.IntentSettings(card_language_mode="en")
    stage_b.run(None, tenant_id="t", text_redacted="x", short=short,
                titles={"workflow:wf_a": "A"}, settings=settings, is_question=False)
    assert seen["mode"] == "en"
    assert seen["titles"][stage_b.NONE_LABEL] == "None of these options fit"


def test_the_none_line_follows_the_mode():
    assert stage_b.none_title("vi") == stage_b.NONE_TITLE
    assert stage_b.none_title("bilingual") == ("Không phương án nào phù hợp / "
                                               "None of these options fit")


def test_the_admin_setting_is_validated_stored_and_reset(pg_store):
    tenant = "fptshop"
    rows = card_language.list_settings(pg_store, tenant)
    assert [(r["key"], r["value"], r["source"]) for r in rows] == [
        (intent_config.KEY_CARD_LANGUAGE_MODE, "vi", "default")]
    before, after = card_language.set_setting(pg_store, tenant,
                                              intent_config.KEY_CARD_LANGUAGE_MODE, "en")
    assert (before["value"], after["value"], after["source"]) == ("vi", "en", "db")
    with pytest.raises(SettingValueError):
        card_language.set_setting(pg_store, tenant, intent_config.KEY_CARD_LANGUAGE_MODE, "fr")
    with pytest.raises(KeyError):
        card_language.set_setting(pg_store, tenant, "intent.unknown", "en")
    assert card_language.list_settings(pg_store, tenant)[0]["value"] == "en"
    _, reset = card_language.set_setting(pg_store, tenant,
                                         intent_config.KEY_CARD_LANGUAGE_MODE, None)
    assert (reset["value"], reset["source"]) == ("vi", "default")
