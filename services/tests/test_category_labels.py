"""Tests for editable category (Phòng/Department) display labels + bilingual
skill_type (Tổ/Team) labels — spec ``intake-opchain-ux`` R-7.

The skill_type CATEGORY now carries editable VN/EN display labels (a label SoT,
mirroring the skill_type label), and every skill_type carries an EN label
(``display_name_en``) in addition to its VN ``display_name``. These pin:
  * every code-declared category has a non-empty VN + EN label (fail-closed);
  * the getter is fail-safe (unknown id → id, unknown locale → EN);
  * the seed/store/registry project ``label_en`` for every skill_type.
"""
from __future__ import annotations

import services.runtime.skill_types as at
from services.runtime.skill_types import category_labels as cl
from services.runtime.skill_types.skill_type_seed import skill_type_seed_rows


class TestCategoryLabelCompleteness:
    def test_every_category_has_vi_and_en_label(self):
        """Fail-closed: no category id may exist without both labels."""
        labelled = {row["id"] for row in cl.list_category_labels()}
        for cid in at.CATEGORIES:
            assert cid in labelled, f"category '{cid}' has no label"
            assert cl.get_category_label(cid, "vi"), f"empty VI label for {cid}"
            assert cl.get_category_label(cid, "en"), f"empty EN label for {cid}"

    def test_no_label_for_unknown_category_id(self):
        """A label row for a category not in CATEGORIES would crash import — so
        every labelled id must be a real category."""
        known = set(at.CATEGORIES)
        for row in cl.list_category_labels():
            assert row["id"] in known, f"label for unknown category {row['id']!r}"

    def test_list_follows_canonical_order(self):
        """list_category_labels() preserves the pipeline-stage CATEGORIES order."""
        ids = [row["id"] for row in cl.list_category_labels()]
        assert ids == [c for c in at.CATEGORIES if c in ids]


class TestGetCategoryLabel:
    def test_vi_and_en_differ_and_resolve(self):
        assert cl.get_category_label("transform", "vi") == "Chuẩn hoá"
        assert cl.get_category_label("transform", "en") == "Transform"

    def test_default_locale_is_vi(self):
        assert cl.get_category_label("assess") == cl.get_category_label("assess", "vi")

    def test_unknown_category_falls_back_to_id(self):
        """FAIL-SAFE: a label is a display affordance — never raises."""
        assert cl.get_category_label("does_not_exist", "vi") == "does_not_exist"
        assert cl.get_category_label("does_not_exist", "en") == "does_not_exist"

    def test_unknown_locale_falls_back_to_en(self):
        assert cl.get_category_label("ingest", "ja") == cl.get_category_label("ingest", "en")

    def test_get_category_meta(self):
        meta = cl.get_category_meta("output")
        assert meta == {"label_vi": "Kết xuất", "label_en": "Output"}
        assert cl.get_category_meta("nope") is None


class TestSkillTypeEnLabel:
    def test_every_skill_type_has_en_label_in_registry(self):
        """R-7: ``display_name_en`` is present + non-empty on every registered type."""
        for t in at.list_skill_types():
            assert t.get("display_name_en"), f"{t['type_id']} missing display_name_en"

    def test_skill_type_label_getter_vi_en(self):
        # vi = the VN display_name; en = the English counterpart, and they differ
        # for a VN-named skill_type.
        assert at.get_skill_type_label("reconcile", "vi") == "Đối soát"
        assert at.get_skill_type_label("reconcile", "en") == "Reconcile"

    def test_skill_type_label_unknown_locale_falls_back_to_vi(self):
        assert at.get_skill_type_label("transform", "ja") == at.get_skill_type_label("transform", "vi")

    def test_seed_rows_carry_label_en(self):
        """The seed (and thus the store + migration) projects label_en per row."""
        rows = {r["type_id"]: r for r in skill_type_seed_rows()}
        assert rows  # non-empty
        for type_id, row in rows.items():
            assert row.get("label_en"), f"seed row {type_id} missing label_en"
        # a known EN label is materialised, not just the VN fallback
        assert rows["fetch"]["label_en"] == "Collect data"
