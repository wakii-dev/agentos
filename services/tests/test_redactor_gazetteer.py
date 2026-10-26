"""R-4 / T-12 — the gazetteer is DATA and the redactor keeps the lookup key.

What each class locks (every one of these is red if the mechanism is removed):

* ``TestGazetteerIsData`` — a place name survives redaction **because a row exists**
  for that tenant, not because a constant grew. Drop the rows ⇒ ``«NAME_n»`` comes
  back; that is the R-4 acceptance test, run in both directions.
* ``TestTightRule`` — the two conditions (≥2 words AND whole-span match of THIS
  tenant's published rows) each individually refuse. Relaxing either one is what
  leaks a person's name, so each is a separate test.
* ``TestPlaceReligionAllowlistNotWidened`` — ``_PLACE_RELIGION_ALLOW`` still has
  exactly the 18 entries its "keep this tight, not a gazetteer" comment asks for.
* ``TestNerFailLoud`` — §4 fail-closed (OQ-T2-3): a missing presidio on the END-USER
  turn RAISES; every other caller keeps the old silent-skip behaviour.
* ``TestHeldOutPii`` — the independent held-out set
  (``fixtures/pii_heldout/places.json``, written by a sub-worker that never saw this
  policy, rule §7.3): person-name mask recall must NOT drop when the gazetteer is
  switched on, and the INVERSE — relaxing the word floor to 1 — must make it leak.

The PG lane is real: rows go into the real ``kb_entity`` table of a cloned database
and are read back through the production path (``gazetteer_for`` → its own pooled
connection), with ``AGENTOS_DB_URL`` pointed at the clone. Nothing here mocks the
store.
"""
from __future__ import annotations

import json
import pathlib

import pytest

from services.runtime.ai import redactor as redactor_mod
from services.runtime.ai import redactor_ner
from services.runtime.ai.chat_turn_redaction import TurnRedaction
from services.runtime.ai.redactor import (
    PolicyRegistry,
    RedactionPolicy,
    Redactor,
    conversational_policy,
)
from services.runtime.ai.redactor_ner import NerUnavailableError
from services.runtime.knowledge import entity_seed_admin_area as gaz

TENANT = "fptshop"
OTHER_TENANT = "long_chau"

#: The end-user conversational surface policy (``gateway._CAPTURE_POLICY``).
END_USER_DOMAIN, END_USER_FEATURE = ("finance", "p2_capture_spec_gen")

HELDOUT_PATH = (pathlib.Path(__file__).parent / "fixtures" / "pii_heldout" / "places.json")

#: Units used by the functional tests. Deliberately NOT the held-out file's list —
#: the held-out measures generalisation and must stay unseen by the mechanism.
WARD_UNITS = ("Cầu Giấy", "Dịch Vọng", "Tân An", "Bến Nghé", "Thảo Điền")


# ── fixtures ─────────────────────────────────────────────────────────────────

@pytest.fixture(autouse=True)
def _clean_redaction_state(monkeypatch):
    """Each test starts with no latched NER verdict and no cached gazetteer."""
    redactor_ner.reset_state()
    gaz.invalidate_gazetteer()
    PolicyRegistry.reset()
    yield
    redactor_ner.reset_state()
    gaz.invalidate_gazetteer()
    PolicyRegistry.reset()


@pytest.fixture
def db(pg_store, pg_conn, monkeypatch):
    """The cloned PG database, wired so the production read path hits it.

    ``gazetteer_for`` opens its OWN connection from ``AGENTOS_DB_URL`` (it is called
    from deep inside a turn with no connection in hand), so the test points that env
    at the clone instead of stubbing the read."""
    monkeypatch.setenv("AGENTOS_DB_URL", pg_store.dsn)
    yield pg_conn


@pytest.fixture
def seeded(db):
    """Ward-level units published for TENANT only. Returns the connection."""
    counts = gaz.seed_admin_area(db, TENANT, entries=WARD_UNITS)
    db.commit()
    assert counts["stored"] == len(WARD_UNITS), counts
    gaz.invalidate_gazetteer()
    return db


def _no_ner_policy(**kw) -> RedactionPolicy:
    """The end-user surface policy with the NER layer OFF, so these tests measure the
    REGEX layer + gazetteer without depending on presidio being installed."""
    kw.setdefault("domain", END_USER_DOMAIN)
    kw.setdefault("feature", END_USER_FEATURE)
    return RedactionPolicy(use_presidio_ner=False, **kw)


def _redact(text: str, tenant_id: str = TENANT) -> str:
    redacted, _ = Redactor().redact(text, _no_ner_policy(), tenant_id=tenant_id)
    return redacted


# ── 1. the gazetteer is DATA ─────────────────────────────────────────────────

class TestGazetteerIsData:
    def test_a_ward_name_is_masked_when_the_gazetteer_has_no_rows(self, db):
        """Baseline = today's bug: the place name IS the thing being eaten."""
        out = _redact("Nhân viên ở Cầu Giấy có phụ cấp đi lại không?")
        assert "Cầu Giấy" not in out
        assert "«NAME_1»" in out

    def test_the_same_question_keeps_the_ward_name_once_the_row_exists(self, seeded):
        """R-4 acceptance: no «NAME_n» for a question naming a ward/district."""
        out = _redact("Nhân viên ở Cầu Giấy có phụ cấp đi lại không?")
        assert "Cầu Giấy" in out
        assert "«NAME_" not in out

    @pytest.mark.parametrize("unit", WARD_UNITS)
    def test_every_seeded_unit_survives(self, seeded, unit):
        out = _redact(f"Chính sách công tác tại {unit} áp dụng từ bao giờ?")
        assert unit in out, out
        assert "«NAME_" not in out, out

    def test_removing_the_rows_brings_the_mask_back(self, seeded):
        """The inverse direction — proves the DATA is load-bearing, not a constant."""
        assert "Cầu Giấy" in _redact("Văn phòng Cầu Giấy mở cửa mấy giờ?")
        with seeded.cursor() as cur:
            cur.execute("DELETE FROM kb_entity WHERE tenant_id = %s AND type = %s",
                        (TENANT, gaz.ADMIN_AREA_TYPE))
        seeded.commit()
        gaz.invalidate_gazetteer()
        assert "Cầu Giấy" not in _redact("Văn phòng Cầu Giấy mở cửa mấy giờ?")

    def test_a_person_name_is_still_masked_next_to_a_gazetteer_place(self, seeded):
        out = _redact("Anh Nguyễn Văn Bách công tác tại Cầu Giấy từ tháng 3.")
        assert "Nguyễn Văn Bách" not in out
        assert "Cầu Giấy" in out

    def test_a_person_name_containing_a_place_name_still_masks(self, seeded):
        """Whole-span rule: "Trần Tân An" is a person even though "Tân An" is a ward."""
        out = _redact("Trần Tân An đã nộp đơn xin nghỉ phép.")
        assert "Trần Tân An" not in out
        assert "«NAME_1»" in out

    def test_the_identity_leak_assertion_accepts_a_gazetteer_place(self, seeded):
        """``assert_no_leak`` must share the redactor's identity definition.

        It is the defence-in-depth check used by ``intake_extractor`` /
        ``job_analyzer`` right after their ``redact(..., tenant_id=…)`` call. Given
        the SAME tenant it accepts a deliberately-preserved unit; given no tenant it
        has no gazetteer and correctly reports the span — which is exactly why both
        call sites now pass the tenant through."""
        original = "Trụ sở tại Cầu Giấy"
        redacted = _redact(original)
        Redactor().assert_no_leak(redacted, original, _no_ner_policy(),
                                  tenant_id=TENANT)
        with pytest.raises(AssertionError):
            Redactor().assert_no_leak(redacted, original, _no_ner_policy())

    def test_the_leak_assertion_still_catches_a_real_partial_mask(self, seeded):
        original = "Nguyễn Văn Bách làm tại Cầu Giấy"
        leaky = "Nguyễn Văn Bách làm tại Cầu Giấy"      # nothing masked at all
        with pytest.raises(AssertionError, match="Nguyễn Văn Bách"):
            Redactor().assert_no_leak(leaky, original, _no_ner_policy(),
                                      tenant_id=TENANT)


# ── 2. the rule is tight ─────────────────────────────────────────────────────

class TestTightRule:
    def test_a_one_word_entry_can_never_allowlist(self, db):
        """"An"/"Tân" as rows must NOT unmask a person whose given name is An/Tân."""
        gaz.seed_admin_area(db, TENANT, entries=("An", "Tân", "Phú", "Hòa"))
        db.commit()
        gaz.invalidate_gazetteer()
        g = gaz.gazetteer_for(TENANT)
        assert len(g) == 0, g.terms
        assert g.dropped_short == 4
        out = _redact("Nguyễn Văn An và Trần Thị Tân đều nghỉ phép.")
        assert "Nguyễn Văn An" not in out
        assert "Trần Thị Tân" not in out

    def test_a_one_word_row_is_still_stored_for_lookup(self, db):
        """Storage and redaction posture are separate: "Huế" is a real unit."""
        gaz.seed_admin_area(db, TENANT, entries=("Huế",))
        db.commit()
        res = gaz.resolve_place(db, TENANT, "hue")
        assert res.status == "resolved"
        assert res.entity["canonical_name"] == "Huế"
        assert len(gaz.gazetteer_for(TENANT)) == 0

    def test_another_tenants_rows_do_not_allowlist(self, db):
        gaz.seed_admin_area(db, OTHER_TENANT, entries=("Cầu Giấy",))
        db.commit()
        gaz.invalidate_gazetteer()
        assert "Cầu Giấy" not in _redact("Văn phòng Cầu Giấy", tenant_id=TENANT)
        assert "Cầu Giấy" in _redact("Văn phòng Cầu Giấy", tenant_id=OTHER_TENANT)

    def test_an_unpublished_row_does_not_allowlist(self, db):
        """Switching masking off is a security decision ⇒ published only."""
        gaz.seed_admin_area(db, TENANT, entries=("Cầu Giấy",), status="candidate")
        db.commit()
        gaz.invalidate_gazetteer()
        assert "Cầu Giấy" not in _redact("Văn phòng Cầu Giấy")

    def test_no_tenant_means_no_gazetteer(self, seeded):
        """Callers that redact without a tenant (finance batch, intake, memory,
        dataset builder) are untouched: nothing is allowlisted."""
        assert "Cầu Giấy" not in _redact("Văn phòng Cầu Giấy", tenant_id="")

    def test_a_partial_span_is_not_allowlisted(self, db):
        gaz.seed_admin_area(db, TENANT, entries=("Tân Thông Hội",))
        db.commit()
        gaz.invalidate_gazetteer()
        g = gaz.gazetteer_for(TENANT)
        assert g.allows("Tân Thông Hội")
        assert not g.allows("Tân Thông")
        assert not g.allows("Thông Hội")

    def test_folding_is_the_one_shared_authority(self, db):
        """Diacritics / case / spacing never create a second truth."""
        gaz.seed_admin_area(db, TENANT, entries=("Cầu Giấy",))
        db.commit()
        gaz.invalidate_gazetteer()
        g = gaz.gazetteer_for(TENANT)
        for variant in ("Cầu Giấy", "cau giay", "CAU GIAY", "Cau  Giay"):
            assert g.allows(variant), variant

    def test_an_unreachable_store_masks_everything(self, seeded, monkeypatch):
        """Fail-CLOSED: a broken read must not widen the allowlist."""
        def _boom(_tenant):
            raise RuntimeError("DB down")

        monkeypatch.setattr(gaz, "_load_terms", _boom)
        gaz.invalidate_gazetteer()
        assert "Cầu Giấy" not in _redact("Văn phòng Cầu Giấy")


class TestPlaceReligionAllowlistNotWidened:
    def test_the_in_code_allowlist_is_unchanged(self):
        """R-4 explicitly refuses to widen it — the data layer is the answer."""
        allow = redactor_mod._PLACE_RELIGION_ALLOW
        assert len(allow) == 18
        assert "cau giay" not in allow
        assert "tan an" not in allow
        assert "hoang sa" in allow

    def test_the_bootstrap_catalogue_excludes_person_derived_toponyms(self):
        folded = {t for t in gaz.PlaceGazetteer("t", gaz.BOOTSTRAP_CATALOG).terms}
        for person_shaped in ("ho chi minh", "hai ba trung", "ngo quyen", "le chan"):
            assert person_shaped not in folded, person_shaped

    def test_the_bootstrap_catalogue_is_the_34_province_level_units(self):
        assert len(gaz.BOOTSTRAP_CATALOG) == 34
        g = gaz.PlaceGazetteer("t", gaz.BOOTSTRAP_CATALOG)
        assert len(g) == 33 and g.dropped_short == 1   # "Huế" is one word
        assert g.allows("Thái Nguyên") and g.allows("lam dong")


# ── 3. §4 fail-closed — the NER layer may not vanish quietly ─────────────────

class TestNerFailLoud:
    @staticmethod
    def _force_ner_missing(monkeypatch):
        monkeypatch.setattr(redactor_ner, "_disabled", True, raising=False)
        monkeypatch.setattr(redactor_ner, "_disabled_reason",
                            "presidio-analyzer chưa được cài (test)", raising=False)

    def test_end_user_turn_raises_when_presidio_is_missing(self, monkeypatch):
        self._force_ner_missing(monkeypatch)
        turn = TurnRedaction(
            RedactionPolicy(domain=END_USER_DOMAIN, feature=END_USER_FEATURE), TENANT)
        with pytest.raises(NerUnavailableError) as exc:
            turn.redact_text("Nguyễn Văn Bách xin nghỉ phép")
        assert "presidio" in str(exc.value)

    def test_the_raise_repeats_it_does_not_latch_into_a_silent_pass(self, monkeypatch):
        """The old code returned early on the latched flag — that must not re-appear."""
        self._force_ner_missing(monkeypatch)
        turn = TurnRedaction(
            RedactionPolicy(domain=END_USER_DOMAIN, feature=END_USER_FEATURE), TENANT)
        for _ in range(3):
            with pytest.raises(NerUnavailableError):
                turn.redact_text("Nguyễn Văn Bách xin nghỉ phép")

    def test_removing_the_gate_makes_it_pass_silently_again(self, monkeypatch):
        """Red when the fix is reverted: without ``ner_required`` the text comes back
        un-NER'd and NOTHING tells the caller a defence layer was skipped."""
        self._force_ner_missing(monkeypatch)
        policy = RedactionPolicy(domain=END_USER_DOMAIN, feature=END_USER_FEATURE)
        assert policy.ner_required is False
        out, _ = Redactor().redact("Xin chào", policy, tenant_id=TENANT)
        assert out == "Xin chào"

    def test_internal_pipelines_sharing_the_policy_are_untouched(self, monkeypatch):
        """kb_faq_paraphrase / kb_synonym_mining use the SAME policy object but go
        through ``Redactor.redact``, not a chat turn — they must not start failing."""
        self._force_ner_missing(monkeypatch)
        from services.runtime.ai.gateway import capture_spec_policy

        redacted, _ = Redactor().redact(
            {"corpus": "Chế độ công tác"}, capture_spec_policy(), tenant_id=TENANT)
        assert redacted == {"corpus": "Chế độ công tác"}

    @pytest.mark.parametrize("domain,feature,use_ner", [
        ("guard", "content_safety", False),     # audit log: NER off
        ("", "", True),                         # golden-eval judge
        ("hr", "hr_full", True),                # HR feature
        ("finance", "r4_anomaly", True),        # finance batch
    ])
    def test_other_surfaces_keep_the_old_posture(self, domain, feature, use_ner,
                                                 monkeypatch):
        self._force_ner_missing(monkeypatch)
        policy = RedactionPolicy(domain=domain, feature=feature,
                                 use_presidio_ner=use_ner)
        assert conversational_policy(policy).ner_required is False
        turn = TurnRedaction(policy, TENANT)
        assert turn.redact_text("Xin chào") == "Xin chào"

    def test_a_runtime_ner_fault_also_raises_on_the_end_user_turn(self, monkeypatch):
        """Half-redacted text is silently-wrong; fail loud instead."""
        class _Boom:
            def analyze(self, **_kw):
                raise RuntimeError("spacy pipeline exploded")

        monkeypatch.setattr(redactor_ner, "_analyzer", _Boom(), raising=False)
        turn = TurnRedaction(
            RedactionPolicy(domain=END_USER_DOMAIN, feature=END_USER_FEATURE), TENANT)
        with pytest.raises(NerUnavailableError):
            turn.redact_text("Nguyễn Văn Bách xin nghỉ phép")

    def test_the_store_can_require_ner_as_data(self, monkeypatch):
        """Policy is DATA: an admin turns it on per surface without a redeploy."""
        monkeypatch.setattr(
            redactor_mod, "_load_policy_from_store",
            lambda d, f: RedactionPolicy(domain=d, feature=f,
                                         ner_required=bool(d == "hr")))
        reg = PolicyRegistry.get_instance()
        assert reg.get("hr", "hr_full").ner_required is True
        assert reg.get("finance", "r4_anomaly").ner_required is False


# ── 4. held-out PII, written by an independent sub-worker (§7.3) ──────────────

def _load_heldout() -> dict:
    with HELDOUT_PATH.open(encoding="utf-8") as fh:
        return json.load(fh)


def _person_recall(cases, tenant_id: str) -> tuple[float, list[str]]:
    """Share of held-out person names that are masked; plus the ones that leaked."""
    leaked = [c["name"] for c in cases if c["name"] in _redact(c["text"], tenant_id)]
    return (len(cases) - len(leaked)) / len(cases), leaked


class TestHeldOutPii:
    def test_the_fixture_is_the_independent_set_it_claims_to_be(self):
        data = _load_heldout()
        assert data["_meta"]["counts"]["persons"] == len(data["persons"]) >= 40
        assert data["_meta"]["counts"]["places"] == len(data["places"]) >= 30
        assert data["_meta"]["counts"]["collisions"] >= 12
        assert all(c["name"] in c["text"] for c in data["persons"])
        assert all(c["place"] in c["text"] for c in data["places"])

    def test_person_name_recall_does_not_drop_when_the_gazetteer_is_on(self, db):
        """THE R-4 acceptance number. Baseline (no rows) vs after (33 units seeded)."""
        persons = _load_heldout()["persons"]
        before, leaked_before = _person_recall(persons, TENANT)

        gaz.seed_admin_area(db, TENANT)          # the province-level bootstrap
        db.commit()
        gaz.invalidate_gazetteer()
        assert len(gaz.gazetteer_for(TENANT)) == 33
        after, leaked_after = _person_recall(persons, TENANT)

        print(f"\nheld-out person recall: before={before:.4f} after={after:.4f} "
              f"(n={len(persons)}) leaked_before={leaked_before} "
              f"leaked_after={leaked_after}")
        assert after >= before, (before, after, leaked_after)
        assert set(leaked_after) <= set(leaked_before)

    def test_recall_on_the_one_word_collision_subset_does_not_drop(self, db):
        """The hard cases: people whose given name IS a one-word place word."""
        collisions = [c for c in _load_heldout()["persons"]
                      if c["collides_with_place_word"]]
        before, _ = _person_recall(collisions, TENANT)
        gaz.seed_admin_area(db, TENANT)
        db.commit()
        gaz.invalidate_gazetteer()
        after, leaked = _person_recall(collisions, TENANT)
        print(f"\ncollision subset recall: before={before:.4f} after={after:.4f} "
              f"(n={len(collisions)}) leaked={leaked}")
        assert after >= before, (before, after, leaked)

    def test_relaxing_to_a_one_word_allowlist_makes_the_held_out_leak(self, db, monkeypatch):
        """The INVERSE check R-4 asks for: "nới thành allowlist 1 từ ⇒ lọt tên người".

        MEASURED, not assumed. The shipped rule has TWO independent guards and the
        word floor is only one of them, so this test exercises the *actual* shortcut —
        a TOKEN-level allowlist, i.e. "spare the span if any of its words is a known
        place word" — which is what "widen the allowlist" means in practice. The
        held-out set then reports the leak.
        """
        collisions = [c for c in _load_heldout()["persons"]
                      if c["collides_with_place_word"]]
        given_names = sorted({c["name"].split()[-1] for c in collisions})
        gaz.seed_admin_area(db, TENANT, entries=tuple(given_names))
        db.commit()
        gaz.invalidate_gazetteer()
        strict_recall, _ = _person_recall(collisions, TENANT)
        assert strict_recall == pytest.approx(1.0), "the shipped rule must not leak"

        # The shortcut: match on ANY word of the span instead of the whole span, and
        # drop the ≥2-word floor so one-word rows enter the allowlist at all.
        monkeypatch.setattr(gaz, "MIN_PLACE_WORDS", 1)

        def _token_level_allows(self, value: str) -> bool:
            return any(gaz.fold(w) in self.terms for w in str(value or "").split())

        monkeypatch.setattr(gaz.PlaceGazetteer, "allows", _token_level_allows,
                            raising=True)
        gaz.invalidate_gazetteer()
        relaxed_recall, leaked = _person_recall(collisions, TENANT)
        print(f"\none-word token allowlist: recall {strict_recall:.4f} -> "
              f"{relaxed_recall:.4f}, leaked {len(leaked)}/{len(collisions)}: {leaked}")
        assert relaxed_recall < strict_recall
        assert leaked, "a 1-word allowlist must be caught leaking person names"

    def test_the_whole_span_rule_is_an_independent_second_guard(self, monkeypatch):
        """Found while measuring the inverse check — worth locking explicitly.

        Even with the ≥2-word floor removed entirely, so one-word rows DO enter the
        allowlist, the whole-span rule alone still refuses a person name
        (``fold("Nguyễn Văn An") != "an"``). Two independent guards — so "we only
        relaxed the word floor" is not a safe change either."""
        monkeypatch.setattr(gaz, "MIN_PLACE_WORDS", 1)
        g = gaz.PlaceGazetteer(TENANT, ("An", "Tân"))
        assert g.terms == frozenset({"an", "tan"})        # floor gone: rows are in
        assert g.allows("An") is True                     # the bare row matches
        assert g.allows("Nguyễn Văn An") is False         # whole span still refused
        assert g.allows("Trần Thị Tân") is False

    def test_the_gazetteer_measurably_stops_masking_covered_places(self, db, monkeypatch):
        """False-mask rate on the held-out places must FALL once rows exist.

        Reported, not asserted at 100%: ward/commune coverage is BU AF's catalogue
        deliverable, so the bootstrap only covers province-level mentions.

        Measures THIS (per-tenant DB) layer alone: since W3-fix2 the static non-PII
        gazetteer (``redactor_entities``) already keeps province names, so it is
        switched off here — otherwise ``before`` would include them too."""
        from services.runtime.ai import redactor_entities

        monkeypatch.setattr(redactor_entities, "is_non_pii_entity", lambda _v: False)
        places = _load_heldout()["places"]

        def _kept() -> list[str]:
            return [c["place"] for c in places if c["place"] in _redact(c["text"], TENANT)]

        before = _kept()
        gaz.seed_admin_area(db, TENANT)
        db.commit()
        gaz.invalidate_gazetteer()
        after = _kept()
        gained = sorted(set(after) - set(before))
        print(f"\nheld-out places kept: before={len(before)}/{len(places)} "
              f"after={len(after)}/{len(places)}; newly preserved by the "
              f"bootstrap: {gained}")
        assert len(after) > len(before), "the bootstrap must preserve something"
        assert set(before) <= set(after), "seeding must never mask MORE"
