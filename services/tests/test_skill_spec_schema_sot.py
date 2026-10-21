"""Skill-spec schema single-source guards (TD-0392, TD-0445 parity half, TD-0572 schema half).

* TD-0392 — the runtime schemas carry the v3 ``https://agentos/`` ``$id`` (the
  relative ``$ref`` from skill_spec → operation_kinds resolves against it, so both
  move together and the cross-file ref must still resolve).
* TD-0445 — the runtime still loads its own copy (``contracts/`` is not COPY-ed into
  the api/worker images, so it cannot load the contract file yet). Until the copies
  are merged this parity test pins that the contract and the runtime copy describe
  the SAME skill spec: identical after resolving local ``$defs`` and dropping prose,
  except ``operations[]`` (contract = open ``{kind}``, the catalog is validated
  server-side; runtime = ``$ref`` into operation_kinds.schema.json).
* TD-0572 — ``provenance.synth`` (the composer's stamp, ``_reground_ops.SYNTH_KEY``)
  is described in the op schema, so a real stamp validates and a malformed one fails.
"""
from __future__ import annotations

import copy
import json
from pathlib import Path

from services.runtime.specs.validator import _structural_errors

_ROOT = Path(__file__).resolve().parents[2]
_RUNTIME_DIR = _ROOT / "services/runtime/specs/schemas"
_CONTRACT = _ROOT / "contracts/schemas/skill-spec.schema.json"
_FIXTURE = Path(__file__).parent / "fixtures" / "an_khoa_skill_spec.json"
_PROSE = {"description", "title", "$id", "$schema", "$comment", "examples", "$defs"}


def _load(p: Path) -> dict:
    return json.loads(p.read_text(encoding="utf-8"))


def _resolved(node, root):
    """Inline local ``#/...`` refs and drop prose keys — the validation-relevant shape."""
    if isinstance(node, dict):
        ref = node.get("$ref")
        if isinstance(ref, str) and ref.startswith("#/"):
            target = root
            for part in ref[2:].split("/"):
                target = target[part]
            merged = {**target, **{k: v for k, v in node.items() if k != "$ref"}}
            return _resolved(merged, root)
        return {k: _resolved(v, root) for k, v in node.items() if k not in _PROSE}
    if isinstance(node, list):
        return [_resolved(v, root) for v in node]
    return node


def test_runtime_schema_ids_are_v3() -> None:
    for name in ("skill_spec.schema.json", "operation_kinds.schema.json"):
        sid = _load(_RUNTIME_DIR / name)["$id"]
        assert sid == f"https://agentos/specs/{name}", sid


def test_cross_file_operation_ref_still_resolves() -> None:
    spec = _load(_FIXTURE)
    assert _structural_errors(spec) == []
    bad = copy.deepcopy(spec)
    bad["operations"][0]["kind"] = "frobnicate"  # only caught via the cross-file $ref
    assert any(e.path.startswith("operations/0") for e in _structural_errors(bad))


def test_contract_and_runtime_skill_spec_schemas_agree() -> None:
    contract, runtime = _load(_CONTRACT), _load(_RUNTIME_DIR / "skill_spec.schema.json")
    c, r = _resolved(contract, contract), _resolved(runtime, runtime)
    c_ops = c["properties"].pop("operations")
    r_ops = r["properties"].pop("operations")
    assert c == r, "contract and runtime skill-spec schemas drifted (outside operations[])"
    assert r_ops["items"] == {"$ref": "operation_kinds.schema.json#/$defs/operation"}
    assert c_ops["items"]["required"] == ["kind"]
    assert {k: v for k, v in c_ops.items() if k != "items"} == {
        k: v for k, v in r_ops.items() if k != "items"
    }


def test_op_schema_describes_provenance_synth() -> None:
    from services.runtime.ai._reground_ops import SYNTH_KEY, synth_provenance

    op_props = _load(_RUNTIME_DIR / "operation_kinds.schema.json")["$defs"]["operation"]["properties"]
    synth = op_props["provenance"]["properties"][SYNTH_KEY]
    assert set(synth["properties"]) == {"by", "params_hash"}

    spec = _load(_FIXTURE)
    op = spec["operations"][0]
    op["provenance"] = synth_provenance(op.get("provenance"), op.get("params"))
    assert _structural_errors(spec) == []  # a real composer stamp validates

    op["provenance"][SYNTH_KEY] = "composer"  # malformed stamp must fail loud
    assert any(e.path == "operations/0/provenance/synth" for e in _structural_errors(spec))
