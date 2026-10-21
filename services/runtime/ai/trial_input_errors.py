"""Trial INPUT-provisioning failures (spec trial-sample-grounding, OQ-1 = 1-B / OQ-2 = 2-B).

ONE invariant, expressed as one small exception family: **no real data for an input ⇒ no
real verdict for that skill.** Not a synthesized stand-in, not the legacy mock — an honest
``simulated`` row carrying a reason the user can act on, and a ``skipped`` row for whatever
depended on it.

Why a new family instead of reusing ``OperationError``: these are detected BEFORE the
interpreter runs (while resolving the skill's input frames), so no op has failed and there is
nothing to report against an ``op_id``. They are the input-side twin of
``operations.fetch.FetchNotAvailable`` — which already means "this op had no real data, report
simulated" — and they are handled on the SAME honest path (``trial_runner._execute_skill`` →
``status/mode = "simulated"``), so the trial gains no new status vocabulary.

The bug this closes: a Mode-A trial whose upload sample never made it into the session ran on
a fabricated frame (columns invented as ``["txn_id", "amount"]``) and then reported
``[op_group_0:aggregate] aggregation field 'PHÁT SINH CÓ' absent from input columns`` — an
error that blames the user's column mapping for what was actually missing input data, while a
downstream skill re-synthesized its own frame and reported ``pass`` (a false green).
"""

from __future__ import annotations

from typing import Any


class TrialInputUnavailable(Exception):
    """A skill's trial input could not be provided from REAL data.

    Carries everything the honest ``simulated`` row needs: a machine-readable ``code``, a
    user-facing Vietnamese ``reason``, and the input/source it concerns. NEVER swallowed into
    a synthesized frame or a mock pass — that is the silent-wrong this family exists to stop.
    """

    #: Stable machine code surfaced as ``error_meta.error_code``.
    code = "trial_input"

    def __init__(
        self, reason: str, *, input_name: str = "", skill_name: str = "", source_label: str = "",
    ) -> None:
        self.reason = reason
        self.input_name = input_name
        self.skill_name = skill_name
        #: Human name of the SOURCE the missing data belongs to (the skill persona / source
        #: display name) — what the user must act on, not the internal input id.
        self.source_label = source_label or skill_name or input_name
        super().__init__(reason)

    def summary(self) -> str:
        """The trial row's ``output_summary`` — same "Mô phỏng (dữ liệu mẫu)" prefix the
        fetch-not-available path uses, so the wizard renders one consistent state."""
        return f"Mô phỏng (dữ liệu mẫu) — {self.reason}"

    def meta(self) -> dict[str, Any]:
        """Display-only ``error_meta`` envelope. Mirrors the fetch path's shape (``error_code``
        + ``detail``) plus the input/source so the FE can point at the right CTA."""
        return {
            "error_code": self.code,
            "op_id": None,
            "detail": self.reason,
            "input_name": self.input_name or None,
            "source_label": self.source_label or None,
        }


class UploadSampleNotAvailable(TrialInputUnavailable):
    """An input declared ``source: "upload"`` has no uploaded sample to run on (OQ-1 = 1-B).

    An upload input is the user's OWN file: it can never be legitimately synthesized, because
    the whole point of the check is to exercise the op-chain against that file's real columns.
    Raised per input, so a team whose OTHER branches do have samples still gets a real verdict
    for those (the escalation to a whole-run ``not_ready`` happens one layer up, only when NO
    upload source has a sample — nothing left to verify).
    """

    code = "upload_sample"

    @classmethod
    def for_input(
        cls, input_name: str, *, skill_name: str = "", source_label: str = "",
    ) -> "UploadSampleNotAvailable":
        label = source_label or skill_name or input_name
        return cls(
            f"chưa có tệp mẫu cho nguồn '{label}' — hãy tải tệp mẫu của nguồn này rồi chạy lại",
            input_name=input_name, skill_name=skill_name, source_label=label,
        )


class FixtureSynthUnavailable(TrialInputUnavailable):
    """No column could be derived for a synthesized input, so there is nothing honest to build
    (OQ-2 = 2-B).

    Replaces a hard-coded ``["txn_id", "amount"]`` fallback that invented two columns unrelated
    to the op-chain. Those phantom columns then made a downstream op fail with "column absent",
    pointing the user at their own (correct) configuration. Refusing to synthesize is the only
    non-misleading answer.
    """

    code = "fixture_synth"

    @classmethod
    def for_input(
        cls, input_name: str, *, skill_name: str = "",
    ) -> "FixtureSynthUnavailable":
        return cls(
            f"không suy ra được cột nào cho đầu vào '{input_name}' từ các bước xử lý, "
            "nên không dựng được dữ liệu mẫu — hãy tải tệp mẫu cho nguồn này",
            input_name=input_name, skill_name=skill_name,
        )


class UpstreamOutputMissing(TrialInputUnavailable):
    """An input fed by ANOTHER step (``source: skill`` or ``table``) has no frame (TD-0197). Telling the user to upload a sample is wrong here: the data comes from
    the upstream step, so the message names that output and points at the upstream step."""

    code = "upstream_output"

    @classmethod
    def for_input(
        cls, input_name: str, *, skill_name: str = "", upstream_label: str = "",
    ) -> "UpstreamOutputMissing":
        label = upstream_label or "bước trước"
        return cls(
            f"đầu vào '{input_name}' lấy từ kết quả của {label}, nhưng bước đó chưa tạo ra "
            "kết quả này — hãy kiểm tra và chạy thử bước trước",
            input_name=input_name, skill_name=skill_name, source_label=upstream_label,
        )


#: Input ``source`` values whose data is produced by another step in the workflow.
UPSTREAM_SOURCES = frozenset({"skill", "table"})


__all__ = [
    "TrialInputUnavailable",
    "UploadSampleNotAvailable",
    "FixtureSynthUnavailable",
    "UpstreamOutputMissing",
    "UPSTREAM_SOURCES",
]
