"""Sensitive-attribute check of ``scripts/pack_lint.py`` (factory Wave L — hr IR-5).

A usage of a definition that scores or selects people (``usages`` in
``_pack_lint_sensitive.json``) may not name a sensitive attribute — gender, age, birth
year, ethnicity, religion, marital status, pregnancy, health, region of origin, photo —
in the listed parameters: evidence columns, criterion columns / values / ids / reasons.
The definition already keeps only the declared evidence columns (structural
minimisation); WHICH columns is the author's choice, so lint refuses a sensitive one
before the pack reaches a DB (EU AI Act Annex III, Nghị định 13/2023).

The attribute list is DATA (``_pack_lint_sensitive.json``), never code. Matching is on
whole words of the text with diacritics folded and ``_`` / ``-`` as spaces, so a column
``nam_sinh`` matches "năm sinh" while ``so_nam_kinh_nghiem`` does not. A value bound at
run time (``${…}``) is outside what lint can see; the definition's minimisation still
applies there.
"""
from __future__ import annotations

import json
import re
import unicodedata
from functools import lru_cache
from pathlib import Path
from typing import Any, Iterator

from _pack_lint_checks import Finding, workflow_steps

RULES = Path(__file__).resolve().parent / "_pack_lint_sensitive.json"
CHECK = "sensitive_attribute"
_WORD = re.compile(r"[a-z0-9]+")


def words(text: str) -> tuple[str, ...]:
    """Lower-case ASCII words of ``text`` (Vietnamese diacritics folded, ``đ`` → ``d``)."""
    folded = unicodedata.normalize("NFD", str(text).lower().replace("đ", "d"))
    folded = "".join(c for c in folded if not unicodedata.combining(c))
    return tuple(_WORD.findall(folded))


@lru_cache(maxsize=4)
def load_rules(path: Path = RULES) -> tuple[dict[str, tuple[str, ...]], dict]:
    """``({definition: params}, {attribute: (phrase words, …)})``; a phrase with no word
    fails loud (a typo in the data must not silently disable the rule)."""
    doc = json.loads(path.read_text(encoding="utf-8"))
    usages = {str(k): tuple(map(str, v)) for k, v in (doc.get("usages") or {}).items()}
    attributes = {}
    for name, phrases in (doc.get("attributes") or {}).items():
        folded = tuple(words(p) for p in phrases)
        if not folded or not all(folded):
            raise ValueError(f"{path.name}: attribute {name!r} has an empty phrase")
        attributes[str(name)] = folded
    if not usages or not attributes:
        raise ValueError(f"{path.name}: usages and attributes must not be empty")
    return usages, attributes


def _strings(value: Any, path: str) -> Iterator[tuple[str, str]]:
    if isinstance(value, dict):
        for k, v in value.items():
            yield from _strings(v, f"{path}.{k}")
    elif isinstance(value, list):
        for i, v in enumerate(value):
            yield from _strings(v, f"{path}[{i}]")
    elif isinstance(value, str) and not value.startswith("${"):
        yield path, value


def _hits(text: str, attributes: dict) -> list[str]:
    have = words(text)
    return sorted(name for name, phrases in attributes.items()
                  if any(have[i:i + len(p)] == p for p in phrases
                         for i in range(len(have) - len(p) + 1)))


def _feeders(steps: list, scorer_ids: set[str]) -> set[str]:
    """Ids of every step upstream of a scorer (``depends_on`` closure) — the data a scorer
    can see comes only through them (senior review 2026-10-25: a select alias
    ``{"field": "gioi_tinh", "as": "c7"}`` upstream used to slip past the scorer check)."""
    deps = {str(s.get("id")): [str(d) for d in s.get("depends_on") or []]
            for s in steps if isinstance(s, dict)}
    seen: set[str] = set()
    todo = [d for sid in scorer_ids for d in deps.get(sid, [])]
    while todo:
        cur = todo.pop()
        if cur not in seen:
            seen.add(cur)
            todo.extend(deps.get(cur, []))
    return seen


def check_sensitive_attributes(workflow: dict, where: str,
                               rules: Path = RULES) -> list[Finding]:
    """A finding per parameter text of a listed usage — or of ANY step feeding it (its
    ``depends_on`` ancestors: extract fields, column selects, derivations) — that names a
    sensitive attribute. Steps AFTER the scorer (the disparity measurement) may name the
    monitoring group: that is what the follow-up measures."""
    usages, attributes = load_rules(rules)
    steps = workflow_steps(workflow)
    scorers = {str(s.get("id")) for s in steps if isinstance(s, dict)
               and str((s.get("skill_ref") or {}).get("skill_id")) in usages}
    feeders = _feeders(steps, scorers)
    out = []
    for i, step in enumerate(steps):
        if not isinstance(step, dict):
            continue
        params = usages.get(str((step.get("skill_ref") or {}).get("skill_id")))
        if params is not None:
            texts = [(n, (step.get("params") or {}).get(n)) for n in params]
        elif str(step.get("id")) in feeders:
            texts = list((step.get("params") or {}).items())
        else:
            continue
        for name, value in texts:
            for at, text in _strings(value, f"{where}.steps[{i}].params.{name}"):
                found = _hits(text, attributes)
                if found:
                    out.append(Finding(CHECK, at, f"{text!r} names a sensitive attribute "
                                       f"({', '.join(found)}) — a scorer may not see or "
                                       "test it, nor any step feeding it; use job-related "
                                       "evidence only"))
    return out


__all__ = ["CHECK", "RULES", "check_sensitive_attributes", "load_rules", "words"]
