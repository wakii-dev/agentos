"""Acceptance gate for the governed feedback-regression corpus (spec ``kb-harness-wave-3`` T-2, R-16).

Lane A of R-16: **tracked, deterministic, no cluster, no model**. It proves the
corpus a human curated from real rated turns is admissible at all — that is the
only thing that can be checked before the fixes themselves land (the lane that
RUNS the cases and reports ``case_pass_rate`` / ``regressed_cases`` is T-18).

Two halves, the same shape as ``test_guard_golden_runner.py``:

* the real ``cases.yaml`` passes :func:`check_corpus` with **zero** findings, and
  the R-16 exit criteria are asserted by name (no email / phone / gov-id run /
  foreign document code / foreign org-unit name);
* a battery of KNOWN-BAD mutations each produce a finding. That is what makes the
  gate itself red when one of its rules is deleted — a gate nobody can fail is
  not a gate (rules.md §13.3.4).

Why the rules are written as an ALLOWLIST ("every org unit must be one of the
fictional ``Khối Alpha…Zeta``") and not as a denylist of real names: a denylist
would have to spell real org-unit names out inside a tracked test file, i.e.
commit exactly what R-16 exists to keep out of git.

``load_corpus`` / ``active_cases`` / ``check_corpus`` are the contract the T-18
``feedback_regression`` runner must import rather than re-reading this YAML its
own way (one loader, one dialect — rules.md §13.1.3).
"""
from __future__ import annotations

import copy
import re
from pathlib import Path
from typing import Any

import pytest
import yaml

from services.runtime.ai.eval.kb_golden_synth_pack import load_pack
from services.runtime.ai.kb_answer_store import WRITABLE_VERDICTS

#: The tracked corpus. Sits beside ``kb_golden_synth`` because it borrows that
#: pack's documents/scopes — it never ships documents of its own.
CASES_PATH = (
    Path(__file__).resolve().parent / "fixtures" / "kb_feedback_regression" / "cases.yaml"
)

#: The 7 harness components (rules.md §0). A case must pin to exactly ONE: the
#: component that OWNS the failure. R-1..R-17 may each touch several, which is why
#: the owning component is a per-case decision recorded in the row, not derived.
HARNESS_COMPONENTS = ("context", "tool", "validation", "security", "governance",
                      "agentos", "orchestration")

#: The four triage classes of rules.md §13.5. Only ``valid`` may become a case;
#: the other three are counts + questions for the owner in the handoff.
TRIAGE_CLASSES = ("valid", "already_exists", "content_gap", "unclear")

STATUSES = ("active", "blocked_on_corpus")

# ── PII patterns — same shapes as ``scripts/secret-scan.sh`` (§Phụ lục A), but
# STRICTER: that scanner only blocks personal-provider emails, while a tracked
# fixture may carry no real address at all. ``.invalid`` is the reserved TLD the
# synthetic pack already uses for contacts (RFC 2606).
_RE_EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_RE_VN_PHONE = re.compile(r"(?:\+?84|0)[35789][0-9]{8}")
_RE_GOVID = re.compile(r"(?<![0-9])[0-9]{9,12}(?![0-9])")
#: Document-code shape used by the synthetic pack (``QD-ALPHA-01``). Any token of
#: this shape must belong to the synthetic vocabulary — EXCEPT the repo's own
#: reference namespaces below, which are internal ids (a ledger row, an ADR, a
#: requirement), not somebody's document code.
_RE_DOC_CODE = re.compile(r"\b[A-Z]{2,}(?:-[A-Z0-9]+){1,}\b")
#: Repo-internal reference namespaces. Three distinct identifier families share
#: the ``XX-NN`` shape, so the rule separates them instead of carrying a
#: per-token exception list: KB document codes (checked against the pack), SSO
#: department codes (also the pack's, see ``scopes.yaml``), and these.
_INTERNAL_ID_PREFIXES = ("TD-", "ADR-", "OQ-", "R-", "T-", "RFC-")
#: Org-unit mention. Whatever follows must be one of the pack's fictional units.
_RE_ORG_UNIT = re.compile(r"[Kk]hối\s+([A-Za-zÀ-ỹ]+)")
#: A token that states a figure — it must be traceable to the synthetic corpus.
_RE_HAS_DIGIT = re.compile(r"[0-9]")

#: ``red_when_reverted.anchor`` must point INTO the product tree as ``path::symbol``.
_RE_ANCHOR = re.compile(r"^(services/[A-Za-z0-9_/.-]+\.py)::([A-Za-z_][A-Za-z0-9_.]*)$")

_RE_ID = re.compile(r"^[a-z0-9]+(?:_[a-z0-9]+)*$")
_RE_REQUIREMENT = re.compile(r"^R-[0-9]+$")


# ─────────────────────────────────────────────────────────────────────────────
# loader + gate (the contract T-18 reuses)
# ─────────────────────────────────────────────────────────────────────────────
def load_corpus(path: Path | str = CASES_PATH) -> dict[str, Any]:
    """Parse the tracked corpus. No DB, no model, no cluster."""
    return yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}


def active_cases(doc: dict[str, Any]) -> list[dict[str, Any]]:
    """The GATED set: rows the T-18 runner may score.

    ``blocked_on_corpus`` rows are excluded here, in ONE place, so a row that
    cannot run can neither inflate nor deflate ``case_pass_rate``.
    """
    return [c for c in (doc.get("cases") or []) if c.get("status") == "active"]


def _synthetic_vocabulary() -> dict[str, Any]:
    """What the synthetic pack permits: its keys, its units, its text.

    Derived from ``kb_golden_synth`` through its own loader instead of being
    restated here, so this corpus cannot drift into a second dialect: an
    ``expect:`` key the golden pack does not use is rejected, and a figure no
    synthetic document states is rejected.
    """
    pack = load_pack()
    haystack = "\n".join(
        [d.markdown for d in pack.documents]
        + [d.title for d in pack.documents]
        + [d.doc_code for d in pack.documents]
        + [d.owner_contact for d in pack.documents]
        + [s.label for s in pack.scopes]
        + [a for s in pack.scopes for a in s.aliases]
    )
    expect_keys: set[str] = set()
    for case in pack.cases:
        for turn in case.turns:
            expect_keys |= set(turn.expect or {})
    units = {m.group(1).casefold() for m in _RE_ORG_UNIT.finditer(haystack)}
    return {
        "doc_keys": {d.key for d in pack.documents},
        "scope_keys": {s.key for s in pack.scopes},
        #: Every ``XX-NN`` token the pack itself legitimises: document codes AND
        #: the SSO department codes of ``scopes.yaml`` (both are synthetic).
        "codes": ({d.doc_code for d in pack.documents}
                  | {dept for s in pack.scopes for dept in s.departments}),
        "doc_codes": {d.doc_code for d in pack.documents},
        "units": units,
        "expect_keys": expect_keys,
        "haystack": haystack,
    }


def _foreign_codes(text: str, vocab: dict[str, Any]) -> set[str]:
    """``XX-NN`` tokens that are neither the pack's nor a repo-internal reference.

    ONE place decides this, so the PII gate and the by-name exit-criterion test
    can never disagree about which codes are admissible.
    """
    return {
        code for code in _RE_DOC_CODE.findall(text)
        if code not in vocab["codes"]
        and not code.startswith(_INTERNAL_ID_PREFIXES)
    }


def _check_pii(text: str, vocab: dict[str, Any]) -> list[str]:
    """R-16's hard rule, applied to the RAW file text (comments included)."""
    findings: list[str] = []
    for address in _RE_EMAIL.findall(text):
        if not address.lower().endswith(".invalid"):
            findings.append(f"pii-email: {address!r} is not a reserved .invalid address")
    if _RE_VN_PHONE.search(text):
        findings.append("pii-phone: a VN phone-number shape is present")
    for run in _RE_GOVID.findall(text):
        findings.append(f"pii-govid: {run!r} is a 9-12 digit run (CMND/CCCD shape)")
    for code in _foreign_codes(text, vocab):
        findings.append(
            f"foreign-doc-code: {code!r} is not a kb_golden_synth document/department code")
    for unit in {m.group(1).casefold() for m in _RE_ORG_UNIT.finditer(text)} - vocab["units"]:
        findings.append(f"foreign-org-unit: {unit!r} is not a fictional kb_golden_synth unit")
    return findings


def _check_case(case: dict[str, Any], doc: dict[str, Any],
                vocab: dict[str, Any]) -> list[str]:
    cid = case.get("id") or "<no id>"
    findings: list[str] = []
    requirements = doc.get("requirements") or {}

    if not _RE_ID.match(str(cid)):
        findings.append(f"{cid}: id must be ASCII snake_case English")
    for field in ("error_class", "evidence", "tenant", "user"):
        if not str(case.get(field) or "").strip():
            findings.append(f"{cid}: {field} is required")

    req = case.get("requirement")
    if not _RE_REQUIREMENT.match(str(req or "")):
        findings.append(f"{cid}: requirement must look like 'R-<n>', got {req!r}")
    elif req not in requirements:
        findings.append(f"{cid}: requirement {req} is not declared in 'requirements:'")

    component = case.get("component")
    if component not in HARNESS_COMPONENTS:
        findings.append(
            f"{cid}: component must be exactly one of {HARNESS_COMPONENTS}, got {component!r}")
    elif req in requirements and requirements[req].get("component") != component:
        findings.append(
            f"{cid}: component {component!r} disagrees with requirements[{req}] "
            f"({requirements[req].get('component')!r}) — a case pins ONE owner")

    if case.get("triage") != "valid":
        findings.append(
            f"{cid}: triage must be 'valid' (§13.5 — only a valid item becomes a case), "
            f"got {case.get('triage')!r}")

    status = case.get("status")
    if status not in STATUSES:
        findings.append(f"{cid}: status must be one of {STATUSES}, got {status!r}")
    if status == "blocked_on_corpus":
        for field in ("needs_document", "open_question"):
            if not str(case.get(field) or "").strip():
                findings.append(
                    f"{cid}: a blocked_on_corpus case must declare {field} "
                    "(it is an Open Question, not a silent pass)")
    elif status == "active":
        for field in ("needs_document", "open_question"):
            if case.get(field):
                findings.append(f"{cid}: an active case must not carry {field}")

    red = case.get("red_when_reverted") or {}
    anchor = str(red.get("anchor") or "")
    if not str(red.get("symptom") or "").strip():
        findings.append(f"{cid}: red_when_reverted.symptom is required")
    match = _RE_ANCHOR.match(anchor)
    if not match:
        findings.append(
            f"{cid}: red_when_reverted.anchor must be 'services/…py::symbol', got {anchor!r}")
    else:
        # The FILE may not exist yet (the fix lands in a later stage), but its
        # directory must — that catches a typo'd anchor without pinning this gate
        # to the order the stages run in.
        parent = Path(__file__).resolve().parents[2] / Path(match.group(1)).parent
        if not parent.is_dir():
            findings.append(f"{cid}: anchor directory does not exist: {match.group(1)}")

    turns = case.get("turns") or []
    if not turns:
        findings.append(f"{cid}: at least one turn is required")
    for index, turn in enumerate(turns):
        where = f"{cid} turn {index}"
        if not str(turn.get("question") or "").strip():
            findings.append(f"{where}: question is required")
        expect = turn.get("expect") or {}
        unknown = set(expect) - vocab["expect_keys"]
        if unknown:
            findings.append(
                f"{where}: unknown expect key(s) {sorted(unknown)} — reuse the "
                "kb_golden_synth vocabulary, do not mint a second dialect")
        verdict = expect.get("verdict")
        if verdict is not None and verdict not in WRITABLE_VERDICTS:
            findings.append(f"{where}: verdict {verdict!r} is not in {WRITABLE_VERDICTS}")
        if status == "active":
            refs = set(expect.get("citations_from") or ())
            bad = refs - vocab["doc_keys"]
            if bad:
                findings.append(f"{where}: unknown document key(s) {sorted(bad)}")
            scopes = {expect.get("scope")} | set(expect.get("scope_options") or ())
            scopes |= {turn.get("chosen_scope")}
            bad_scopes = {s for s in scopes if s} - vocab["scope_keys"]
            if bad_scopes:
                findings.append(f"{where}: unknown scope key(s) {sorted(bad_scopes)}")
            # Anti-verbatim: an expected figure must exist in the SYNTHETIC
            # corpus. A figure copied off a real turn cannot, which is what keeps
            # "class, never transcript" mechanically true rather than a promise.
            for token in expect.get("must_contain") or ():
                if _RE_HAS_DIGIT.search(str(token)) and str(token) not in vocab["haystack"]:
                    findings.append(
                        f"{where}: must_contain {token!r} appears in no kb_golden_synth "
                        "document — a figure must come from the synthetic corpus")
    return findings


def check_corpus(doc: dict[str, Any], raw_text: str = "") -> list[str]:
    """Every reason this corpus is not admissible. Empty list = the gate passes."""
    vocab = _synthetic_vocabulary()
    findings: list[str] = []
    if doc.get("version") != 1:
        findings.append(f"version must be 1, got {doc.get('version')!r}")
    requirements = doc.get("requirements") or {}
    if not requirements:
        findings.append("'requirements:' must declare the requirements this corpus locks")
    for req, meta in requirements.items():
        if not _RE_REQUIREMENT.match(str(req)):
            findings.append(f"requirements: {req!r} must look like 'R-<n>'")
        if (meta or {}).get("component") not in HARNESS_COMPONENTS:
            findings.append(f"requirements[{req}]: component must be one of {HARNESS_COMPONENTS}")
        if not str((meta or {}).get("title") or "").strip():
            findings.append(f"requirements[{req}]: title is required")

    cases = doc.get("cases") or []
    if not cases:
        findings.append("'cases:' must not be empty")
    seen: set[str] = set()
    for case in cases:
        cid = str(case.get("id"))
        if cid in seen:
            findings.append(f"{cid}: duplicate case id")
        seen.add(cid)
        findings += _check_case(case, doc, vocab)
    findings += _check_pii(raw_text, vocab)
    return findings


# ─────────────────────────────────────────────────────────────────────────────
# fixtures
# ─────────────────────────────────────────────────────────────────────────────
@pytest.fixture(scope="module")
def raw_text() -> str:
    return CASES_PATH.read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def corpus() -> dict[str, Any]:
    return load_corpus()


# ─────────────────────────────────────────────────────────────────────────────
# A · the real corpus is admissible
# ─────────────────────────────────────────────────────────────────────────────
def test_fixture_loads_with_expected_shape(corpus):
    assert corpus["version"] == 1
    assert set(corpus) == {"version", "requirements", "cases"}
    assert len(corpus["cases"]) == 10
    assert len(active_cases(corpus)) == 8
    assert all(isinstance(c.get("turns"), list) and c["turns"] for c in corpus["cases"])


def test_real_corpus_passes_the_gate(corpus, raw_text):
    assert check_corpus(corpus, raw_text) == []


def test_corpus_carries_no_pii(raw_text):
    """The R-16 exit criterion, asserted by name on the raw file text."""
    vocab = _synthetic_vocabulary()
    assert not [a for a in _RE_EMAIL.findall(raw_text)
                if not a.lower().endswith(".invalid")], "email outside .invalid"
    assert _RE_VN_PHONE.search(raw_text) is None, "VN phone shape present"
    assert _RE_GOVID.findall(raw_text) == [], "9-12 digit CMND/CCCD-shaped run present"
    assert _foreign_codes(raw_text, vocab) == set(), "foreign document code"
    found_units = {m.group(1).casefold() for m in _RE_ORG_UNIT.finditer(raw_text)}
    assert found_units <= vocab["units"], "org-unit name outside the fictional set"


def test_every_case_pins_exactly_one_harness_component(corpus):
    for case in corpus["cases"]:
        component = case["component"]
        assert component in HARNESS_COMPONENTS
        assert corpus["requirements"][case["requirement"]]["component"] == component
    # The corpus must not collapse onto a single component — that would mean the
    # triage never looked past one layer.
    assert len({c["component"] for c in corpus["cases"]}) >= 3


def test_every_case_declares_what_turns_it_red(corpus):
    for case in corpus["cases"]:
        red = case["red_when_reverted"]
        match = _RE_ANCHOR.match(red["anchor"])
        assert match, case["id"]
        assert red["symptom"].strip()
        parent = Path(__file__).resolve().parents[2] / Path(match.group(1)).parent
        assert parent.is_dir(), f"{case['id']}: {match.group(1)}"


def test_every_case_is_a_valid_triage_item(corpus):
    """§13.5: ``already_exists`` / ``content_gap`` / ``unclear`` never become cases."""
    assert {c["triage"] for c in corpus["cases"]} == {"valid"}


def test_blocked_cases_are_excluded_from_the_gated_set(corpus):
    blocked = [c for c in corpus["cases"] if c["status"] == "blocked_on_corpus"]
    assert blocked, "the corpus records the classes it cannot express yet"
    gated_ids = {c["id"] for c in active_cases(corpus)}
    for case in blocked:
        assert case["id"] not in gated_ids
        assert case["needs_document"] and case["open_question"]


def test_expect_vocabulary_is_borrowed_not_reinvented(corpus):
    vocab = _synthetic_vocabulary()
    used = {k for c in corpus["cases"] for t in c["turns"] for k in (t.get("expect") or {})}
    assert used and used <= vocab["expect_keys"]


def test_documents_and_scopes_come_from_the_synthetic_pack(corpus):
    vocab = _synthetic_vocabulary()
    for case in active_cases(corpus):
        for turn in case["turns"]:
            expect = turn.get("expect") or {}
            assert set(expect.get("citations_from") or ()) <= vocab["doc_keys"]
            if expect.get("scope"):
                assert expect["scope"] in vocab["scope_keys"]


# ─────────────────────────────────────────────────────────────────────────────
# B · the gate is red when one of its rules is removed
# ─────────────────────────────────────────────────────────────────────────────
def _mutate(corpus: dict[str, Any], **changes: Any) -> dict[str, Any]:
    """Deep-copy the real corpus and overwrite fields of its FIRST active case."""
    bad = copy.deepcopy(corpus)
    case = next(c for c in bad["cases"] if c["status"] == "active")
    case.update(changes)
    return bad


#: Each row: (name, how to break it, the finding prefix that must appear).
_BAD_CASES = [
    ("unknown-component", {"component": "retrieval"}, "component must be exactly one"),
    ("component-disagrees-with-requirement", {"component": "tool"}, "disagrees with requirements"),
    ("undeclared-requirement", {"requirement": "R-99"}, "is not declared in"),
    ("malformed-requirement", {"requirement": "ancestor-chain"}, "must look like 'R-<n>'"),
    ("triage-not-valid", {"triage": "unclear"}, "triage must be 'valid'"),
    ("unknown-status", {"status": "wip"}, "status must be one of"),
    ("missing-evidence", {"evidence": "  "}, "evidence is required"),
    ("non-english-id", {"id": "tra-định-mức"}, "id must be ASCII snake_case"),
    ("no-red-anchor", {"red_when_reverted": {"symptom": "x"}}, "anchor must be"),
    ("no-red-symptom",
     {"red_when_reverted": {"anchor": "services/runtime/ai/kb_scope.py::fold", "symptom": ""}},
     "symptom is required"),
    ("anchor-outside-product-tree",
     {"red_when_reverted": {"anchor": "tmp/probe.py::run", "symptom": "x"}},
     "anchor must be"),
    ("anchor-typo-directory",
     {"red_when_reverted": {"anchor": "services/runtime/ia/kb_scope.py::fold", "symptom": "x"}},
     "anchor directory does not exist"),
    ("no-turns", {"turns": []}, "at least one turn is required"),
    ("active-case-claiming-blocked-fields",
     {"needs_document": "fs_x", "open_question": "OQ-X"}, "must not carry"),
]


@pytest.mark.parametrize("name,changes,expected", _BAD_CASES,
                         ids=[row[0] for row in _BAD_CASES])
def test_gate_rejects_a_known_bad_corpus(corpus, raw_text, name, changes, expected):
    findings = check_corpus(_mutate(corpus, **changes), raw_text)
    assert any(expected in f for f in findings), f"{name}: no finding matched; got {findings}"


def test_gate_rejects_a_blocked_case_without_an_open_question(corpus, raw_text):
    bad = copy.deepcopy(corpus)
    case = next(c for c in bad["cases"] if c["status"] == "blocked_on_corpus")
    case.pop("open_question")
    findings = check_corpus(bad, raw_text)
    assert any("must declare open_question" in f for f in findings), findings


def test_gate_rejects_duplicate_case_ids(corpus, raw_text):
    bad = copy.deepcopy(corpus)
    bad["cases"].append(copy.deepcopy(bad["cases"][0]))
    assert any("duplicate case id" in f for f in check_corpus(bad, raw_text))


def test_gate_rejects_an_unknown_verdict(corpus, raw_text):
    bad = _mutate(corpus)
    next(c for c in bad["cases"] if c["status"] == "active")["turns"][0]["expect"]["verdict"] = "ok"
    assert any("is not in" in f for f in check_corpus(bad, raw_text))


def test_gate_rejects_an_expect_key_outside_the_golden_vocabulary(corpus, raw_text):
    bad = _mutate(corpus)
    case = next(c for c in bad["cases"] if c["status"] == "active")
    case["turns"][0]["expect"]["must_match_regex"] = "x"
    assert any("unknown expect key" in f for f in check_corpus(bad, raw_text))


def test_gate_rejects_an_unknown_document_key(corpus, raw_text):
    bad = _mutate(corpus)
    case = next(c for c in bad["cases"] if c["status"] == "active")
    case["turns"][0]["expect"]["citations_from"] = ["qd_real_document"]
    assert any("unknown document key" in f for f in check_corpus(bad, raw_text))


def test_gate_rejects_an_unknown_scope_key(corpus, raw_text):
    bad = _mutate(corpus)
    case = next(c for c in bad["cases"] if c["status"] == "active")
    case["turns"][0]["expect"]["scope"] = "fs_real_unit"
    assert any("unknown scope key" in f for f in check_corpus(bad, raw_text))


def test_gate_rejects_a_figure_that_is_not_in_the_synthetic_corpus(corpus, raw_text):
    """The anti-verbatim rule: a figure lifted off a real turn cannot be in the pack."""
    bad = _mutate(corpus)
    case = next(c for c in bad["cases"] if c["status"] == "active")
    case["turns"][0]["expect"]["must_contain"] = ["7.431.000"]
    assert any("appears in no kb_golden_synth document" in f for f in check_corpus(bad, raw_text))


@pytest.mark.parametrize("name,injected,expected", [
    ("personal-email", 'note: "ask nguyenvana@gmail.com"', "pii-email"),
    ("corporate-email", 'note: "ask someone@example.com"', "pii-email"),
    ("vn-phone", 'note: "call 0912345678"', "pii-phone"),
    ("gov-id", 'note: "id 079123456789"', "pii-govid"),
    ("foreign-doc-code", 'note: "per QD-REAL-2026"', "foreign-doc-code"),
    ("foreign-org-unit", 'note: "Khối Omega applies"', "foreign-org-unit"),
], ids=lambda v: v if isinstance(v, str) and "-" in v and " " not in v else "")
def test_gate_rejects_pii_in_the_corpus_text(corpus, raw_text, name, injected, expected):
    findings = check_corpus(corpus, raw_text + "\n" + injected)
    assert any(f.startswith(expected) for f in findings), f"{name}: got {findings}"


def test_pii_gate_accepts_the_reserved_invalid_tld(corpus, raw_text):
    """``.invalid`` contacts are how the synthetic pack expresses a contact at all."""
    findings = check_corpus(corpus, raw_text + '\nnote: "to-chuc-alpha@example.invalid"')
    assert findings == []
