"""What a machine step's job state means for the step — split from `edge_dispatch`.

Holds the step's error types, its wait states, and `raise_for`, the one place
that turns a job row (plus the lifecycle verdict from
`devices.jobs_transitions.job_lifecycle`) into "return / wait / fail". Moved out
of `edge_dispatch.py` for the size budget (rules §6.2); `edge_dispatch`
re-exports every public name, so callers are unchanged.

Retryability is the contract (spec `overnight-debt-burndown` S1, TD-0596): only a
wait that something can still end is retryable. A job past `timeout_at`, or one
whose run has ended, raises a NON-retryable `ApplicationError`, which is what
bounds the step's `max_attempts: 0` retry policy (`ai/device_step.py`).
"""
from __future__ import annotations

from temporalio.exceptions import ApplicationError

from ..devices import job_reasons
from ..devices import jobs as jobs_module

#: Wait states this activity reports. `degrade_reason` on the job maps onto these.
WAIT_AWAITING_DEVICE = "awaiting_device"
WAIT_AWAITING_LOGIN = "awaiting_login"
WAIT_AWAITING_GRANT = "awaiting_grant"

_REASON_TO_WAIT_STATE: dict[str, str] = {
    jobs_module.DEGRADE_LOGIN_REQUIRED: WAIT_AWAITING_LOGIN,
    jobs_module.DEGRADE_DEVICE_REVOKED: WAIT_AWAITING_DEVICE,
    jobs_module.DEGRADE_GRANT_MISS: WAIT_AWAITING_GRANT,
    jobs_module.DEGRADE_APPROVAL_TIMEOUT: WAIT_AWAITING_GRANT,
    # The page wanted a code and nobody typed it: the person acts on their machine and
    # says so, exactly like a login. (`queue_timeout` / `queue_full` stay the default,
    # `awaiting_device`: the machine is busy, and running the step again is the answer.)
    job_reasons.DEGRADE_MANUAL_INPUT_REQUIRED: WAIT_AWAITING_LOGIN,
    job_reasons.DEGRADE_FOLDER_NEEDED: WAIT_AWAITING_GRANT,
}

#: `apps/cowork/src-tauri/src/folder_scope.rs` (pinned by a test).
UPLOAD_HOST_MISS = "upload_host_miss"
PAYLOAD_INVALID = "payload_invalid"

#: `degrade_reason`s the host's enforcer reports when its POLICY refuses a job
#: (apps/cowork/src-tauri/src/enforcer.rs + policy.rs). Waiting fixes none of
#: them — the pack, the level, the write rule or the allowlist has to change — so
#: they fail the step at once, naming the reason (B-4), instead of parking it as
#: `awaiting_device` for a laptop that is in fact online. `grant_miss` is NOT
#: here: a person resolves it by granting a folder (`awaiting_grant`).
#: R-13 adds the four reasons a form submit stops before it is sent (no
#: confirmation, no answer in time, a reference or a filled value that does not
#: match): the step stops — it never retries into an unconfirmed submit.
HOST_HARD_DENIALS: frozenset[str] = frozenset({
    "policy_invalid", "level_exceeded", "write_denied", "allowlist_miss",
    jobs_module.DEGRADE_WRITE_NOT_CONFIRMED, jobs_module.DEGRADE_WRITE_CONFIRM_TIMEOUT,
    jobs_module.DEGRADE_WRITE_REF_INVALID, jobs_module.DEGRADE_WRITE_CONFIRM_MISMATCH,
    # Spec teach-recorded-workflow-e2e R-8 / R-20: the wrong account is signed in, or
    # the profile the step must run in is missing / cannot run the extension.
    jobs_module.DEGRADE_ACCOUNT_MISMATCH, jobs_module.DEGRADE_PROFILE_MISSING,
    jobs_module.DEGRADE_PROFILE_UNAVAILABLE,
    # Spec cowork-folder-transfer: the destination is not declared for this machine, or the
    # server sent something the host does not read.
    UPLOAD_HOST_MISS, PAYLOAD_INVALID,
})


class EdgeDispatchError(RuntimeError):
    """The machine step could not be completed. `reason` is a bounded category."""

    def __init__(self, message: str, *, reason: str = "failed") -> None:
        self.reason = reason
        super().__init__(message)


class EdgeStepWaiting(EdgeDispatchError):
    """The step is parked on a person: no machine online, or a login is needed.

    A `RuntimeError`, deliberately — Temporal's default policy marks `ValueError`
    non-retryable, and this state *must* be retried: the retry is how the shift
    resumes when the laptop comes back.
    """

    #: Read by the worker's wrapper (``step_waits``, #3349): not a failure of the step, and
    #: how soon to look again — what the person did shows within this.
    is_wait = True
    retry_in_s = 15

    def __init__(self, state: str, message: str, *, job_id: str = "") -> None:
        self.state = state
        self.job_id = job_id
        super().__init__(message, reason=state)


class EdgeStepGrantMissing(ValueError):
    """No machine of this person holds the capability the step needs.

    A `ValueError` so Temporal does **not** retry: no amount of waiting grants a
    capability. The person resolves it by approving it on their machine, and the
    shift is re-run.
    """


def _wait_state_for(job: dict) -> str:
    reason = (job.get("degrade_reason") or "").strip()
    return _REASON_TO_WAIT_STATE.get(reason, WAIT_AWAITING_DEVICE)


_DENIAL_HINTS: dict[str, str] = {
    "policy_invalid": "máy chưa có chính sách hợp lệ (thiếu, hết hạn hoặc sai chữ ký).",
    "level_exceeded": "mức uỷ quyền của bước cao hơn mức tối đa máy cho phép.",
    "write_denied": "chính sách máy không cho phép ghi/xoá/gửi.",
    "allowlist_miss": "trang web hoặc ứng dụng không nằm trong danh sách cho phép.",
    jobs_module.DEGRADE_WRITE_NOT_CONFIRMED:
        "người dùng đã huỷ, biểu mẫu không được gửi.",
    jobs_module.DEGRADE_WRITE_CONFIRM_TIMEOUT:
        "không ai xác nhận gửi biểu mẫu trong thời gian chờ, biểu mẫu không được gửi.",
    jobs_module.DEGRADE_WRITE_REF_INVALID:
        "xác nhận gửi biểu mẫu không hợp lệ (sai chữ ký, sai bước hoặc đã hết hạn), "
        "biểu mẫu không được gửi.",
    jobs_module.DEGRADE_WRITE_CONFIRM_MISMATCH:
        "giá trị máy điền khác với nội dung đã đưa ra xác nhận, biểu mẫu không được gửi.",
    jobs_module.DEGRADE_ACCOUNT_MISMATCH:
        "tài khoản đang đăng nhập không phải tài khoản của dòng này — đã dừng, không tải.",
    jobs_module.DEGRADE_PROFILE_MISSING:
        "việc thiếu hồ sơ trình duyệt hợp lệ — máy không tự chọn hồ sơ khác.",
    jobs_module.DEGRADE_PROFILE_UNAVAILABLE:
        "hồ sơ trình duyệt riêng của dòng này chưa có tiện ích Cowork.",
    UPLOAD_HOST_MISS: "máy chủ nhận file chưa được quản trị khai cho đơn vị này.",
    PAYLOAD_INVALID: "nội dung việc gửi xuống máy không hợp lệ.",
}

_FOLDER_MESSAGE = ("Cần bạn chọn thư mục: mở Cowork, vào Máy này, bấm Chọn thư mục ở việc "
                   "đang chờ. Chọn xong ca làm tự chạy tiếp. Không thấy nút này thì cập nhật "
                   "Cowork rồi mở lại.")


def _wait_message(state: str) -> str:
    return {
        WAIT_AWAITING_DEVICE: (
            "Đang chờ máy của bạn mở và kết nối Bàn làm việc để chạy bước này."),
        WAIT_AWAITING_LOGIN: (
            "Cần bạn đăng nhập trên máy (cổng yêu cầu OTP), sau đó bấm chạy tiếp."),
        WAIT_AWAITING_GRANT: (
            "Bước này cần bạn cấp thêm quyền cho máy, sau đó bấm chạy tiếp."),
    }.get(state, "Đang chờ máy báo kết quả của bước này.")


def needs_folder(job: dict) -> bool:
    """The job waits for its person to pick a folder in Cowork (`folder_jobs`)."""
    reason = job.get("degrade_reason")
    return job.get("status") == "degraded" and (
        reason == job_reasons.DEGRADE_FOLDER_NEEDED
        or (job.get("kind") == "file_list" and reason in job_reasons.FOLDER_REASONS))


def waiting(job: dict, state: str | None = None) -> EdgeStepWaiting:
    """The retryable wait for `job`, worded for the person who has to end it."""
    if needs_folder(job):
        return EdgeStepWaiting(WAIT_AWAITING_GRANT, _FOLDER_MESSAGE, job_id=job["job_id"])
    state = state or _wait_state_for(job)
    return EdgeStepWaiting(state, _wait_message(state), job_id=job["job_id"])


_EXPIRED_WAITING: dict[str, str] = {
    jobs_module.DEGRADE_LOGIN_REQUIRED:
        "chưa ai đăng nhập trên máy. Chạy lại rồi đăng nhập khi được hỏi.",
    job_reasons.DEGRADE_MANUAL_INPUT_REQUIRED:
        "chưa ai nhập mã xác nhận trên máy. Chạy lại rồi nhập mã khi được hỏi.",
    jobs_module.DEGRADE_GRANT_MISS:
        "máy chưa được cấp quyền cho bước này. Cấp quyền rồi chạy lại.",
    jobs_module.DEGRADE_APPROVAL_TIMEOUT:
        "chưa ai cho phép việc này trên máy. Chạy lại rồi trả lời khi Cowork hỏi.",
}


def _expiry_cause(job: dict, *, linked_devices: int) -> str:
    """Why the deadline passed, in words a person can act on (TD-0605)."""
    if linked_devices == 0:
        return ("không có máy nào đang liên kết (máy cũ đã bị thu hồi hoặc chưa "
                "liên kết máy) — hãy liên kết máy trong Bàn làm việc rồi chạy lại ca làm.")
    if needs_folder(job):
        return "chưa ai chọn thư mục trong Cowork. Chạy lại rồi chọn thư mục khi Cowork hỏi."
    reason = (job.get("degrade_reason") or "").strip()
    if reason and reason != jobs_module.DEGRADE_TIMEOUT:  # never its code: a person reads this
        return _EXPIRED_WAITING.get(
            reason, "máy chưa làm được bước này. Mở Cowork trên máy rồi chạy lại.")
    return "máy không báo kết quả trước hạn."


def raise_for(job: dict, end: str | None, *, linked_devices: int) -> None:
    """Raise for every job state the step cannot return from; return if it may
    keep waiting in this attempt (`queued` / `leased` / `running`, within bounds).

    `succeeded` is the caller's to handle (it validates the result first).
    """
    if end == "run_ended":
        raise ApplicationError(
            "Ca làm đã kết thúc (huỷ hoặc xong) — bước trên máy dừng lại, không gửi "
            "việc cho máy nữa.", type="EdgeRunEnded", non_retryable=True)
    status = job["status"]
    if status == "failed":
        # Terminal on the machine: the job row is unique per (run_id, step_id), so a
        # Temporal retry would only re-read the SAME failed row (O-8k E2E).
        raise ApplicationError(
            f"Bước chạy trên máy thất bại: {job.get('error') or 'không rõ lý do'}",
            type="EdgeJobFailed", non_retryable=True)
    reason = (job.get("degrade_reason") or "").strip()
    if status == "degraded" and reason in HOST_HARD_DENIALS:
        raise ApplicationError(
            f"Máy từ chối chạy bước này theo chính sách ({reason}): "
            f"{_DENIAL_HINTS[reason]}",
            reason, type="EdgeJobDenied", non_retryable=True)
    if end == "expired":
        raise ApplicationError(
            "Bước chạy trên máy đã quá hạn chờ: "
            f"{_expiry_cause(job, linked_devices=linked_devices)}",
            type="EdgeJobExpired", non_retryable=True)
    if needs_folder(job):
        return  # the person is choosing: the caller looks on, or lets its worker go
    if status in ("degraded", "cancelled"):
        raise waiting(job)


__all__ = [
    "EdgeDispatchError",
    "EdgeStepGrantMissing",
    "EdgeStepWaiting",
    "HOST_HARD_DENIALS",
    "PAYLOAD_INVALID",
    "UPLOAD_HOST_MISS",
    "WAIT_AWAITING_DEVICE",
    "WAIT_AWAITING_GRANT",
    "WAIT_AWAITING_LOGIN",
    "needs_folder",
    "raise_for",
    "waiting",
]
