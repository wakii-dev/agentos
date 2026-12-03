"""Identifier grounding of a generated text (``llm_generate`` param ``ground_identifiers``, #2570).

A model that copies a long number out of the data it was given may drop or add a digit
(``…0222234`` copied as ``…022234``) and the text reaches a person as if it were true. This
module is the ONE deterministic check: every identifier in the generated text must be
found, verbatim, in what the model was given (the leaf values of the prompt data plus the
fixed prompt text). It is generic — no use-case, tenant or field name.

Rule (one ``canon()`` for BOTH sides: NFKC, zero-width / soft-hyphen removed, dash variants
folded to ``-``):

* **Digit identifiers** — a *chain* is digit groups joined by exactly one of ``[ .,-]``. A
  chain is checked when some group has >= ``MIN_DIGITS`` digits or the joining rule yields
  a token >= ``MIN_DIGITS``. The joining rule: ``' ' . ,`` join when the next group has >= 3
  digits and (the current block has >= 3 digits or the next group has exactly 3); ``-`` joins
  only inside a run of groups joined by ``-`` alone (a space cuts the run) of >= 3 groups, >= 9
  digits and no group > 4 digits, never for a date-shaped run (``26-11-2026``, ``2026-11-26``
  stay dates, with or without a time after them). Dates, versions, times and amounts under 5 digits are never candidates.
* **Any grounded reading passes** (in doubt, do not block): the chain is accepted when SOME
  split of it into runs of consecutive groups makes every run, squashed, a >= 5 digit token of
  the source; at most one short (< 5 digits) group may stand alone at each end of the chain
  (except the ``.000`` tail of ``1.500.000.000``). Maximal tokens are compared as whole
  strings (22 digits is not "in" 23 digits).
* **Codes** — letters + digits (``[A-Za-z]{1,8}[-_]?\\d{3,}(-\\d+)*``) must equal, ignoring
  ``-_ `` and case, a code of the same shape in the source.

Accepted limits (stated in the op spec, not hidden): chains with no group >= 5 digits whose
joining rule gives no token >= 5 are not checked (phones written in groups of 2 digits);
same digits regrouped differently are the same identifier; one source-grounded block plus a
short group at the edge passes; codes cover 1-8 letters + >= 3 digits; a rewrite to another
form (``+84909123456`` for ``0909123456``, ``250k`` for ``250000``) is dropped although true.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable
from typing import Any, NamedTuple

import pandas as pd

MIN_DIGITS = 5
MAX_GROUPS = 40  # above this a chain is only checked by the joining rule (bounds the DP)

_ZERO_WIDTH = dict.fromkeys(map(ord, (
    "\u200b\u200c\u200d\u200e\u200f\u202a\u202b\u202c\u202d\u202e\u2060\ufeff\u00ad")))
_DASHES = dict.fromkeys(map(ord, "‐‑‒–—―−"), "-")
_CHAIN = re.compile(r"\d+(?:[ .,\-]\d+)*")
_SEP = re.compile(r"[ .,\-]")
_CODE = re.compile(r"(?<!\w)[A-Za-z]{1,8}[-_]?\d{3,}(?:-\d+)*(?!\w)")
_CODE_SRC = re.compile(r"(?<!\w)[A-Za-z]{1,8}[-_ ]?\d{3,}(?:-\d+)*(?!\w)")
_REF = re.compile(r"\$\{([^}]+)\}")


class Finding(NamedTuple):
    """One identifier of the text that the source does not have. ``value`` stays in
    memory for tests; callers log ``kind`` and ``len(value)`` only (no ticket text)."""

    kind: str  # "digits" | "code"
    value: str


def canon(text: Any) -> str:
    """The single normal form both the source and the generated text are read in."""
    return unicodedata.normalize("NFKC", str(text)).translate(_ZERO_WIDTH).translate(_DASHES)


def _groups(chain: str) -> tuple[list[str], list[str]]:
    return _SEP.split(chain), _SEP.findall(chain)


def _dash_runs(groups: list[str], seps: list[str]) -> list[bool]:
    """Per join position: does the maximal run of groups connected by ``-`` ONLY around it
    pass the dash rule? A run is cut at every other separator, so a group that follows a space
    (the ``14`` of ``26-11-2026 14:35``) never counts. Rule: >= 3 groups, >= 9 digits, no group
    > 4 digits, and not date-shaped (dd-mm-yyyy / yyyy-mm-dd, 1-2 digit day and month)."""
    ok = [False] * len(seps)
    i = 0
    while i < len(seps):
        if seps[i] != "-":
            i += 1
            continue
        j = i
        while j < len(seps) and seps[j] == "-":
            j += 1
        run = groups[i:j + 1]  # the groups joined by seps[i:j]
        lens = [len(g) for g in run]
        date = len(run) == 3 and ((lens[2] == 4 and lens[0] <= 2 and lens[1] <= 2)
                                  or (lens[0] == 4 and lens[1] <= 2 and lens[2] <= 2))
        good = len(run) >= 3 and sum(lens) >= 9 and max(lens) <= 4 and not date
        ok[i:j] = [good] * (j - i)
        i = j
    return ok


def _rule_join(groups: list[str], seps: list[str]) -> list[str]:
    dash_ok = _dash_runs(groups, seps)
    out: list[str] = []
    cur = groups[0]
    for k, (nxt, sep) in enumerate(zip(groups[1:], seps, strict=True)):
        if sep == "-":
            joins = dash_ok[k] and len(nxt) >= 2
        else:
            joins = len(nxt) >= 3 and (len(cur) >= 3 or len(nxt) == 3)
        if joins:
            cur += nxt
        else:
            out.append(cur)
            cur = nxt
    out.append(cur)
    return out


def _source_tokens(src: str) -> set[str]:
    out: set[str] = set()
    for m in _CHAIN.finditer(src):
        groups, seps = _groups(m.group())
        out.update(_rule_join(groups, seps))
        out.update(groups)
        out.add("".join(groups))
    return {t for t in out if len(t) >= MIN_DIGITS}


def _covered(grounded: list[list[bool]], lo: int, hi: int) -> bool:
    ok = [False] * (hi + 1)
    ok[lo] = True
    for i in range(lo, hi):
        if ok[i]:
            for j in range(i + 1, hi + 1):
                if grounded[i][j]:
                    ok[j] = True
    return ok[hi]


def _chain_grounded(groups: list[str], seps: list[str], source: set[str]) -> bool:
    n = len(groups)
    if n > MAX_GROUPS:
        return all(t in source for t in _rule_join(groups, seps) if len(t) >= MIN_DIGITS)
    squash = [["".join(groups[i:j]) for j in range(n + 1)] for i in range(n + 1)]
    grounded = [[j > i and squash[i][j] in source for j in range(n + 1)] for i in range(n + 1)]
    for lead in (0, 1):
        for tail in (0, 1):
            lo, hi = lead, n - tail
            if hi <= lo:
                continue
            if lead and len(groups[0]) >= MIN_DIGITS:
                continue
            if tail and len(groups[-1]) >= MIN_DIGITS:
                continue
            # the ".000" tail of 1.500.000.000 / head of 1.500.000 is not "a short group"
            if tail and n >= 2 and len(groups[-1]) == 3 and seps[-1] in ".," \
                    and len(groups[-2]) == 3:
                continue
            if lead and n >= 2 and len(groups[0]) <= 3 and seps[0] in ".," \
                    and len(groups[1]) == 3:
                continue
            if _covered(grounded, lo, hi):
                return True
    return False


def _code_key(code: str) -> str:
    return re.sub(r"[-_ ]", "", code).casefold()


def find_ungrounded(text: str, leaves: Iterable[Any]) -> list[Finding]:
    """Identifiers of ``text`` that no leaf of ``leaves`` (nor a fixed prompt text among
    them) carries. ``[]`` ⇒ grounded."""
    src = "\n".join(canon(x) for x in leaves)
    out = canon(text)
    tokens = _source_tokens(src)
    found: list[Finding] = []
    for m in _CHAIN.finditer(out):
        groups, seps = _groups(m.group())
        candidates = [t for t in _rule_join(groups, seps) if len(t) >= MIN_DIGITS]
        if not candidates and max(map(len, groups)) < MIN_DIGITS:
            continue  # no candidate: not an identifier
        if not _chain_grounded(groups, seps, tokens):
            found.append(Finding("digits", "".join(groups)))
    known = {_code_key(m.group()) for m in _CODE_SRC.finditer(src)}
    found += [Finding("code", c) for c in sorted({m.group() for m in _CODE.finditer(out)
                                                  if _code_key(m.group()) not in known})]
    return found


def _leaves(value: Any) -> Iterable[str]:
    if value is None:
        return
    if isinstance(value, dict):
        for v in value.values():
            yield from _leaves(v)
    elif isinstance(value, (list, tuple, set)):
        for v in value:
            yield from _leaves(v)
    elif isinstance(value, pd.DataFrame):
        for row in value.itertuples(index=False):
            yield from _leaves(list(row))
    elif isinstance(value, pd.Series):
        yield from _leaves(value.tolist())
    else:
        yield str(value)


def prompt_leaves(template: str, resolve) -> list[str]:
    """What the model was given: the fixed text of ``template`` (every ``${ref}`` cut out)
    and the leaf values of every ref. ``resolve(path)`` reads the blackboard (ref body
    without a trailing ``?``)."""
    out = [_REF.sub("\n", template)]
    for m in _REF.finditer(template):
        body = m.group(1).strip()
        path = body[:-1].strip() if body.endswith("?") else body
        out.extend(_leaves(resolve(path)))
    return out


__all__ = ["Finding", "MIN_DIGITS", "canon", "find_ungrounded", "prompt_leaves"]
