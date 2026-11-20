"""Admin view of the per-tenant intent-routing settings ("Định tuyến ý định" panel on
``/admin/settings``, TD-1964 / IR-R2b-1).

Harness component: **Governance** (the human sets the router's thresholds as audited DATA)
over **Context** (which card text the decision tier reads, which links a slot is read
from). Settings, all per-tenant ``tenant_config`` rows read per turn by
:mod:`services.runtime.intent.config`:

* ``intent.card_language_mode`` — owned by :mod:`services.runtime.intent.card_language`
  (enum, validated there); this module DELEGATES its row and its write to that module, so
  the setting keeps one owner.
* ``intent.effectful_margin`` — how far a run-starting label must beat the best
  non-effectful candidate before the router runs it instead of asking. Typed float, range
  validated here (same :class:`SettingDef` contract as ``teach_lesson_settings``); there
  is no env seed — the code default :data:`.intent.config.DEFAULT_EFFECTFUL_MARGIN` applies
  until an admin sets a value.
* ``intent.derive_hosts.<name>`` (spec access-request-chat-self-service R-4 / T-17) — the
  hosts a pasted link may come from for an ``x-agentos-derive`` input to be read out of
  it. DATA-driven rows: one per ``from_url.hosts_config`` name a published workflow of the
  tenant declares (read through ``capabilities.registry``, the admin reader of a tenant's
  published definitions) plus every name already stored. Kind ``str``; every entry must
  pass the ONE host rule (:func:`.intent.config.derive_host_entries`) and is stored as the
  lower-cased ``", "`` list the per-turn reader applies. Unset / ``""`` = no host allowed
  (fail-closed: nothing is read from any link).

Write = validate first, nothing stored on a bad value (``KeyError`` / ``SettingValueError``);
the API route adds auth + audit.
"""
from __future__ import annotations

from collections.abc import Mapping
from functools import partial
from typing import Any, Callable

from .admin_settings import (
    SettingDef, SettingValueError, coerce_setting, parse_setting, serialize_setting,
)
from .capabilities import registry
from .intent import card_language
from .intent.config import (
    DEFAULT_DECISION_ENABLED, DEFAULT_EFFECTFUL_MARGIN, DEFAULT_SLOT_MODEL_FILL,
    KEY_DECISION_ENABLED, KEY_DERIVE_HOSTS_PREFIX, KEY_EFFECTFUL_MARGIN, KEY_SLOT_MODEL_FILL,
    KEY_TICKET_INTAKE_WORKFLOW, WORKFLOW_ID_PATTERN,
    derive_host_entries, is_derive_hosts_name,
)
from .intent.slot_derive import DERIVE_KEY, DeriveSpecError
from .intent.slot_derive import parse as parse_derive
from .tenant_config_store import get_value, list_prefixed, set_value

#: Bounds of ``intent.effectful_margin`` on the router's balanced score (0..1). ``0`` =
#: no extra margin (an effectful label routes whenever it is on top); 0.5 is already
#: "always ask" in practice, so anything above it is a typo, not a policy.
EFFECTFUL_MARGIN_MIN = 0.0
EFFECTFUL_MARGIN_MAX = 0.5

EFFECTFUL_MARGIN_SETTING = SettingDef(
    key=KEY_EFFECTFUL_MARGIN, env_key="", kind="float", group="intent",
    seed_resolver=lambda: DEFAULT_EFFECTFUL_MARGIN,
    minimum=EFFECTFUL_MARGIN_MIN, maximum=EFFECTFUL_MARGIN_MAX)

#: ``intent.decision_enabled`` (spec R-11 / T-21, ADR-0094): Stage B (the decision model)
#: is consulted for this tenant. Default off; turned on only after a candidate passed the
#: bake-off selection gate — the admin row is the switch, the bake-off report the evidence.
DECISION_ENABLED_SETTING = SettingDef(
    key=KEY_DECISION_ENABLED, env_key="", kind="bool", group="intent",
    seed_resolver=lambda: DEFAULT_DECISION_ENABLED)

#: ``intent.slot_model_fill`` (spec R-9 / T-11, IR-7): the light tier may propose a value
#: for a string/enum/number input the deterministic pass left empty (checked + grounded).
SLOT_MODEL_FILL_SETTING = SettingDef(
    key=KEY_SLOT_MODEL_FILL, env_key="", kind="bool", group="intent",
    seed_resolver=lambda: DEFAULT_SLOT_MODEL_FILL)

#: ``intent.ticket_intake_workflow`` (spec ams-use-case-contract R-8, #2201): the workflow a
#: pasted ticket key/link opens in chat. Empty = off (a pasted ticket routes like any turn).
#: Same pattern the per-turn reader enforces, so the row never stores what it would ignore.
TICKET_INTAKE_WORKFLOW_SETTING = SettingDef(
    key=KEY_TICKET_INTAKE_WORKFLOW, env_key="", kind="str", group="intent",
    seed_resolver=lambda: "", pattern=WORKFLOW_ID_PATTERN, max_len=128)

#: Settings this module owns itself (``card_language`` rows come from their owner).
_OWN: dict[str, SettingDef] = {d.key: d for d in (
    EFFECTFUL_MARGIN_SETTING, DECISION_ENABLED_SETTING, SLOT_MODEL_FILL_SETTING,
    TICKET_INTAKE_WORKFLOW_SETTING)}
_DELEGATED = frozenset(d.key for d in card_language.INTENT_SETTINGS)

#: Longest ``intent.derive_hosts.<name>`` value: a handful of hosts, not a crawl list.
DERIVE_HOSTS_MAX_LEN = 1024


def _hosts_setting(name: str) -> SettingDef:
    return SettingDef(key=KEY_DERIVE_HOSTS_PREFIX + name, env_key="", kind="str",
                      group="intent", seed_resolver=lambda: "", max_len=DERIVE_HOSTS_MAX_LEN)


def _hosts_name(key: str) -> str:
    """The ``<name>`` of a writable ``intent.derive_hosts.<name>`` key; ``KeyError`` for
    any other key or for a name the per-turn reader refuses."""
    name = key.removeprefix(KEY_DERIVE_HOSTS_PREFIX)
    if name == key or not is_derive_hosts_name(name):
        raise KeyError(key)
    return name


def _hosts_text(defn: SettingDef, value: object) -> str:
    """``value`` as stored: every entry passes the one host rule, kept as the lower-cased,
    de-duplicated ``", "`` list the reader applies. A malformed entry is named
    (:class:`SettingValueError`) — nothing is stored then."""
    hosts, malformed = derive_host_entries(str(coerce_setting(defn, value)))
    if malformed:
        raise SettingValueError("not a host (host or host:port): " + ", ".join(malformed))
    return str(coerce_setting(defn, ", ".join(hosts)))


def _describe(store: Any, tenant_id: str, defn: SettingDef,
              parse: Callable[[SettingDef, Any], Any] = parse_setting) -> dict[str, Any]:
    """One admin row — the shape ``card_language.describe`` / ``teach_lesson_settings``
    return (``KbSetting`` on the Portal)."""
    seed_value = defn.seed_resolver()
    raw = get_value(store, tenant_id, defn.key)
    value, source, stored_raw, error = seed_value, "default", None, None
    if raw is not None:
        try:
            value, source = parse(defn, raw), "db"
        except SettingValueError as exc:
            source, stored_raw, error = "invalid", raw, str(exc)
    return {"key": defn.key, "env_key": defn.env_key, "group": defn.group, "kind": defn.kind,
            "value": value, "source": source, "seed_value": seed_value,
            "seed_source": "default", "read_only": False, "minimum": defn.minimum,
            "maximum": defn.maximum, "min_exclusive": defn.min_exclusive,
            "choices": list(defn.choices),
            "max_len": defn.max_len if defn.kind == "str" else None, "unit": defn.unit,
            "stored_raw": stored_raw, "error": error}


def _describe_hosts(store: Any, tenant_id: str, name: str) -> dict[str, Any]:
    """The ``intent.derive_hosts.<name>`` row. ``value`` is always what the per-turn reader
    applies: for a stored text with a malformed entry (``source="invalid"``) that is the
    valid rest, since :func:`.intent.config.derive_hosts` ignores only the bad entry."""
    row = _describe(store, tenant_id, _hosts_setting(name), _hosts_text)
    if row["source"] == "invalid":
        row["value"] = ", ".join(derive_host_entries(row["stored_raw"])[0])
    return row


def _derive_hosts_names(store: Any, tenant_id: str) -> list[str]:
    """Every ``hosts_config`` name the tenant's published workflows declare on an
    ``x-agentos-derive`` input, plus every name already stored — sorted, only names the
    reader accepts (another could neither be set here nor read per turn)."""
    names = {key.removeprefix(KEY_DERIVE_HOSTS_PREFIX)
             for key in list_prefixed(store, tenant_id, KEY_DERIVE_HOSTS_PREFIX)}
    with store._conn() as conn:
        rows = registry.published_workflows(
            conn, tenant_id=tenant_id,
            workflow_ids=registry.all_published_workflow_ids(conn, tenant_id=tenant_id))
    for row in rows:
        definition = row.get("definition_json")
        inputs = definition.get("inputs") if isinstance(definition, Mapping) else None
        for item in inputs or ():
            if isinstance(item, Mapping) and DERIVE_KEY in item:
                try:
                    names.add(parse_derive(item[DERIVE_KEY]).hosts_config)
                except DeriveSpecError:
                    continue  # refused loudly per turn (slot_derive): no link is read
    return sorted(n for n in names if is_derive_hosts_name(n))


def list_settings(store: Any, tenant_id: str) -> list[dict[str, Any]]:
    """Every intent-routing setting of ``tenant_id`` with value + source: the fixed rows,
    then one ``intent.derive_hosts.<name>`` row per declared or stored name."""
    return [*card_language.list_settings(store, tenant_id),
            *(_describe(store, tenant_id, d) for d in _OWN.values()),
            *(_describe_hosts(store, tenant_id, name)
              for name in _derive_hosts_names(store, tenant_id))]


def set_setting(store: Any, tenant_id: str, key: str, value: object) -> tuple[dict, dict]:
    """Validate + store one override (``value=None`` removes it). Returns
    ``(before, after)`` rows for the audit. ``KeyError`` = unknown key;
    :class:`SettingValueError` = wrong type / out of range / a malformed host. Nothing is
    written then."""
    if key in _DELEGATED:
        return card_language.set_setting(store, tenant_id, key, value)
    if key in _OWN:
        defn = _OWN[key]
        text = "" if value is None else serialize_setting(defn, coerce_setting(defn, value))
        describe = partial(_describe, store, tenant_id, defn)
    else:
        name = _hosts_name(key)
        text = "" if value is None else _hosts_text(_hosts_setting(name), value)
        describe = partial(_describe_hosts, store, tenant_id, name)
    before = describe()
    set_value(store, tenant_id, key, text)
    return before, describe()


__all__ = ["DECISION_ENABLED_SETTING", "DERIVE_HOSTS_MAX_LEN", "SLOT_MODEL_FILL_SETTING",
           "EFFECTFUL_MARGIN_MAX", "EFFECTFUL_MARGIN_MIN", "EFFECTFUL_MARGIN_SETTING",
           "TICKET_INTAKE_WORKFLOW_SETTING",
           "list_settings", "set_setting"]
