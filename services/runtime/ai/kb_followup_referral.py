"""A thread's document that DELEGATES part of its subject to another document (#2883).

Context layer, R-4 anchoring (:mod:`kb_followup_topic`). Policies routinely hand a
part of their subject to a companion document by its code — "Hồ sơ và thời hạn
nộp hồ sơ xem văn bản GMT-HS-01". When a follow-up asks about exactly that part
("thủ tục hồ sơ gồm những gì?"), the thread's document is still competitive (its
referral line names the topic), so :func:`kb_followup_topic.binds` holds the turn
and :func:`kb_followup_topic.restrict_to` used to drop every other document —
including the very document the thread's own text points to. The composer was left
with the referral line alone and answered "xem tại văn bản GMT-HS-01" instead of
the dossier (golden chain ``mt_followup_dossier_02``, reproduced 3/3 on ci).

The rule: a document in the admitted pool whose ``doc_code`` the anchored
document's OWN passages name is part of the thread's subject — the thread's
document says so itself. It is kept beside the anchored document. Grounded in the
corpus (a code the KB stores, printed in a passage the thread already relied on),
not in a word list or a model, and nothing here is specific to a policy or tenant.

Bounds, so the #16 look-alike protection holds:

* ONE hop — only the anchored document's passages are read, never a referral's.
* Only documents ALREADY in the admitted pool (retrieval applied the ACL); this
  never fetches a passage, never widens the ACL.
* Only a code that is an identifier (:func:`_is_identifier`): letters AND digits,
  at least :data:`MIN_CODE_CHARS` long, matched as a whole CODE (``-`` and ``/``
  count as part of it, :func:`_names`), and never one of the anchored document's
  own codes. A code that fails the bar simply does not widen — today's
  behaviour, never a wrong answer.
* It runs only inside :func:`kb_followup_topic.restrict_to`, whose two callers
  have already tied the turn to the thread's OWN document: ``candidates`` after
  :func:`binds` held, and :func:`kb_followup_topic.on_topic` after a passage of
  the thread's document confirmed the question's topic. A genuine move-on (the
  thread's document neither competitive nor confirming) never reaches it.
* The anchored document's passages stay FIRST; referred passages follow.

The deterministic verifier still has to prove every sentence against a cited
passage, so widening decides what the composer may LOOK at, not what it may claim.
"""
from __future__ import annotations

import logging
import re
from dataclasses import replace
from typing import Any, Sequence

logger = logging.getLogger("agentos.runtime.ai.kb_answer")

#: Shortest ``doc_code`` treated as an identifier a passage can name. With the
#: letters-and-digits requirement it keeps codes like "HS1" or "01" (which could
#: be a clause number or a form) from widening the pool.
MIN_CODE_CHARS = 4


def _is_identifier(code: str) -> bool:
    """Is ``code`` shaped like a document identifier, not a prose word or a number?"""
    return (len(code) >= MIN_CODE_CHARS
            and any(ch.isdigit() for ch in code)
            and any(ch.isalpha() for ch in code))


#: Characters that belong to a document code. ``-`` and ``/`` join its parts
#: ("GMT-HS-01", "QĐ-15/2024", "45/2019/QH14"), so a shorter code found INSIDE a
#: longer one ("HS-01" in "GMT-HS-01", "QH14" in "45/2019/QH14") is a different
#: identifier, not a mention.
_CODE_CHARS = r"\w/\-"


def _names(text: str, code: str) -> bool:
    """Does ``text`` name ``code`` as a whole code (case-insensitive)?

    Whole = no code character on either side. A trailing sentence "." is fine, a
    "." that continues the code ("QĐ-15.2024") is not.
    """
    pattern = rf"(?<![{_CODE_CHARS}]){re.escape(code)}(?![{_CODE_CHARS}]|\.\w)"
    return re.search(pattern, text or "", flags=re.IGNORECASE) is not None


def referred_documents(hits: Sequence[dict[str, Any]], found: Any) -> frozenset[int]:
    """Pool documents the anchored document's own passages name by code — pure."""
    own_text = "\n".join(str(h.get("text") or "") for h in hits if found.holds(h))
    if not own_text:
        return frozenset()
    # A header printing the anchored document's OWN code ("Mã: GMT-SC-01") is not
    # a referral: it would pull other versions / copies carrying the same code.
    own_codes = {str(h.get("doc_code") or "").strip().casefold()
                 for h in hits if found.holds(h)}
    referred: set[int] = set()
    for hit in hits:
        if found.holds(hit):
            continue
        code = str(hit.get("doc_code") or "").strip()
        if code.casefold() in own_codes:
            continue
        if not _is_identifier(code) or not _names(own_text, code):
            continue
        try:
            referred.add(int(hit.get("document_id")))
        except (TypeError, ValueError):
            continue
    return frozenset(referred)


def widen(hits: Sequence[dict[str, Any]], found: Any) -> Any:
    """``found`` plus the documents its passages refer to (``found`` itself if none)."""
    referred = referred_documents(list(hits or ()), found)
    if not referred:
        return found
    logger.info("kb follow-up: anchor %s keeps document(s) %s it refers to by code",
                sorted(found.document_ids), sorted(referred))
    return replace(found, document_ids=found.document_ids | referred)


__all__ = ["MIN_CODE_CHARS", "referred_documents", "widen"]
