"""T-16 (spec access-request-chat-self-service R-5) — a link is one atomic span.

Failure (found by T-3 with the intent-gateway policy): "cho em vào <jira link> nhé" and
"cho DatNM11 vào <link>" became the whole turn ``«NAME_1»`` (link lost); "xin quyền vào
<link>" → ``«NAME_1» <link>``; a 10-digit Confluence pageId → ``«TAXID_1»``, a 12-digit
one → ``«CCCD_1»`` (``?pageId=`` and ``/pages/<id>/``); ``?filter=0912345678`` masked.

Root causes (one per layer):

* NER — ``redactor_ner.run_ner``: the ENGLISH model tags a span that runs through the
  link as ONE PERSON, and the language gate read the link's words ("https", "reqs",
  "browse"…) as English, so the Vietnamese name-signal filter never ran and the whole
  span (link included) was masked.
* regex — ``redactor._find_identities``: ``_RE_MST`` / ``_RE_CCCD`` are ``\\b``-bounded
  digit runs, so an id inside a link is a TAXID / CCCD; ``_RE_VN_NAME`` could start
  inside a link ("…/Abc Nguyễn Văn An") and cut it.

Fix (generic, ``redactor_entities`` "Links"): rule 1 — a NAME / PERSON never covers a
link (regex scans a link-blanked view; an NER hit keeps only its parts outside links;
the gate ignores link words); rule 2 — a CCCD / TAXID / PHONE_NUMBER hit wholly inside
a link whose host the CALLER declares (``RedactionPolicy.link_hosts``) stays. No host
declared ⇒ digits in links mask exactly as before; outside links nothing changes.
"""
from __future__ import annotations

import pytest

from services.runtime.ai import redactor_entities as ents
from services.runtime.ai import redactor_ner as ner
from services.runtime.ai.redactor import RedactionPolicy, Redactor, TokenMap

JIRA = "https://reqs.frt.vn/browse/TADS-65703"
SAMPLE = ("https://confluence.frt.vn/pages/viewpage.action?pageId=308347355"
          "&spaceKey=TOS&title=AgentOps%2BAgentops%2BAPI")  # naming-ignore: real Confluence page title
HOSTS = frozenset({"reqs.frt.vn", "confluence.frt.vn"})


def _gateway_policy(hosts: frozenset[str] = frozenset()) -> RedactionPolicy:
    """The intent gateway's policy (``gateway._guard_and_redact``) + declared hosts."""
    return RedactionPolicy(domain="platform", feature="intent.gateway",
                           mask_identity=True, link_hosts=hosts)


def _redact(text: str, hosts: frozenset[str] = frozenset()) -> str:
    out, _ = Redactor().redact(text, _gateway_policy(hosts))
    return out


class _Hit:
    def __init__(self, kind: str, start: int, end: int) -> None:
        self.entity_type, self.start, self.end = kind, start, end


class _StubAnalyzer:
    """English NER double: returns ``(kind, span)`` hits — the spans recorded from the
    real ``en_core_web_sm`` on these turns (2026-10-28)."""

    def __init__(self, hits):
        self._hits = hits

    def analyze(self, *, text, language, entities):
        return [_Hit(kind, text.index(span), text.index(span) + len(span))
                for kind, span in self._hits if span in text]


@pytest.fixture
def stub_ner(monkeypatch):
    def _install(hits):
        monkeypatch.setattr(ner, "_disabled", False)
        monkeypatch.setattr(ner, "_analyzer", _StubAnalyzer(hits))
    return _install


@pytest.fixture
def no_ner():
    return RedactionPolicy(domain="platform", feature="intent.gateway",
                           mask_identity=True, use_presidio_ner=False)


# ── the link span ────────────────────────────────────────────────────────────

def test_link_spans_trim_tail_punctuation_and_keep_port():
    text = f"xem {JIRA}. rồi http://Host.Example.test:8080/a?b=1, xong"
    spans = ents.link_spans(text)
    assert [text[s:e] for s, e, _h in spans] == [JIRA, "http://Host.Example.test:8080/a?b=1"]
    assert [h for _s, _e, h in spans] == ["reqs.frt.vn", "host.example.test:8080"]


def test_link_span_keeps_an_earlier_layers_token_inside():
    text = "https://x.test/?id=«CCCD_1»&k=v nhé"
    (start, end, _h), = ents.link_spans(text)
    assert text[start:end] == "https://x.test/?id=«CCCD_1»&k=v"


def test_outside_links_cuts_a_span_around_links():
    links = [(4, 10, "a"), (14, 20, "b")]
    assert ents.outside_links(0, 24, links) == [(0, 4), (10, 14), (20, 24)]
    assert ents.outside_links(5, 9, links) == []
    assert ents.outside_links(0, 3, links) == [(0, 3)]


# ── rule 1: the NER layer (the six T-3 turns) ────────────────────────────────

@pytest.mark.parametrize("text,person", [
    (f"cho em vào {JIRA} nhé", f"cho em vào {JIRA} nhé"),
    (f"cho DatNM11 vào {JIRA}", f"cho DatNM11 vào {JIRA}"),
    (f"xin quyền vào {JIRA}", "xin quyền vào"),
    (SAMPLE, SAMPLE),
])
def test_ner_person_never_swallows_or_cuts_a_link(stub_ner, text, person):
    """Red when removed: before T-16 each became «NAME_1» (or «NAME_1» <link>)."""
    stub_ner([("PERSON", person)])
    assert ner.run_ner(text, TokenMap()) == text


def test_ner_name_next_to_a_link_still_masks(stub_ner):
    text = f"Liên hệ John Smith {JIRA}"
    stub_ner([("PERSON", f"John Smith {JIRA}")])
    out = ner.run_ner(text, TokenMap())
    assert "John Smith" not in out and JIRA in out


def test_ner_language_gate_ignores_link_words(stub_ner):
    """The gate on "xin quyền vào <link>" must see Vietnamese (link words excluded)."""
    text = f"xin quyền vào {JIRA}"
    assert not ner._looks_vietnamese(text)  # the observed root cause
    assert ner._looks_vietnamese(ents.blank_links(text, ents.link_spans(text)))


# ── rule 2: digit ids inside a declared host's link ──────────────────────────

_PAGE_IDS = [
    ("TAXID", "https://confluence.frt.vn/pages/viewpage.action?pageId=3083473551&spaceKey=TOS"),
    ("CCCD", "https://confluence.frt.vn/pages/viewpage.action?pageId=308347355123&spaceKey=TOS"),
    ("TAXID", "https://confluence.frt.vn/spaces/TOS/pages/3083473551/Title"),
    ("CCCD", "https://confluence.frt.vn/spaces/TOS/pages/308347355123/Title"),
    ("TAXID", "https://reqs.frt.vn/issues/?filter=0912345678"),
]


@pytest.mark.parametrize("category,link", _PAGE_IDS)
def test_digit_id_in_declared_link_stays(no_ner, category, link):
    text = f"cho em vào {link} nhé"
    out, _ = Redactor().redact(text, RedactionPolicy(
        domain="platform", feature="intent.gateway", mask_identity=True,
        use_presidio_ner=False, link_hosts=HOSTS))
    assert out == text


@pytest.mark.parametrize("category,link", _PAGE_IDS)
def test_no_declared_host_keeps_todays_masking(no_ner, category, link):
    """Rule 2 is opt-in by the caller: without hosts a digit id in a link masks as before."""
    out, tm = Redactor().redact(f"cho em vào {link} nhé", no_ner)
    assert f"«{category}_1»" in out and len(tm.items()) == 1


@pytest.mark.parametrize("link", [
    "https://evil.test/?id=012345678901",                    # undeclared host
    "https://reqs.frt.vn.evil.test/?id=012345678901",         # suffix trick
    "https://sub.reqs.frt.vn/?id=012345678901",               # subdomain is another host
    "https://reqs.frt.vn@evil.test/?id=012345678901",         # userinfo trick
    "https://evil.test\\@reqs.frt.vn/?id=012345678901",       # parser differential (Pass 1)
    "https://u@reqs.frt.vn/?id=012345678901",                 # any userinfo is untrusted
])
def test_undeclared_or_spoofed_host_still_masks(link):
    out, _ = Redactor().redact(link, RedactionPolicy(
        domain="platform", feature="intent.gateway", mask_identity=True,
        use_presidio_ner=False, link_hosts=HOSTS))
    assert "012345678901" not in out


def test_declared_host_with_port_follows_slot_derive():
    policy = RedactionPolicy(domain="platform", feature="intent.gateway",
                             mask_identity=True, use_presidio_ner=False,
                             link_hosts=frozenset({"reqs.frt.vn", "wiki.test:8443"}))
    kept = "https://reqs.frt.vn:8443/?id=012345678901 https://wiki.test:8443/?id=0101234567"
    assert Redactor().redact(kept, policy)[0] == kept
    other_port = "https://wiki.test:9000/?id=0101234567"
    assert "0101234567" not in Redactor().redact(other_port, policy)[0]


def test_same_digits_outside_the_link_still_mask():
    text = "https://reqs.frt.vn/issues/?filter=0912345678 gọi 0912345678 nhé"
    out, _ = Redactor().redact(text, RedactionPolicy(
        domain="platform", feature="intent.gateway", mask_identity=True,
        use_presidio_ner=False, link_hosts=HOSTS))
    assert out == "https://reqs.frt.vn/issues/?filter=0912345678 gọi «TAXID_1» nhé"


def test_ner_phone_in_declared_link_stays_outside_masks(stub_ner):
    link = "https://reqs.frt.vn/issues/?filter=0912345678"
    text = f"{link} hoặc gọi 0987654321"
    stub_ner([("PHONE_NUMBER", "0912345678"), ("PHONE_NUMBER", "0987654321")])
    out = ner.run_ner(text, TokenMap(), link_hosts=HOSTS)
    assert out == f"{link} hoặc gọi «PHONE_NUMBER_1»"
    # No declared host ⇒ today's behaviour: both masked.
    assert "0912345678" not in ner.run_ner(text, TokenMap())


def test_assert_no_leak_agrees_with_the_declared_hosts(no_ner):
    policy = RedactionPolicy(domain="platform", feature="intent.gateway",
                             mask_identity=True, use_presidio_ner=False, link_hosts=HOSTS)
    text = "https://confluence.frt.vn/spaces/TOS/pages/308347355123/T CCCD 012345678901"
    out, _ = Redactor().redact(text, policy)
    Redactor().assert_no_leak(out, text, policy)  # the kept page id is not a leak
    with pytest.raises(AssertionError):
        Redactor().assert_no_leak(text, text, policy)  # the CCCD outside the link is


# ── rule 1: the regex layer ──────────────────────────────────────────────────

def test_regex_name_never_starts_inside_a_link(no_ner):
    """Red when removed: ``_RE_VN_NAME`` matched "Abc Nguyễn Văn An" across the link end."""
    text = "https://x.test/Abc Nguyễn Văn An"
    out, tm = Redactor().redact(text, no_ner)
    assert out == "https://x.test/Abc «NAME_1»"
    assert tm.items() == [("«NAME_1»", "Nguyễn Văn An")]


# ── no regression outside links ──────────────────────────────────────────────

def test_outside_links_everything_masks_as_before(no_ner):
    text = (f"SĐT 0912345678, CCCD 012345678901, MST 0101234567, anh Nguyễn Văn An "
            f"xin vào {JIRA}")
    out, _ = Redactor().redact(text, RedactionPolicy(
        domain="platform", feature="intent.gateway", mask_identity=True,
        use_presidio_ner=False, link_hosts=HOSTS))
    for value in ("0912345678", "012345678901", "0101234567", "Nguyễn Văn An"):
        assert value not in out
    assert out.endswith(f"xin vào {JIRA}")


def test_text_without_links_is_unchanged_by_the_hosts(stub_ner):
    text = "Contact John Smith at 0912345678 or a.b@gmail.com"
    hits = [("PERSON", "John Smith"), ("PHONE_NUMBER", "0912345678"),
            ("EMAIL_ADDRESS", "a.b@gmail.com")]
    stub_ner(hits)
    with_hosts = ner.run_ner(text, TokenMap(), link_hosts=HOSTS)
    stub_ner(hits)
    assert with_hosts == ner.run_ner(text, TokenMap())
    assert with_hosts == "Contact «NAME_1» at «PHONE_NUMBER_1» or «EMAIL_ADDRESS_1»"


# ── the real engine, gateway policy (skipped without presidio) ──────────────

def _presidio_available() -> bool:
    try:
        import presidio_analyzer  # noqa: F401
        return True
    except ImportError:
        return False


@pytest.mark.skipif(not _presidio_available(), reason="presidio-analyzer not installed")
@pytest.mark.parametrize("text", [
    f"cho em vào {JIRA} nhé",
    f"cho DatNM11 vào {JIRA}",
    f"xin quyền vào {JIRA}",
    SAMPLE,
    "https://confluence.frt.vn/pages/viewpage.action?pageId=3083473551&spaceKey=TOS",
    "https://confluence.frt.vn/pages/viewpage.action?pageId=308347355123&spaceKey=TOS",
    "https://confluence.frt.vn/spaces/TOS/pages/308347355123/Title",
    "https://reqs.frt.vn/issues/?filter=0912345678",
])
def test_real_engine_keeps_the_turn_and_its_link(text):
    ner.reset_state()
    assert _redact(text, HOSTS) == text


@pytest.mark.skipif(not _presidio_available(), reason="presidio-analyzer not installed")
def test_real_engine_still_masks_pii_around_a_link():
    ner.reset_state()
    text = (f"anh Nguyễn Văn An SĐT 0912345678 CCCD 012345678901 mail a.b@gmail.com "
            f"xin vào {JIRA}")
    out = _redact(text, HOSTS)
    for value in ("Nguyễn Văn An", "0912345678", "012345678901", "a.b@gmail.com"):
        assert value not in out
    assert JIRA in out
