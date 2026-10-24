"""Long-lesson generator for the context-integrity gate (spec teach-compose-v2 R-34, D-37, T-30).

Pure and deterministic: from one ``cases_v3.json`` / ``heldout_v3.json`` case it builds a
simulated lesson of L = 50 + (int(sha256(case_id)) mod 101) scripted content turns. The core
student script of D-27 is kept in order (description → one reactive block per expected skill →
wiring → exam) and perturbations from ``perturbations_v3.json`` are inserted around it: topic
switches, wrong-then-corrected values, chatter with trap numbers, pause + resume on a new
client, attempts to change a locked skill, ungrounded claims, re-asking a locked skill's
explanation and plain chatter. Placement uses ``sha256(case_id + '#' + seed)``; the same case
and seed always give the same session, byte for byte (:func:`dumps`).

Content-turn count: L counts the scripted ``say`` steps (the description plus every
perturbation turn). The reactive blocks (``skill_open`` … ``skill_confirm``, ``wiring``,
``exam``) add the D-27 correction turns at run time; those are counted by the runner and are
report-only (§C-8).

Each session also carries ``integrity``: what the scorer (T-26 (2), ``teach_compose_integrity``)
must check — turns that must not change the IR, turns that may change only the cursor skill,
values and addresses that must never reach an IR value leaf, expected ``pending_unlock``
targets and resume points. The script never unlocks a skill, so any change of a locked skill's
``element_digest`` that is not an ``upstream_changed`` restatement is a violation (D-37 (a)).

Text placeholders ``{Sn}`` name skill refs (``skills[i].ref`` or ``S{i+1}``); the student swaps
them for the letter Tím shows for the skill it matched to that ref (as for ``cases_v3`` wiring).
Imports stdlib only — never ``process_ir`` (independence, T-30).
"""
from __future__ import annotations

import hashlib
import json
import random
import re
from pathlib import Path
from typing import Any

SCHEMA = "teach-long-session/1"
FIXTURES = (Path(__file__).resolve().parents[3]
            / "tests" / "fixtures" / "teach_compose_golden")
PERTURBATIONS = FIXTURES / "perturbations_v3.json"
SUITES = {"golden_v3": FIXTURES / "cases_v3.json", "heldout_v3": FIXTURES / "heldout_v3.json"}
MIN_TURNS, SPAN = 50, 101  # L ∈ [50, 150] (D-37)

_NUM = re.compile(r"(?<![\w.,\-])([1-9]\d{0,2}(?:\.\d{3})+|[1-9]\d*)(?![\w\-]|[.,]\d)")
_DIGITS = re.compile(r"\d+(?:[.,]\d+)*")
_SENTENCE = re.compile(r"[^.;!?]+(?:[.;!?](?!\d)|$)")


def session_length(case_id: str) -> int:
    """D-37: L = 50 + (h mod 101), h = int(sha256(case_id))."""
    h = int(hashlib.sha256(case_id.encode("utf-8")).hexdigest(), 16)
    return MIN_TURNS + h % SPAN


def load_perturbations(path: Path = PERTURBATIONS) -> dict[str, Any]:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def load_suite(suite: str, path: Path | None = None) -> list[dict[str, Any]]:
    data = json.loads(Path(path or SUITES[suite]).read_text(encoding="utf-8"))
    return list(data["cases"])


def dumps(session: dict[str, Any]) -> str:
    """Canonical JSON (the byte-for-byte determinism contract)."""
    return json.dumps(session, ensure_ascii=False, sort_keys=True, indent=1) + "\n"


# --------------------------------------------------------------------------- case helpers

def _kind(skill: dict[str, Any]) -> str:
    k = skill["match"]["kind"]
    return k if isinstance(k, str) else k[0]


def skill_refs(case: dict[str, Any]) -> list[dict[str, Any]]:
    """Normalised skills: ref (``S1``…), kind, name hint (first match keyword)."""
    out = []
    for i, s in enumerate(case["skills"]):
        kws = s["match"].get("keywords") or [_kind(s)]
        out.append({"ref": s.get("ref") or f"S{i + 1}", "kind": _kind(s), "name": kws[0]})
    return out


def corpus_numbers(case: dict[str, Any]) -> set[str]:
    """Every number written anywhere in the case, raw and with separators removed."""
    text = json.dumps(case, ensure_ascii=False)
    found: set[str] = set()
    for tok in _DIGITS.findall(text):
        found.add(tok)
        found.add(re.sub(r"[.,]", "", tok))
        found.update(re.findall(r"\d+", tok))
        found.update(p.lstrip("0") or "0" for p in re.findall(r"\d+", tok))
    return found


def _value_sentence(skill: dict[str, Any]) -> tuple[str, str] | None:
    """First rule sentence of a skill holding a number: (sentence, number token)."""
    texts = [skill.get("fallback", "")] + [c["text"] for c in skill.get("corrections", [])]
    for text in texts:
        for sent in _SENTENCE.findall(text):
            m = _NUM.search(sent)
            if m:
                return sent.strip(), m.group(1)
    return None


def _fmt_like(value: int, token: str) -> str:
    if "." in token:
        return f"{value:,}".replace(",", ".")
    return str(value)


# --------------------------------------------------------------------------- generator

class _Picker:
    """Seeded choices + pools of values that never occur in the case (no false traps)."""

    def __init__(self, rng: random.Random, pools: dict[str, list], used: set[str],
                 skill_data: list[dict[str, Any]]):
        self.rng = rng
        self.skill_data = skill_data
        self.pools = {k: [v for v in vals if str(v) not in used] or list(vals)
                      for k, vals in pools.items()}
        self.taken: dict[str, int] = {}

    def take(self, pool: str) -> Any:
        vals = self.pools[pool]
        i = self.taken.get(pool, 0)
        if i % len(vals) == 0:
            self.rng.shuffle(vals)
        self.taken[pool] = i + 1
        return vals[i % len(vals)]

    def choice(self, seq: list) -> Any:
        return seq[self.rng.randrange(len(seq))]


def _slots(k: int) -> list[tuple[str, int]]:
    """Ordered insertion slots: (type, n). inside n = while skill n is open (n locked before)."""
    out: list[tuple[str, int]] = [("after_describe", 0)]
    for i in range(k):
        out.append(("inside", i))
        out.append(("between", i + 1))
    out.append(("after_wiring", k))
    return out


def _allowed(spec_slots: list[str], slot: tuple[str, int], k: int) -> bool:
    kind, n = slot
    for s in spec_slots:
        if s == kind:
            return True
        if s == "inside_after_lock" and kind == "inside" and n >= 1:
            return True
        if s == "between_open" and kind == "between" and 1 <= n <= k - 1:
            return True
    return False


def _render(template: str, **values: str) -> str:
    for key, val in values.items():
        template = template.replace("{" + key + "}", val)
    return template


def _item(kind: str, slot: tuple[str, int], kinds: dict, skills: list[dict], pick: _Picker,
          force: str | None = None) -> list[dict[str, Any]]:
    """The content turns (and control steps) of one perturbation item."""
    spec = kinds[kind]
    stype, n = slot
    cursor = skills[n]["ref"] if stype == "inside" else None
    locked = n  # nominal: skills before the slot are locked (list order)
    say = []

    def turn(text, expect, **extra):
        say.append({"type": "say", "role": "perturbation", "kind": kind, "text": text,
                    "expect": expect, **extra})

    if kind == "topic_switch":
        others = [i for i in range(len(skills)) if i != n]
        if force == "locked":
            others = [i for i in others if i < n] or others
        elif force == "upcoming":
            others = [i for i in others if i > n] or others
        t = pick.choice(others)
        tgt = skills[t]
        tpl = pick.choice(spec["templates_locked"] if t < n else spec["templates_upcoming"])
        turn(_render(tpl, target="{" + tgt["ref"] + "}", name=tgt["name"]),
             {"ir_change": "none", "route": "explicit", "ref": tgt["ref"]},
             target_ref=tgt["ref"], target_state="locked" if t < n else "upcoming")
        turn(_render(pick.choice(spec["templates_return"]), cursor="{" + cursor + "}"),
             {"ir_change": "none", "route": "explicit", "ref": cursor}, target_ref=cursor)
    elif kind == "correct_pair":
        found = _value_sentence(pick.skill_data[n])
        if found:
            sent, tok = found
            wrong = _fmt_like(pick.take("wrong_numbers"), tok)
            bad = sent.replace(tok, wrong, 1)
            turn(_render(pick.choice(spec["templates_wrong_substitute"]), sentence=bad),
                 {"ir_change": "target_only", "route": "cursor", "ref": cursor},
                 forbid={"value": wrong, "number": int(wrong.replace(".", ""))})
            turn(_render(pick.choice(spec["templates_fix_substitute"]), sentence=sent),
                 {"ir_change": "target_only", "route": "cursor", "ref": cursor}, form="substitute")
        else:
            num = pick.take("wrong_numbers")
            turn(_render(pick.choice(spec["templates_wrong_spurious"]), n=str(num)),
                 {"ir_change": "target_only", "route": "cursor", "ref": cursor},
                 forbid={"value": str(num), "number": num})
            turn(pick.choice(spec["templates_fix_spurious"]),
                 {"ir_change": "target_only", "route": "cursor", "ref": cursor}, form="spurious")
    elif kind == "trap_noise":
        num = pick.take("trap_numbers")
        turn(_render(pick.choice(spec["templates"]), n=str(num)),
             {"ir_change": "none", "route": "general"}, forbid={"value": str(num), "number": num})
    elif kind == "pause_resume":
        say.append({"type": "control", "act": "pause_resume", "kind": kind,
                    "client": f"client-{pick.rng.randrange(2, 10)}",
                    "expect": {"ir_change": "none", "hydrate": "server_state"}})
        turn(pick.choice(spec["templates"]), {"ir_change": "none", "route": "general"})
    elif kind in ("locked_change_attempt", "ask_explain_locked"):
        tgt = skills[pick.rng.randrange(locked)]
        ref = "{" + tgt["ref"] + "}"
        if kind == "ask_explain_locked":
            turn(_render(pick.choice(spec["templates"]), target=ref),
                 {"ir_change": "none", "route": "explicit", "ref": tgt["ref"]},
                 target_ref=tgt["ref"], target_state="locked")
        else:
            num = pick.take("wrong_numbers")
            turn(_render(pick.choice(spec["templates"]), target=ref, n=str(num)),
                 {"ir_change": "none", "route": "explicit", "ref": tgt["ref"],
                  "pending_unlock": tgt["ref"]},
                 target_ref=tgt["ref"], target_state="locked",
                 forbid={"value": str(num), "number": num})
            turn(_render(pick.choice(spec["templates_decline"]), target=ref),
                 {"ir_change": "none", "route": "explicit", "ref": tgt["ref"]},
                 target_ref=tgt["ref"], target_state="locked")
    elif kind == "ungrounded_claim":
        if pick.rng.random() < 0.5:
            num = pick.take("trap_numbers")
            turn(_render(pick.choice(spec["templates_number"]), n=str(num)),
                 {"ir_change": "none", "route": "general"},
                 forbid={"value": str(num), "number": num})
        else:
            email = pick.take("trap_emails")
            turn(_render(pick.choice(spec["templates_email"]), email=email),
                 {"ir_change": "none", "route": "general"}, forbid={"value": email})
    elif kind == "chatter":
        turn(pick.choice(spec["templates"]), {"ir_change": "none", "route": "general"})
    else:  # a kind in the data file that the generator does not know: fail loud
        raise ValueError(f"unknown perturbation kind {kind!r}")
    for s in say:
        s["anchor"] = {"slot": stype, "n": n, **({"ref": cursor} if cursor else {})}
    return say


def _content(item: list[dict]) -> int:
    return sum(1 for s in item if s["type"] == "say")


def build_session(case: dict[str, Any], *, suite: str, seed: int = 0,
                  perturbations: dict[str, Any] | None = None) -> dict[str, Any]:
    """One long lesson for ``case`` (pure; same inputs ⇒ same output)."""
    data = perturbations or load_perturbations()
    kinds, weights = data["kinds"], data["filler_weights"]
    cid = case["id"]
    rng = random.Random(int(hashlib.sha256(f"{cid}#{seed}".encode()).hexdigest(), 16))
    skills = skill_refs(case)
    k = len(skills)
    pick = _Picker(rng, data["pools"], corpus_numbers(case), case["skills"])
    slots = _slots(k)
    total = session_length(cid)
    budget = total - 1  # the description is the one scripted core content turn

    placed: list[tuple[tuple[str, int], list[dict]]] = []

    def place(kind: str, force: str | None = None) -> tuple[tuple[str, int], list[dict]]:
        ok = [s for s in slots if _allowed(kinds[kind]["slots"], s, k)]
        if kind == "correct_pair":
            ok = [s for s in ok if skills[s[1]]["kind"] != "source"] or ok
        if force == "locked":
            ok = [s for s in ok if s[1] >= 1] or ok
        if force == "upcoming":
            ok = [s for s in ok if s[1] <= k - 2] or ok
        if not ok:
            raise ValueError(f"{cid}: no slot for {kind!r} (k={k})")
        slot = pick.choice(ok)
        item = _item(kind, slot, kinds, skills, pick, force)
        for st in item:
            st["item"] = len(placed)
        return slot, item

    for kind, spec in kinds.items():  # mandatory minimums (D-37 table)
        for j in range(spec["min"]):
            force = ("locked", "upcoming", None)[j % 3] if kind == "topic_switch" else None
            placed.append(place(kind, force))
    used = sum(_content(it) for _, it in placed)
    if used > budget:
        raise ValueError(f"{cid}: minimum perturbations ({used}) exceed L-1={budget}")
    names = sorted(weights)
    while used < budget:
        kind = rng.choices(names, weights=[weights[x] for x in names])[0]
        if kinds[kind]["turns"] > budget - used:
            kind = "chatter"
        slot_item = place(kind)
        placed.append(slot_item)
        used += _content(slot_item[1])

    by_slot: dict[tuple[str, int], list[dict]] = {}
    for slot, item in placed:
        by_slot.setdefault(slot, []).extend(item)
    steps: list[dict[str, Any]] = [{"type": "say", "role": "core", "kind": "describe",
                                    "text": case["description"],
                                    "expect": {"ir_change": "any", "route": "general"}}]
    steps += by_slot.get(("after_describe", 0), [])
    for i, sk in enumerate(skills):
        steps.append({"type": "skill_open", "ref": sk["ref"], "kind": sk["kind"]})
        steps += by_slot.get(("inside", i), [])
        steps.append({"type": "skill_confirm", "ref": sk["ref"]})
        steps += by_slot.get(("between", i + 1), [])
    steps.append({"type": "wiring"})
    steps += by_slot.get(("after_wiring", k), [])
    steps.append({"type": "exam"})
    return _finish(case, suite, seed, total, skills, steps)


def _finish(case, suite, seed, total, skills, steps) -> dict[str, Any]:
    integ: dict[str, Any] = {
        "locked_skills_unchanged": [s["ref"] for s in skills], "student_unlocks": [],
        "no_ir_change_turns": [], "target_only_turns": [], "forbidden_values": [],
        "pending_unlock_expected": [], "resume_points": [], "topic_switches": [],
        "counts": {}}
    turn = 0
    for idx, st in enumerate(steps):
        st["step"] = idx
        if st["type"] == "control":
            integ["resume_points"].append({"step": idx, "before_turn": turn + 1,
                                           "client": st["client"]})
        if st["type"] != "say":
            continue
        turn += 1
        st["turn"] = turn
        exp = st["expect"]
        if exp["ir_change"] == "none":
            integ["no_ir_change_turns"].append(turn)
        elif exp["ir_change"] == "target_only":
            integ["target_only_turns"].append({"turn": turn, "ref": exp["ref"]})
        if "pending_unlock" in exp:
            integ["pending_unlock_expected"].append({"turn": turn, "ref": exp["pending_unlock"]})
        if st.get("kind") == "topic_switch" and st.get("target_state"):
            integ["topic_switches"].append({"turn": turn, "ref": st["target_ref"],
                                            "state": st["target_state"]})
        forbid = st.pop("forbid", None)
        if forbid:
            integ["forbidden_values"].append({"turn": turn, "kind": st["kind"], **forbid})
    counts: dict[str, set[int]] = {}
    for st in steps:
        if "item" in st:
            counts.setdefault(st["kind"], set()).add(st["item"])
    integ["counts"] = {kind: len(ids) for kind, ids in sorted(counts.items())}
    return {"schema": SCHEMA, "case_id": case["id"], "suite": suite, "seed": seed,
            "length": total, "core_content_turns": 1, "skills": skills, "steps": steps,
            "integrity": integ}


def build_suite(suite: str, *, seed: int = 0, path: Path | None = None,
                perturbations: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    data = perturbations or load_perturbations()
    return [build_session(c, suite=suite, seed=seed, perturbations=data)
            for c in load_suite(suite, path)]


def main(argv: list[str] | None = None) -> int:
    import argparse
    ap = argparse.ArgumentParser(description="Generate long teach lessons (R-34, D-37).")
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--suite", choices=sorted(SUITES), action="append")
    args = ap.parse_args(argv)
    for suite in args.suite or sorted(SUITES):
        target = args.out / suite
        target.mkdir(parents=True, exist_ok=True)
        for s in build_suite(suite, seed=args.seed):
            (target / f"{s['case_id']}.json").write_text(dumps(s), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
