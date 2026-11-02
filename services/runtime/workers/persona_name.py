"""The persona naming rule for ``workers.display_name`` — ONE module, every side.

Why this module exists (CI v3 2026-10-22): the registry READER
(``workers.registry.Worker`` / ``load_from_db``) refused names that the roster WRITER
(``roster_store.create_worker`` / ``patch_worker`` → ``POST``/``PATCH /workers``)
accepted, so a digital employee named "[DIEP TEST] An Sắp ca nhân viên…" was stored and
then SKIPPED at every boot. The rule now lives here and both sides import it:

* :func:`validate_persona_name` — the check. Readers (registry model), interactive
  writers (roster routes, admin routes, seed packs, the O-7 placeholder) call it and
  fail loud with :class:`PersonaNameError` (a ``ValueError``).
* :func:`normalise_persona_name` — the deterministic mapping for NON-interactive writers
  that must carry an existing name across (the v2→v3 ETL, the repair migration
  ``migrations/worker_persona_name_repair``). Never used to silently rewrite what a
  person just typed.

Rule: ``"An "`` + 1..:data:`MAX_WORDS` words, each starting with an upper-case letter
(Vietnamese diacritics allowed); at most 128 characters (``VARCHAR(128)``); a short
whitelist of human role names; a banned set from naming review. ``MAX_WORDS`` is 6 (was 3
until GitLab #1710): a Vietnamese word is one syllable, so three left "Phân Tích Nhân Sự
HRBP" no room and the normaliser glued the rest into CamelCase ("NhânSựHRBP").
"""
from __future__ import annotations

import re

#: ``workers.display_name`` is ``VARCHAR(128)``.
MAX_LEN = 128
#: Words after "An " (one Vietnamese syllable = one word). THE limit — the pattern and the
#: normaliser are both built from it.
MAX_WORDS = 6

# \w under re.UNICODE matches Vietnamese letters; [À-Ỹ] also spans lower-case
# codepoints, so validate_persona_name additionally isupper()-checks each word's first
# letter (``re`` alone cannot express Unicode upper-case).
PERSONA_PATTERN = re.compile(
    r"^An (?:[A-ZÀ-Ỹ][\wÀ-ỹ]*)(?: [A-ZÀ-Ỹ][\wÀ-ỹ]*){0,%d}$" % (MAX_WORDS - 1))
HUMAN_WHITELIST = frozenset({"Người duyệt"})
BANNED_DISPLAY_NAMES: set[str] = {
    "An Bao", "An Dao", "An Quan", "An Tue", "An Khanh",
    "An Bach", "An Hung", "An Loc", "An Tam", "An Phuc",
}

_WORD = re.compile(r"[^\W_]+", re.UNICODE)


class PersonaNameError(ValueError):
    """A display name the persona naming rule refuses."""


def validate_persona_name(name: str) -> str:
    """Return ``name`` unchanged when it satisfies the rule, else raise."""
    if not name:
        raise PersonaNameError("display_name cannot be empty")
    if name in HUMAN_WHITELIST:
        return name
    if name in BANNED_DISPLAY_NAMES:
        raise PersonaNameError(
            f"display_name '{name}' is banned — ambiguous or rejected by naming review")
    if len(name) > MAX_LEN:
        raise PersonaNameError(f"display_name must be at most {MAX_LEN} characters")
    if not PERSONA_PATTERN.match(name) or not all(
            word[0].isupper() for word in name.split(" ")[1:]):
        raise PersonaNameError(
            f"display_name '{name}' does not match the persona naming rule "
            f"('An ' + 1..{MAX_WORDS} capitalised words, diacritics allowed, e.g. 'An Kế') "
            f"and is "
            f"not in the whitelist")
    return name


def is_valid_persona_name(name: str) -> bool:
    try:
        validate_persona_name(name)
    except PersonaNameError:
        return False
    return True


def _words(text: str) -> list[str]:
    """Letters/digits runs, each capitalised; a digit-leading run is glued onto the
    previous word (a word must START with a capital letter)."""
    out: list[str] = []
    for raw in _WORD.findall(text or ""):
        word = raw[:1].upper() + raw[1:]
        if word[0].isupper():
            out.append(word)
        elif out:
            out[-1] += word
        else:
            out.append("W" + word)
    return out


def normalise_persona_name(name: str, *, fallback: str = "") -> str:
    """Deterministic, lossless-as-possible mapping of ``name`` onto the rule.

    A valid name is kept as is. Otherwise ``"An "`` + the words of ``name`` (``fallback``'s
    words when it has none — e.g. the worker id), each capitalised; only words beyond
    :data:`MAX_WORDS` are joined CamelCase into the last allowed one — joining, not
    dropping, keeps two different names different. A leading "An" token is the persona
    prefix in any case and is not repeated. Over-long results are cut to ``MAX_LEN``.
    The result is re-validated: a name that still fails (e.g. a banned one) raises
    :class:`PersonaNameError` — never a silently skipped row.
    """
    name = str(name or "").strip()
    if is_valid_persona_name(name):
        return name
    words = _words(name)
    if words and words[0].lower() == "an":
        words = words[1:]
    if not words:
        words = _words(fallback)
    if len(words) > MAX_WORDS:
        words = words[:MAX_WORDS - 1] + ["".join(words[MAX_WORDS - 1:])]
    candidate = ("An " + " ".join(words))[:MAX_LEN]
    return validate_persona_name(candidate)


def disambiguate_persona_name(name: str, suffix: str) -> str:
    """``name`` made distinct by gluing ``suffix`` (letters/digits) onto its last word,
    cut so the result still fits ``MAX_LEN``; re-validated."""
    tail = "".join(_WORD.findall(suffix or ""))
    if not tail:
        raise PersonaNameError("disambiguation suffix must contain letters or digits")
    return validate_persona_name(name[:MAX_LEN - len(tail)] + tail)


__all__ = [
    "BANNED_DISPLAY_NAMES", "HUMAN_WHITELIST", "MAX_LEN", "MAX_WORDS", "PERSONA_PATTERN",
    "PersonaNameError", "disambiguate_persona_name", "is_valid_persona_name",
    "normalise_persona_name", "validate_persona_name",
]
