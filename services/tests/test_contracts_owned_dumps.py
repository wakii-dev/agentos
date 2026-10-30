"""Python-owned contract files are produced by ``make contracts-gen`` (#1608).

``contracts/schemas/chat-card.schema.json`` is a dump of
``services/runtime/ai/chat_card_schema.chat_card_schema()``. It used to be dumped by
hand, so a feature that changed the owner (run-form ``file`` type, ``value_hints``)
left the published file — and every generated TS/Python/Rust client — behind, and
``make contracts-check`` could not see it. ``scripts/contracts/dump-owned.py`` now
writes every owned file inside ``gen.sh``, and ``check.sh`` drift-checks them.

Red when reverted: drop the dump step from gen.sh, the drift check from check.sh,
or the chat-card entry from ``OWNED``, and a test here fails.
"""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TOOLS = ROOT / "scripts" / "contracts"


def _dump_owned():
    spec = importlib.util.spec_from_file_location("contracts_dump_owned", TOOLS / "dump-owned.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def test_the_chat_card_schema_is_an_owned_dump():
    targets = {target for _, _, target in _dump_owned().OWNED}
    assert "contracts/schemas/chat-card.schema.json" in targets


def test_every_owned_file_is_byte_identical_to_its_owner():
    mod = _dump_owned()
    for owner, func, target in mod.OWNED:
        expected = mod.render(getattr(mod._load(owner), func)())
        published = (ROOT / target).read_text(encoding="utf-8")
        assert published == expected, (
            f"{target} is not the dump of {owner}::{func} — run `make contracts-gen`")


def test_gen_dumps_before_bundling_and_check_diffs_the_dumps():
    gen = (TOOLS / "gen.sh").read_text(encoding="utf-8")
    dump_at = gen.find('"$HERE/dump-owned.py"')
    assert dump_at != -1, "gen.sh no longer writes the Python-owned contract files"
    assert dump_at < gen.find('node "$HERE/bundle.mjs"'), (
        "owned dumps must be written before the bundle the clients are generated from")
    check = (TOOLS / "check.sh").read_text(encoding="utf-8")
    assert 'dump-owned.py" --list' in check and "git diff --exit-code -- $OWNED_DUMPS" in check


def test_list_mode_names_exactly_the_owned_targets(capsys):
    mod = _dump_owned()
    assert mod.main(["--list"]) == 0
    assert capsys.readouterr().out.split() == [target for _, _, target in mod.OWNED]


def test_the_pre_commit_gate_fires_on_every_owner():
    """Editing an owner (not contracts/) must still run `make contracts-check`."""
    hook = (ROOT / ".githooks" / "pre-commit").read_text(encoding="utf-8")
    line = next(ln for ln in hook.splitlines() if ln.startswith("STAGED_CONTRACTS="))
    for owner, _, _ in _dump_owned().OWNED:
        assert owner.replace(".", "\\.") in line, f"pre-commit [G] ignores owner {owner}"
