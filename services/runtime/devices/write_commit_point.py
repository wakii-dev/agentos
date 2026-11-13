"""Where a recorded write pauses on a person's machine (spec mcp-enablement R-13,
B 2026-10-21 TD-0675). Split out of ``write_approvals`` for the size budget
(rules §6.2); ``write_approvals`` re-exports every name here, so callers keep one
import.

Harness mapping (rules §0): **Validation** — the pause point is computed
deterministically from the recorded steps, never guessed on the machine; a
recording whose pause point cannot be located is refused at dispatch
(``recording_invalid``).

B's rule (TD-0675): the machine pauses at the EARLIEST of the marked submit step and
the first state-changing step once filling starts. It may ask early; it must never
write before asking. "State-changing" (:func:`is_state_changing`):

* a step the recorder marked ``submits`` (a submit-type control, or the default
  button an Enter in a field activated);
* a click (including an SPA "Lưu" of ``type=button``), a navigation (a page load),
  a download, a page opened or closed (:data:`STATE_CHANGING_ACTIONS`);
* an ``input``/``select`` whose change caused a postback / navigation — the
  recorder's ``navigates`` flag (``RECORDED_STEP_SCHEMA.navigates``), or the next
  recorded step being a ``navigate``.
"""
from __future__ import annotations

from .replay_payload import ReplayPayloadError

#: Recorded actions that put a value into the form.
FIELD_ACTIONS: frozenset[str] = frozenset({"input", "select"})
#: The recorder's explicit marker on the step that submits (AD-R13-1,
#: ``RECORDED_STEP_SCHEMA.submits``; set by ``record.ts`` on a submit-type control).
SUBMIT_MARKER = "submits"
#: The recorder's flag on an ``input``/``select`` after which the main frame
#: committed a new document (an ASP.NET postback reloads the SAME url) — C-2.
NAVIGATES_FLAG = "navigates"
#: Steps that change state on the portal by their action alone: a click (an Enter
#: is recorded as the default button's click), a navigation, a download, a page
#: opened / closed.
STATE_CHANGING_ACTIONS: frozenset[str] = frozenset(
    {"click", "navigate", "download", "new_page", "close_page"})
#: The sign-in boundary the recorder inserts (``record.ts::withLoginPhaseMarker``).
#: The extension never replays a step up to and including the FIRST marker
#: (``steps.ts::replayStartIndex``), so those steps are neither filled nor submitted
#: on the machine and must not be part of what the person confirms.
LOGIN_PHASE_END = "__login_phase_end"


def _seq_of(step: dict, recording_hint: str) -> int:
    seq = step.get("seq")
    if isinstance(seq, bool) or not isinstance(seq, int) or seq < 0:
        raise ReplayPayloadError(
            "recording_invalid",
            f"Bản ghi thao tác{recording_hint} có bước thiếu số thứ tự (seq) — máy không "
            "thể dừng đúng trước bước gửi biểu mẫu.")
    return seq


def replayed_steps(steps: list[dict]) -> list[dict]:
    """The steps the extension actually replays: everything after the FIRST
    ``__login_phase_end`` (``replayStartIndex`` — same rule, same marker), else all.
    A sign-in field is typed by the person, not by the replay, so a summary that
    listed it would never match what the machine filled (``write_confirm_mismatch``
    on every run of a recording made behind a login)."""
    marker = next((i for i, s in enumerate(steps) if s.get("action") == LOGIN_PHASE_END),
                  None)
    return list(steps) if marker is None else list(steps[marker + 1:])


def _assert_ordered_seqs(steps: list[dict], hint: str) -> None:
    """The machine pauses by ``seq`` and the summary selects fields by ``seq``: a
    duplicate or out-of-order ``seq`` would let a step slip past the pause (or be
    summarised twice and refused on the host, which then fell back to a plain
    replay). Fail closed at dispatch."""
    seqs = [_seq_of(step, hint) for step in steps]
    if any(b <= a for a, b in zip(seqs, seqs[1:])):
        raise ReplayPayloadError(
            "recording_invalid",
            f"Bản ghi thao tác{hint} có số thứ tự (seq) trùng hoặc lộn xộn — máy không "
            "thể dừng đúng trước bước gửi biểu mẫu.")


def is_state_changing(steps: list[dict], index: int) -> bool:
    """Can ``steps[index]`` change state on the portal? (TD-0675, C-5.)"""
    step = steps[index]
    action = step.get("action")
    if step.get(SUBMIT_MARKER) is True or action in STATE_CHANGING_ACTIONS:
        return True
    if action in FIELD_ACTIONS:
        following = steps[index + 1] if index + 1 < len(steps) else {}
        return step.get(NAVIGATES_FLAG) is True or following.get("action") == "navigate"
    return False


def commit_point(steps: list[dict], *, recording_id: str = "") -> int:
    """``seq`` of the step the machine must NOT run before a signed reference.

    * The recording fills a field: the FIRST state-changing step at or after the
      first ``input``/``select`` (the first field itself counts when its change
      navigates). A ``submits`` marker BEFORE filling begins (a search submitted to
      find the record) is not this form's submit and never counts.
    * It fills no field (a click "Duyệt"; an old download recording now treated as a
      write): the first state-changing step after the opening run of leading
      ``navigate`` steps (opening the portal is not the write).

    Raises ``ReplayPayloadError("recording_invalid")`` when there is no such step: a
    write we cannot locate is refused at dispatch, never guessed at on the machine. The
    message names both remedies: an unclassified (NULL ⇒ write, TD-0674) lookup with
    no state-changing step is resolved by classifying it read, not by re-recording."""
    hint = f" {recording_id!r}" if recording_id else ""
    _assert_ordered_seqs(steps, hint)
    first_field = next((i for i, s in enumerate(steps) if s.get("action") in FIELD_ACTIONS),
                       None)
    if first_field is not None:
        start = first_field
    else:
        start = next((i for i, s in enumerate(steps) if s.get("action") != "navigate"),
                     len(steps))
    commit = next((i for i in range(start, len(steps)) if is_state_changing(steps, i)), None)
    if commit is None:
        raise ReplayPayloadError(
            "recording_invalid",
            f"Bản ghi thao tác{hint} không có bước gửi/ghi nào — không xác định được lúc "
            "gửi để hỏi xác nhận. Nếu bản ghi chỉ tra cứu / tải về, hãy đặt Loại thao tác "
            "là \"Chỉ đọc\" trong form Dạy việc; nếu nó gửi dữ liệu, hãy ghi lại bước bấm "
            "\"Gửi\"/\"Tạo\".")
    return _seq_of(steps[commit], hint)


__all__ = [
    "FIELD_ACTIONS",
    "LOGIN_PHASE_END",
    "NAVIGATES_FLAG",
    "STATE_CHANGING_ACTIONS",
    "SUBMIT_MARKER",
    "commit_point",
    "is_state_changing",
    "replayed_steps",
]
