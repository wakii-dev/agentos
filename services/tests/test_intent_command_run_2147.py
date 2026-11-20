"""#2147 — "Chạy quy trình INC-15.1 cho ticket TADS-67090" is the run, not its status read.

Pure (no PG, no model): the gateway's status→run choke point and the generated
examples a workflow named by its code gets.
"""
from __future__ import annotations

import pytest

from services.runtime.intent import examples
from services.runtime.intent.context import AllowedLabels
from services.runtime.intent.grounding import status_or_run

NAMES = {
    "wf_a": "INC-15.1 - Đơn hàng hủy nhưng không hoàn điểm Fsell – Đơn hàng đã hủy",
    "wf_b": "Đơn hàng hủy nhưng không hoàn điểm Fsell – Đơn hàng đã hủy nhưng điểm bị book",
}


def _allowed(names=NAMES):
    labels = tuple(f"{p}:{w}" for w in names for p in ("workflow", "status")) + ("status",)
    return AllowedLabels(labels=labels, titles={x: x for x in labels}, capped=(), names=dict(names))


@pytest.mark.parametrize("text", [
    "Chạy quy trình INC-15.1 cho ticket TADS-67090",
    "khởi chạy quy trình INC-15.1 cho ticket TADS-67090",
    "làm quy trình INC-15.1 cho ticket TADS-67090",
])
@pytest.mark.parametrize("label", ["status:wf_a", "status:wf_b", "status"])
def test_a_run_command_that_landed_on_status_becomes_the_run(text, label):
    """Pure part of the fix: the status→run swap the gateway applies to any chosen status label."""
    assert status_or_run(label, text, _allowed()) == "workflow:wf_a"


@pytest.mark.parametrize("text", [
    "INC-15.1 chạy tới đâu rồi",          # progress question: stays a read
    "lần chạy gần nhất của INC-15.1",
    "INC-15.1 gồm những bước nào?",       # a question is no command
])
def test_a_progress_or_question_turn_stays_a_status_read(text):
    assert status_or_run("status:wf_a", text, _allowed()) == "status:wf_a"


def test_a_command_naming_no_workflow_stays_a_status_read():
    assert status_or_run("status", "chạy quy trình không tồn tại cho ticket X",
                         _allowed()) == "status"


def test_a_workflow_the_caller_may_not_run_is_never_offered():
    allowed = AllowedLabels(labels=("status:wf_a", "status"), titles={}, capped=(),
                            names=dict(NAMES))
    assert status_or_run("status:wf_a", "chạy quy trình INC-15.1 cho ticket K",
                         allowed) == "status:wf_a"


def test_a_workflow_named_by_its_code_gets_code_examples():
    texts = examples.workflow_example_texts(NAMES["wf_a"])
    assert "chạy quy trình inc-15.1 cho ticket" in texts["workflow"]
    assert "inc-15.1 chạy tới đâu rồi" in texts["status"]
    # the status read keeps its own rows; no run example is a progress question
    assert not any("tới đâu" in t for t in texts["workflow"])


def test_a_name_without_a_code_gets_no_code_examples():
    texts = examples.workflow_example_texts(NAMES["wf_b"])
    assert not any("cho ticket" in t for t in texts["workflow"])
