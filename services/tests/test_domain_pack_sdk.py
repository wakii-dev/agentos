"""Tests for Domain Pack SDK — core, validators, lifecycle, cli."""
import json
import pytest
from pathlib import Path
from services.sdk.domain_pack.core import DomainPack
from services.sdk.domain_pack.validators import validate_pack
from services.sdk.domain_pack.lifecycle import PackLifecycle, PackState, InvalidTransitionError
from services.sdk.domain_pack.cli import scaffold, validate


class TestCore:
    def test_create_pack(self):
        p = DomainPack(name="test", version="1.0", vertical="finance")
        assert p.name == "test"

    def test_to_dict(self):
        p = DomainPack(name="x", version="1.0", vertical="hr")
        d = p.to_dict()
        assert d["name"] == "x" and d["vertical"] == "hr"

    def test_from_dict(self):
        p = DomainPack.from_dict({"name": "a", "version": "1", "vertical": "v"})
        assert p.name == "a"


class TestValidators:
    def test_valid_pack(self):
        p = DomainPack(name="ok", version="1.0", vertical="fin",
                       redactor={"patterns": ["\\d+"]}, templates=[{"nodes": [], "edges": []}])
        assert validate_pack(p) == []

    def test_missing_name(self):
        p = DomainPack(name="", version="1.0", vertical="x")
        errors = validate_pack(p)
        assert any("name" in e.field for e in errors)

    def test_missing_version(self):
        p = DomainPack(name="x", version="", vertical="x")
        assert any("version" in e.field for e in validate_pack(p))

    def test_duplicate_rbac_roles(self):
        p = DomainPack(name="x", version="1", vertical="v", rbac_roles=["a", "a"])
        assert any("rbac_roles" in e.field for e in validate_pack(p))

    def test_invalid_redactor(self):
        p = DomainPack(name="x", version="1", vertical="v", redactor={"foo": "bar"})
        assert any("redactor" in e.field for e in validate_pack(p))

    def test_invalid_step_kind(self):
        p = DomainPack(name="x", version="1", vertical="v",
                       redactor={"patterns": []},
                       templates=[{"nodes": [{"id": "1", "type": "INVALID"}], "edges": []}])
        assert any("templates" in e.field for e in validate_pack(p))

    def test_valid_step_kinds(self):
        p = DomainPack(name="x", version="1", vertical="v",
                       redactor={"patterns": []},
                       templates=[{"nodes": [{"id": "1", "type": "transform"}], "edges": []}])
        assert validate_pack(p) == []


class TestLifecycle:
    def test_initial_state(self):
        lc = PackLifecycle(pack_name="test")
        assert lc.state == PackState.DRAFT

    def test_valid_transition(self):
        lc = PackLifecycle(pack_name="test")
        lc.transition("testing")
        assert lc.state == PackState.TESTING

    def test_invalid_transition(self):
        lc = PackLifecycle(pack_name="test")
        with pytest.raises(InvalidTransitionError):
            lc.transition("published")

    def test_full_lifecycle(self):
        lc = PackLifecycle(pack_name="test")
        lc.transition("testing")
        lc.transition("review")
        lc.transition("published")
        assert lc.state == PackState.PUBLISHED

    def test_can_transition(self):
        lc = PackLifecycle(pack_name="test")
        assert lc.can_transition("testing")
        assert not lc.can_transition("published")

    def test_history_tracked(self):
        lc = PackLifecycle(pack_name="test")
        lc.transition("testing")
        assert len(lc.history) == 1


class TestCLI:
    def test_scaffold(self, tmp_path):
        out = scaffold("my_pack", "finance", str(tmp_path))
        assert (out / "pack.json").exists()
        assert (out / "__init__.py").exists()
        data = json.loads((out / "pack.json").read_text())
        assert data["name"] == "my_pack"
        assert data["vertical"] == "finance"

    def test_validate_valid(self, tmp_path):
        scaffold("good", "hr", str(tmp_path))
        errors = validate(str(tmp_path / "good"))
        assert errors == []
