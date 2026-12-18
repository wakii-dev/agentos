"""work-intake #3322 — the workplace is a (mode, chain) PAIR, on real PostgreSQL.

Red when removed: the hub (``frt``) must name the chain on create (422 otherwise); a pair outside
the tenant's options is a 422; a single option fills itself; a change of mode OR chain is a
workplace change (persisted, resets the 6 RÕ hand edits) while the same pair is not; a row with
a NULL ``workplace_chain`` reads back as its own tenant, named by ``tenants.display_name``.
"""
from __future__ import annotations

import pytest

import services.runtime.work_intake as wi
from services.runtime.work_intake import examples as wi_examples
from services.runtime.work_intake import store as st

EX = wi_examples.load()["examples"][0]


def _story(**extra):
    return {**EX["story"], "pii_attested": True, **extra}


def _row(store, intake_id):
    return st._load(store, intake_id, None)

HUB = st.Viewer(sub="hub.user", tenant_id="frt")


@pytest.fixture
def hub_store(pg_store):
    store = pg_store
    with store._conn() as c:
        for slug, name in (("frt", "FRT"), ("fptshop", "FPTShop"), ("long_chau", "Long Châu")):
            store._exec(c, "INSERT INTO tenants (slug, display_name) VALUES (%s, %s) "
                           "ON CONFLICT (slug) DO UPDATE SET display_name = EXCLUDED.display_name", (slug, name))
    return store


def test_hub_create_needs_the_chain_and_stores_it(hub_store):
    with pytest.raises(wi.WorkIntakeValidationError, match="workplace_chain"):
        st.create(hub_store, HUB, title="x", workplace_mode="office")
    with pytest.raises(wi.WorkIntakeValidationError, match="workplace_chain"):
        st.create(hub_store, HUB, title="x", workplace_mode="office", workplace_chain="other")
    with pytest.raises(wi.WorkIntakeValidationError, match="workplace_mode"):
        st.create(hub_store, HUB, title="x", workplace_mode="lab", workplace_chain="long_chau")
    t = st.create(hub_store, HUB, title="x", workplace_mode="office", workplace_chain="long_chau")
    assert (t["tenant_id"], t["workplace_chain"], t["workplace_chain_name"]) \
        == ("frt", "long_chau", "Long Châu")
    assert _row(hub_store, t["intake_id"])["workplace_chain"] == "long_chau"


def test_a_chain_outside_the_tenant_is_refused_and_a_single_option_fills_itself(hub_store):
    lc_viewer = st.Viewer(sub="lc", tenant_id="long_chau")
    with pytest.raises(wi.WorkIntakeValidationError, match="workplace_chain"):
        st.create(hub_store, lc_viewer, title="x", workplace_mode="lab",
                  workplace_chain="fptshop")
    t = st.create(hub_store, lc_viewer, title="x", workplace_mode="lab")
    assert t["workplace_chain"] == "long_chau"


def test_a_chain_only_change_on_the_hub_is_a_workplace_change(hub_store):
    kpi = "problem.kpi"
    t = st.create(hub_store, HUB, title="x", workplace_mode="office", workplace_chain="fptshop")
    rev = st.save_six_clear(hub_store, HUB, t["intake_id"], overrides={kpi: "a"},
                            expected_revision=t["revision"])["revision"]
    assert kpi in _row(hub_store, t["intake_id"])["six_ro_overrides"]
    t = st.save_story(hub_store, HUB, t["intake_id"], story=_story(), expected_revision=rev,
                      workplace_mode="office", workplace_chain="long_chau")
    assert (t["workplace_chain"], t["workplace_chain_name"]) == ("long_chau", "Long Châu")
    row = _row(hub_store, t["intake_id"])
    assert row["workplace_chain"] == "long_chau" and row["six_ro_overrides"] == {}
    # same pair again (chain omitted or given) is NOT a change: the hand edit survives
    rev = st.save_six_clear(hub_store, HUB, t["intake_id"], overrides={kpi: "b"},
                            expected_revision=t["revision"])["revision"]
    for chain in (None, "long_chau"):
        t = st.save_story(hub_store, HUB, t["intake_id"], story=_story(), expected_revision=rev,
                          workplace_mode="office", workplace_chain=chain)
        rev = t["revision"]
        assert t["workplace_chain"] == "long_chau"
        assert kpi in _row(hub_store, t["intake_id"])["six_ro_overrides"]
    with pytest.raises(wi.WorkIntakeValidationError, match="workplace_chain"):
        st.save_story(hub_store, HUB, t["intake_id"], story=_story(), expected_revision=rev,
                      workplace_mode="office", workplace_chain="other")


def test_a_row_without_workplace_chain_reads_as_its_tenant(hub_store):
    t = st.create(hub_store, st.Viewer(sub="a", tenant_id="fptshop"), title="x",
                  workplace_mode="office")
    with hub_store._conn() as c:
        hub_store._exec(c, "UPDATE work_intake SET workplace_chain = NULL "
                           "WHERE intake_id = %s", (t["intake_id"],))
    d = st.detail(hub_store, t["intake_id"], st.Viewer(sub="a", tenant_id="fptshop"))["intake"]
    assert (d["workplace_chain"], d["workplace_chain_name"]) == ("fptshop", "FPTShop")
