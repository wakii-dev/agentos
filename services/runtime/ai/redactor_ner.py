"""Presidio NER layer of the redactor (defense-in-depth on top of the regex layer).

Extracted from ``redactor.py`` to keep files under 500 LOC — the same reason, and the
same shape, as ``redactor_hr.py``. It is also the right home for the layer's
**availability contract**, which is what T-12 changes.

§4 FAIL-CLOSED (spec ``kb-harness-wave-3`` OQ-T2-3). Before T-12 this layer degraded
**silently**: ``presidio-analyzer`` missing ⇒ log a warning and return the text
**UNCHANGED**, so one of the two PII defences vanished with nothing but a log line to
say so. A security layer may not disappear quietly.

The fix is NOT "make the model/regex better" — it is to make the missing layer
*observable and resolvable* at the boundary:

* a redaction run that **declares** the NER layer AND is marked ``required``
  (``RedactionPolicy.ner_required`` — set on the END-USER conversational turn by
  :func:`services.runtime.ai.redactor.conversational_policy`) raises
  :class:`NerUnavailableError` instead of passing un-NER'd text to the model;
* every other caller (batch pipelines, ingest, finance/HR features, the audit-log
  policy that has NER switched off) keeps **today's** behaviour exactly — the
  ``required`` default is ``False``, so nothing silently changes posture.

That is "degrade to resolvable": the end-user turn fails loud with a message naming
the missing dependency (install ``presidio-analyzer`` + the spaCy model into the
image), rather than leaking a name into the prompt.

``reset_state()`` exists because the availability verdict is LATCHED per process (an
ImportError will not fix itself); a test that simulates the missing layer must be able
to put the module back.
"""

from __future__ import annotations

import logging
from dataclasses import replace
from typing import TYPE_CHECKING, Any

from ._vn_lexicon import VN_SURNAMES, is_vn_syllable, looks_vietnamese
from .redactor_entities import blank_links, in_declared_link, link_spans, outside_links

if TYPE_CHECKING:  # runtime helpers are imported lazily: ``redactor`` re-exports this
    from .redactor import RedactionPolicy, TokenMap  # module, so either may load first

logger = logging.getLogger(__name__)

#: ``(domain, feature)`` of the redaction policies served to an END-USER
#: conversational surface. ``gateway._CAPTURE_POLICY`` is the single policy behind
#: both surfaces registered in ``services.runtime.ai.guard.CONVERSATIONAL_SURFACES``
#: (``kb_chat`` → ``kb_answer``, ``teams_chat`` → ``chat_worker``/``chat_worker_guard``).
#: Spelled ONCE so :func:`conversational_policy` has one list to consult.
CONVERSATIONAL_SURFACE_POLICIES: frozenset[tuple[str, str]] = frozenset({
    ("finance", "p2_capture_spec_gen"),
})


def conversational_policy(policy: RedactionPolicy) -> RedactionPolicy:
    """``policy`` with the NER layer made MANDATORY for an END-USER chat turn.

    Deliberately NARROW — it only flips a policy that BOTH declares the NER layer (so
    the audit-log policy, NER off, is untouched) AND is one of
    :data:`CONVERSATIONAL_SURFACE_POLICIES`. The two *internal* pipelines that share
    the very same policy object via ``gateway.capture_spec_policy()`` without going
    through a chat turn (``kb_faq_paraphrase``, ``kb_synonym_mining`` — both
    re-redacting text already redacted at ingest) call ``Redactor.redact`` directly
    and are therefore unaffected, as is the golden-eval judge. An admin can still
    require NER anywhere as DATA (``extra.ner_required``); this only supplies the
    in-code default for the end-user surfaces.
    """
    if policy.ner_required or not policy.use_presidio_ner:
        return policy
    if (policy.domain, policy.feature) not in CONVERSATIONAL_SURFACE_POLICIES:
        return policy
    return replace(policy, ner_required=True)


class NerUnavailableError(RuntimeError):
    """The NER layer was REQUIRED for this redaction run but is unavailable.

    Fail-loud instead of silently shipping text that only passed the regex layer.
    Carries ``reason`` so the operator sees *what* is missing without reading logs."""

    def __init__(self, reason: str) -> None:
        self.reason = reason
        super().__init__(
            "Lớp NER (presidio) được yêu cầu cho lượt redact này nhưng không dùng được: "
            f"{reason}. Từ chối gửi văn bản chưa qua NER tới mô hình (§4 fail-closed). "
            "Cần cài 'presidio-analyzer' + model spaCy 'en_core_web_sm' vào image."
        )


# ---------------------------------------------------------------------------
# Latched availability state (an ImportError does not heal mid-process)
# ---------------------------------------------------------------------------
_analyzer: Any = None
_disabled = False
_disabled_reason = ""

#: Surname set + language gate live in ``_vn_lexicon`` (TD-0284 / TD-0439): one list,
#: shared with the golden sanitiser, and a language gate that also catches Vietnamese
#: typed without diacritics.
_VN_SURNAMES = VN_SURNAMES
_looks_vietnamese = looks_vietnamese


def _starts_with_vn_surname(name: str) -> bool:
    words = (name or "").split()
    # A Vietnamese full name is Title Case word by word ("Tăng Văn Bình"); a policy
    # phrase is not ("Tặng thưởng") — needed because some surnames fold onto
    # ordinary words (tăng/tặng → "tang").
    if len(words) < 2 or not all(w[:1].isupper() for w in words):
        return False
    from .redactor import _fold_ascii

    return _fold_ascii(words[0]) in _VN_SURNAMES


def _is_foreign_full_name(name: str) -> bool:
    """A Title-Case span with a word that cannot be a Vietnamese syllable ("John
    Smith", "Mary Nguyen") — a non-Vietnamese name written inside Vietnamese text.

    The name signal is orthographic (every word capitalised) AND structural (a
    non-Vietnamese syllable), so lowercase prose ("bravo dang ghi") and Vietnamese
    policy terms ("Tặng thưởng") never qualify."""
    words = [w for w in (name or "").split() if any(c.isalpha() for c in w)]
    # A FULL name (≥2 words, like ``_starts_with_vn_surname``), each word Title Case
    # proper — not an acronym ("Quỹ FRT", "Zalo ZNS") and not a one-word brand
    # ("Bravo", "Myfpt", "Python").
    if len(words) < 2 or not all(w[:1].isupper() and w[1:] == w[1:].lower()
                                 for w in words):
        return False
    return any(not is_vn_syllable(w) for w in words)


def reset_state() -> None:
    """Testing only: forget the latched availability verdict + cached engine."""
    global _analyzer, _disabled, _disabled_reason
    _analyzer = None
    _disabled = False
    _disabled_reason = ""


def unavailable_reason() -> str:
    """Why the layer is unavailable, or ``""`` when it has not been ruled out."""
    return _disabled_reason


def _mark_unavailable(reason: str) -> None:
    global _disabled, _disabled_reason
    _disabled = True
    _disabled_reason = reason


def _engine() -> Any:
    """The cached Presidio ``AnalyzerEngine``, or ``None`` when unavailable.

    Latches the verdict: a missing package or an un-buildable spaCy pipeline will not
    become available later in the same process, so we pay the probe once. ``SystemExit``
    is caught too — a missing spaCy model exits rather than raising."""
    global _analyzer
    if _analyzer is not None:
        return _analyzer
    try:
        from presidio_analyzer import AnalyzerEngine  # type: ignore[import-untyped]
        from presidio_analyzer.nlp_engine import NlpEngineProvider  # type: ignore[import-untyped]
    except ImportError as exc:
        _mark_unavailable(f"presidio-analyzer chưa được cài ({exc})")
        logger.warning("presidio-analyzer not installed. NER defense-in-depth layer is OFF.")
        return None
    try:
        provider = NlpEngineProvider(nlp_configuration={
            "nlp_engine_name": "spacy",
            "models": [{"lang_code": "en", "model_name": "en_core_web_sm"}],
        })
        _analyzer = AnalyzerEngine(nlp_engine=provider.create_engine())
    except (Exception, SystemExit) as exc:  # noqa: BLE001 - probe once, report the reason
        _mark_unavailable(f"không dựng được engine presidio: {exc}")
        logger.warning("Presidio engine build failed (NER layer OFF): %s", exc)
        return None
    return _analyzer


def prewarm() -> bool:
    """Build the Presidio engine NOW (process start), not inside the first redaction.

    #2327 H-28: the spaCy pipeline costs 3–8 s; built lazily it landed on the first chat turn
    of every new pod (each HPA scale-up). Called from the api lifespan and the worker's import
    prewarm, both inside the startupProbe window. NEVER raises, so a broken NLP install can't
    crash-loop the process: an unavailable layer is latched by :func:`_engine` exactly as on
    the lazy path; any other fault is logged at ERROR, counted
    (``agentos_ner_prewarm_total{outcome="error"}``) and left to the lazy path, which retries
    on first use as before."""
    import time

    from .metrics import NER_PREWARM

    t0 = time.perf_counter()
    try:
        ready = _engine() is not None
    except Exception as exc:  # noqa: BLE001 - see docstring: degrade to the lazy path
        NER_PREWARM.labels(outcome="error").inc()
        logger.error("NER engine prewarm failed (lazy build on first use): %s: %s",
                     type(exc).__name__, exc)
        return False
    NER_PREWARM.labels(outcome="ready" if ready else "unavailable").inc()
    logger.info("NER engine prewarm: %s in %.1fs",
                "ready" if ready else f"unavailable ({_disabled_reason})",
                time.perf_counter() - t0)
    return ready


def run_ner(
    text: str, token_map: TokenMap, *, required: bool = False, gazetteer: Any = None,
    link_hosts: frozenset[str] = frozenset(), names: bool = True,
) -> str:
    """Mask PERSON / PHONE / EMAIL / CREDIT_CARD spans Presidio finds in ``text``
    (``names=False`` — ``RedactionPolicy.mask_names`` — leaves PERSON out).

    ``required=True`` ⇒ an unavailable layer RAISES :class:`NerUnavailableError`
    instead of returning ``text`` untouched (§4 fail-closed; the end-user
    conversational turn). ``required=False`` keeps the pre-T-12 behaviour byte for
    byte: warn once, return the text the regex layer produced.

    ``gazetteer`` is the tenant's administrative-unit allowlist (R-4). It is consulted
    HERE as well as in the regex layer, otherwise the English NER would re-mask a place
    name the regex layer deliberately spared.

    Links (T-16, ``redactor_entities`` "Links"): a hit is cut to its parts outside every
    link (the English model tags "cho em vào <link> nhé" as ONE PERSON), the language
    gate reads the text without its links, and a digit id inside a ``link_hosts`` link
    stays.
    """
    if _disabled:
        if required:
            raise NerUnavailableError(_disabled_reason or "lớp NER đã bị vô hiệu hoá")
        return text

    analyzer = _engine()
    if analyzer is None:
        if required:
            raise NerUnavailableError(_disabled_reason or "lớp NER không dùng được")
        return text

    from .redactor import _RE_VN_NAME, _TOKEN_PATTERN, _is_place_or_religion
    try:
        results = analyzer.analyze(
            text=text, language="en",
            entities=(["PERSON"] if names else [])
            + ["PHONE_NUMBER", "EMAIL_ADDRESS", "CREDIT_CARD"],
        )
        links = link_spans(text)
        vietnamese = _looks_vietnamese(blank_links(text, links))
        hits = sorted(((r.entity_type, s, e) for r in results
                       for s, e in _parts(text, r.entity_type, r.start, r.end, links)),
                      key=lambda h: h[1], reverse=True)
        for entity_type, start, end in hits:
            if in_declared_link(entity_type, start, end, links, link_hosts):
                continue  # T-16 rule 2: that system's id, not a phone number
            original = text[start:end]
            if _TOKEN_PATTERN.match(original):
                continue
            if entity_type == "PERSON" and (
                    _is_place_or_religion(original)
                    or _is_place_or_religion(_capitalised_run(_RE_VN_NAME, text, start, end))):
                # T-10: a place/faith span ("Hoàng Sa" starts with surname "Hoàng")
                # is not a person — never mask it. #2840: nor a PART of a run the
                # regex layer spared by that same rule ("Hàng Polaris" in the unit
                # name "Cửa Hàng Polaris").
                continue
            if (entity_type == "PERSON" and gazetteer is not None
                    and gazetteer.allows(original)):
                # R-4: this tenant's gazetteer says the span is an administrative
                # unit, not a person — keep the lookup key in the clear.
                continue
            if (entity_type == "PERSON" and vietnamese
                    and not _starts_with_vn_surname(original)
                    and not _is_foreign_full_name(original)):
                # The NER model is ENGLISH (en_core_web_sm): on Vietnamese text —
                # accented or not — it tags policy terms ("Tặng thưởng") and plain
                # unaccented prose ("keo du lieu ve") as PERSON. Such a hit needs a
                # real name signal: a Title-Case Vietnamese full name led by a family
                # name, or a Title-Case non-Vietnamese name ("John Smith").
                continue
            cat = "NAME" if entity_type == "PERSON" else entity_type
            token = token_map.get_or_create(cat, original)
            text = text[:start] + token + text[end:]
    except (Exception, SystemExit) as e:
        _mark_unavailable(f"presidio NER lỗi khi chạy: {e}")
        if required:
            # The run may have replaced SOME spans before failing: returning that
            # half-redacted text would be silently-wrong. Fail loud instead.
            raise NerUnavailableError(_disabled_reason) from e
        logger.warning("Presidio NER failed (non-fatal, disabling): %s", e)

    return text


def _capitalised_run(pattern: Any, text: str, start: int, end: int) -> str:
    """The capitalised run (the regex layer's NAME candidate, one line) that contains
    ``text[start:end]``, or that slice itself when no run does."""
    line_start = text.rfind("\n", 0, start) + 1
    line_end = text.find("\n", end)
    line_end = len(text) if line_end == -1 else line_end
    for m in pattern.finditer(text, line_start, line_end):
        if m.start() <= start and end <= m.end():
            return m.group(0)
    return text[start:end]


def _parts(text: str, entity_type: str, start: int, end: int,
           links: list[tuple[int, int, str]]) -> list[tuple[int, int]]:
    """T-16 rule 1: a PERSON hit keeps only its parts outside every link (whitespace
    trimmed, each judged on its own like any hit); other kinds keep their span."""
    if entity_type != "PERSON" or not links:
        return [(start, end)]
    out = []
    for s, e in outside_links(start, end, links):
        piece = text[s:e]
        s, e = s + len(piece) - len(piece.lstrip()), e - (len(piece) - len(piece.rstrip()))
        if any(c.isalnum() for c in text[s:e]):
            out.append((s, e))
    return out


__all__ = [
    "CONVERSATIONAL_SURFACE_POLICIES", "NerUnavailableError", "conversational_policy",
    "reset_state", "run_ner", "unavailable_reason",
]
