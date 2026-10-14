"""Classify an OpenAI ``messages`` request and synthesise the reply (PURE, stdlib).

The simulator must answer the three real conversational-call shapes the platform
sends, each detected from the prompt the gateway builds (not a ``feature`` field —
the OpenAI wire carries none):

* **KB composer** (``kb_answer``) — user prompt carries a ``<kb_context>`` block of
  ``<kb_chunk id="N" …>…</kb_chunk>`` passages + a ``<question>`` (see
  ``kb_answer_prompt.build_user_prompt``). The reply MUST be CITATION-VALID so the
  real deterministic verifier (``kb_answer_verify.verify_answer``) passes: we echo a
  verbatim excerpt of the top chunk and tag EVERY sentence with its ``[c:<id>]``
  marker — exactly the shape of ``kb_answer_frames.mock_answer`` (which is built for
  the same verifier). Grounded-for-the-right-reason, never a bypass.
* **Guard** (``guard.input`` / ``guard.output``) — the policy system prompt
  ("bộ lọc an toàn …") or the ``<cau_tra_loi>`` / "Tin nhắn người dùng:" user shape
  (``guard/prompt.py``). Reply is the one-line verdict ``{"label":"allow",
  "category":"none"}`` the real parser (``parse_guard_verdict``) reads as allow.
* **Rewrite** (``kb_rewrite``) — a ``<follow_up>`` block (``kb_rewrite.build_prompt``).
  Reply echoes the follow-up verbatim: ``validate_rewrite`` introduces no new
  number/scope, so it is accepted (``applied``/``unchanged``).

Anything else → a short generic reply.

The sentence splitter is a byte-for-byte copy of ``kb_answer_verify.split_sentences``
(a grouped number like ``1.500.000`` is never split) so every sentence the verifier
re-splits carries its marker. The excerpt budget mirrors
``kb_answer_frames.MOCK_EXCERPT_CHARS`` so the word-boundary trim never cuts a number
in half. These are the only couplings to the real contract, and the unit test
(``services/tests/test_llm_sim.py``) pins them by running the REAL verifier over this
module's output.
"""
from __future__ import annotations

import re
from typing import Any

#: Request kinds (also the ``kind`` metric label — bounded).
KIND_KB_ANSWER = "kb_answer"
KIND_GUARD = "guard"
KIND_REWRITE = "rewrite"
KIND_GENERIC = "generic"

#: First passage of the ``<kb_context>`` envelope: ``<kb_chunk id="N" source="…">\n
#: text\n</kb_chunk>`` (``kb_answer_prompt._chunk_block``). ``[^>]*`` tolerates the
#: ``source`` attribute; ``re.S`` lets the body span lines; non-greedy stops at the
#: FIRST ``</kb_chunk>`` so only the top chunk is echoed (its id is always retrieved).
_KB_CHUNK_RE = re.compile(r'<kb_chunk\s+id="(\d+)"[^>]*>\s*(.*?)\s*</kb_chunk>', re.S)

#: ``<follow_up>\n{question}\n</follow_up>`` (``kb_rewrite.build_prompt``).
_FOLLOWUP_RE = re.compile(r"<follow_up>\s*(.*?)\s*</follow_up>", re.S)

#: Sentence boundary — COPIED verbatim from ``kb_answer_verify._SENTENCE_SPLIT_RE``:
#: a terminal . ! ? + whitespace, NOT after a one-letter abbreviation, and (because a
#: grouped number has no space after its inner dots) never inside ``1.500.000``.
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])(?<![\s(][A-ZĐ]\.)\s+")

#: Excerpt budget — mirrors ``kb_answer_frames.MOCK_EXCERPT_CHARS`` (trimmed on a
#: whitespace boundary so a grouped number is never cut, which would be an
#: ungrounded claim the verifier rejects).
MOCK_EXCERPT_CHARS = 280

#: Guard allow verdict — exactly what ``parse_guard_verdict`` reads as ("allow","none").
GUARD_ALLOW_VERDICT = '{"label":"allow","category":"none"}'

#: Returned when a KB request carries no parseable context (should not happen in a
#: real turn — retrieval always precedes the composer; mirrors the composer's
#: no-evidence token so it is at least a clean abstain, not junk prose).
NO_ANSWER_TOKEN = "[[KHONG_CO_CAN_CU]]"

#: Generic reply for any non-KB/guard/rewrite call (e.g. teams_chat under load).
GENERIC_REPLY = "Đã xử lý yêu cầu."

#: Stream chunking: each token keeps its trailing whitespace so the concatenation of
#: all streamed ``delta.content`` reproduces the synthesised text EXACTLY — the real
#: verifier runs on that accumulated text, so a lossy split would break grounding.
#: (The synthesised text is stripped, so there is no leading whitespace to lose.)
_STREAM_TOKEN_RE = re.compile(r"\S+\s*")


def stream_tokens(text: str) -> list[str]:
    """Split ``text`` into stream chunks whose concatenation equals ``text``."""
    return _STREAM_TOKEN_RE.findall(text or "")


def _content_text(content: Any) -> str:
    """Flatten a message ``content`` to text (string, or a multimodal parts list)."""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return " ".join(
            str(part.get("text") or "")
            for part in content
            if isinstance(part, dict) and part.get("type") == "text"
        )
    return ""


def split_messages(messages: list[dict[str, Any]]) -> tuple[str, str]:
    """``(system_text, last_user_text)`` from an OpenAI ``messages`` array.

    The system turns are concatenated; the LAST user turn is the live prompt the
    gateway built (history precedes it), so classification reads that one.
    """
    system_parts: list[str] = []
    last_user = ""
    for msg in messages or ():
        if not isinstance(msg, dict):
            continue
        role = msg.get("role")
        text = _content_text(msg.get("content"))
        if role == "system":
            system_parts.append(text)
        elif role == "user":
            last_user = text
    return "\n".join(system_parts), last_user


def classify(messages: list[dict[str, Any]]) -> str:
    """Which real call shape this is, from stable prompt markers (see module doc).

    Guard is checked first (its user shape is unambiguous and must never be read as
    a KB/rewrite call); then KB (the ``<kb_chunk`` passage marker survives the
    injection-defense wrap); then rewrite (``<follow_up>``); else generic.
    """
    system, user = split_messages(messages)
    user_stripped = user.lstrip()
    if ("<cau_tra_loi>" in user or user_stripped.startswith("Tin nhắn người dùng:")
            or "bộ lọc an toàn" in system):
        return KIND_GUARD
    if "<kb_chunk" in user or "<kb_context>" in user:
        return KIND_KB_ANSWER
    if "<follow_up>" in user or "SELF-CONTAINED question" in system:
        return KIND_REWRITE
    return KIND_GENERIC


def _cite_each_sentence(excerpt: str, marker: str) -> str:
    """Echo ``excerpt`` with ``marker`` after every sentence (= ``mock_answer``).

    Per-sentence citation is required by the verifier's R-6/T-5 check; the trailing
    marker opening the next fragment is what makes a sentence count as cited. Joining
    with the marker reproduces that convention exactly.
    """
    sentences = [s for s in _SENTENCE_SPLIT_RE.split(excerpt) if s.strip()]
    if not sentences:
        return f"{excerpt} {marker}".strip()
    return " ".join(f"{s} {marker}" for s in sentences).strip()


def kb_answer_text(user_prompt: str) -> str:
    """A citation-valid answer echoing the top ``<kb_chunk>`` of ``user_prompt``.

    Collapses whitespace, trims to :data:`MOCK_EXCERPT_CHARS` on a word boundary, and
    cites every sentence with the chunk's own id — so the real verifier accepts it
    for the right reason (every claim is a verbatim prefix of a retrieved chunk).
    """
    match = _KB_CHUNK_RE.search(user_prompt)
    if not match:
        return NO_ANSWER_TOKEN
    chunk_id = int(match.group(1))
    excerpt = " ".join(match.group(2).split())
    if not excerpt:
        return NO_ANSWER_TOKEN
    if len(excerpt) > MOCK_EXCERPT_CHARS:
        excerpt = excerpt[:MOCK_EXCERPT_CHARS].rsplit(" ", 1)[0]
    return _cite_each_sentence(excerpt, f"[c:{chunk_id}]")


def rewrite_text(user_prompt: str) -> str:
    """Echo the ``<follow_up>`` verbatim (introduces no new number/scope → accepted).

    If no block is present the whole user prompt is echoed (still introduces nothing
    new); the real rewrite validator is the authority either way.
    """
    match = _FOLLOWUP_RE.search(user_prompt)
    question = (match.group(1) if match else user_prompt).strip()
    return question or NO_ANSWER_TOKEN


def build_response(messages: list[dict[str, Any]]) -> tuple[str, str]:
    """``(kind, reply_text)`` for an OpenAI request — the sim's whole brain."""
    kind = classify(messages)
    _system, user = split_messages(messages)
    if kind == KIND_GUARD:
        return kind, GUARD_ALLOW_VERDICT
    if kind == KIND_KB_ANSWER:
        return kind, kb_answer_text(user)
    if kind == KIND_REWRITE:
        return kind, rewrite_text(user)
    return kind, GENERIC_REPLY


__all__ = [
    "GENERIC_REPLY", "GUARD_ALLOW_VERDICT", "KIND_GENERIC", "KIND_GUARD",
    "KIND_KB_ANSWER", "KIND_REWRITE", "MOCK_EXCERPT_CHARS", "NO_ANSWER_TOKEN",
    "build_response", "classify", "kb_answer_text", "rewrite_text",
    "split_messages", "stream_tokens",
]
