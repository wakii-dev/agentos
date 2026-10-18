"""The shift-status vocabulary must cross every language boundary.

``runs.status`` is owned in ONE place — ``migrations/_status_vocab.py`` — and the
DDL is rendered from it, so the database can never disagree. Everything outside
Python learns the vocabulary from ``contracts/``: the OpenAPI ``RunStatus`` enum
and the published chat-card schema, from which ``make contracts-gen`` writes the
TypeScript, Python and Rust clients.

This file is the gate for that second half, and it exists because the first half
passing is not enough. The BYOT slice widened ``runs.status`` with
``awaiting_login`` (spec ``v3-teach-byot`` O-5: the shift parks because the
person it acts for has no live login session, and resumes by signal). The
database, the chat cards and the relay all learned it; the contract did not. So:

* ``contracts/openapi`` still published seven statuses, so every generated client
  was missing one;
* the generated Rust ``ChatCardPhase`` had no ``AwaitingLogin`` variant, and the
  enum is closed (``cargo typify`` emits no ``#[serde(other)]``), so the frame
  about a parked shift would not deserialise at all;
* Cowork's ``RUN_PHASES`` rejected the card, and the portal's "Đang chờ" tab
  filtered the status out — the person who had to sign in was the one person
  never told.

Every assertion below is driven by the vocabulary itself rather than a list
repeated here, so the next value added to ``runs.status`` is red everywhere it
has not travelled yet — which is the only way this class of gap gets caught
before a user hits it.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest
import yaml

from services.runtime.ai import chat_card_schema as cards
from services.runtime.migrations import _status_vocab as vocab

ROOT = Path(__file__).resolve().parents[2]
OPENAPI = ROOT / "contracts/openapi/agentos-core.yaml"
CHAT_CARD = ROOT / "contracts/schemas/chat-card.schema.json"
GEN_TS_OPENAPI = ROOT / "contracts/generated/ts/openapi.ts"
GEN_TS_SCHEMAS = ROOT / "contracts/generated/ts/schemas.ts"
GEN_RS = ROOT / "contracts/generated/rust/schemas.rs"

#: The owner. Everything else in this file is compared against it.
RUN_STATUSES = vocab.values("runs", "status")


@pytest.fixture(scope="module")
def openapi() -> dict:
    return yaml.safe_load(OPENAPI.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def chat_card_doc() -> dict:
    return json.loads(CHAT_CARD.read_text(encoding="utf-8"))


def _run_status_card(doc: dict) -> dict:
    """The ``run_status`` branch of the published chat-card union."""
    for branch in doc["oneOf"]:
        if branch["properties"]["card"]["enum"] == ["run_status"]:
            return branch
    raise AssertionError("the published chat-card union has no run_status card")


def test_the_vocabulary_is_not_empty_and_includes_the_byot_park_state():
    # A gate driven by an empty list is always green, which is worse than no gate.
    assert len(RUN_STATUSES) >= 7
    assert "awaiting_login" in RUN_STATUSES, (
        "spec v3-teach-byot O-5 needs a non-terminal park state in runs.status")


class TestPublishedContract:
    """contracts/ is what every non-Python client reads. It must match the owner."""

    def test_openapi_run_status_enum_is_the_check_constraint_vocabulary(self, openapi):
        published = tuple(openapi["components"]["schemas"]["RunStatus"]["enum"])
        assert published == RUN_STATUSES

    def test_the_published_chat_card_schema_is_the_python_owners_output(self, chat_card_doc):
        # The JSON file is a DUMP of ai/chat_card_schema.chat_card_schema(), not a
        # hand-written document (handoff v3-golden2-leave-chat-done §"IR-C3").
        # Comparing the whole document — not just the phase enum — is what makes a
        # stale dump of ANY card impossible to miss: that is exactly how
        # `awaiting_login` went missing here while the Python side was correct.
        assert chat_card_doc == cards.chat_card_schema()

    def test_the_published_run_status_card_admits_every_phase(self, chat_card_doc):
        phases = tuple(_run_status_card(chat_card_doc)["properties"]["phase"]["enum"])
        assert phases == cards.RUN_PHASES == RUN_STATUSES


class TestGeneratedClients:
    """`make contracts-gen` output. A missing value here is a client that cannot
    even parse the frame, so these are not cosmetic."""

    def test_generated_python_openapi_enum(self):
        from contracts.generated.python.openapi_models import RunStatus

        assert tuple(member.value for member in RunStatus) == RUN_STATUSES

    def test_generated_python_schema_phase_enum(self):
        from contracts.generated.python.schemas import Phase

        assert tuple(member.value for member in Phase) == cards.RUN_PHASES

    def test_generated_typescript_carries_every_status(self):
        openapi_ts = GEN_TS_OPENAPI.read_text(encoding="utf-8")
        schemas_ts = GEN_TS_SCHEMAS.read_text(encoding="utf-8")
        missing = [
            status for status in RUN_STATUSES
            if f'"{status}"' not in openapi_ts or f'"{status}"' not in schemas_ts
        ]
        assert missing == [], "run `make contracts-gen` — the TS clients are stale"

    def test_generated_rust_enum_parses_every_status(self):
        rust = GEN_RS.read_text(encoding="utf-8")
        missing = [
            status for status in cards.RUN_PHASES
            if f'#[serde(rename = "{status}")]' not in rust
            or f'"{status}" => Ok(' not in rust
        ]
        # ChatCardPhase::from_str returns Err for an unknown value and the enum has
        # no #[serde(other)] fallback, so a missing arm is a frame the Rust side
        # drops rather than a label it renders oddly.
        assert missing == [], "run `make contracts-gen` — the Rust client is stale"


class TestParkedIsNotTerminal:
    """O-5 / AD-4: a parked shift ends the TURN, never the shift."""

    def test_every_parked_phase_is_in_the_vocabulary_and_not_terminal(self):
        assert cards.PARKED_RUN_PHASES
        for phase in cards.PARKED_RUN_PHASES:
            assert phase in RUN_STATUSES
            assert phase not in cards.TERMINAL_RUN_PHASES

    def test_awaiting_login_is_parked(self):
        assert "awaiting_login" in cards.PARKED_RUN_PHASES

    def test_every_phase_has_vietnamese_copy_for_the_person_waiting(self):
        from services.runtime.ai.chat_cards import _PHASE_TEXT

        missing = [phase for phase in cards.RUN_PHASES if not _PHASE_TEXT.get(phase)]
        assert missing == []
