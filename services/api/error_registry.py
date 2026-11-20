"""Domain-owner governed registry for canonical API errors."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from .error_models import ErrorCategory


class ErrorDataClassification(StrEnum):
    USER_SAFE = "user_safe"


class SafeDetailPolicy(StrEnum):
    CALLER_CLASSIFIED = "caller_classified"


@dataclass(frozen=True)
class ErrorDefinition:
    code: str
    slug: str
    category: ErrorCategory
    status: int
    retryable: bool
    title_vi: str
    title_en: str
    data_classification: ErrorDataClassification = ErrorDataClassification.USER_SAFE
    safe_detail_policy: SafeDetailPolicy = SafeDetailPolicy.CALLER_CLASSIFIED

    @property
    def problem_type(self) -> str:
        return f"/problems/{self.slug}"


_DEFINITIONS = (
    ErrorDefinition("VALIDATION_ERROR", "validation-error", ErrorCategory.VALIDATION, 422, False,
                    "Thông tin chưa hợp lệ", "Invalid information"),
    ErrorDefinition("INVALID_SCHEDULE", "invalid-schedule", ErrorCategory.VALIDATION, 422, False,
                    "Lịch chạy chưa hợp lệ", "Invalid schedule"),
    ErrorDefinition("INVALID_CRON_EXPRESSION", "invalid-cron-expression",
                    ErrorCategory.VALIDATION, 422, False,
                    "Biểu thức cron chưa hợp lệ", "Invalid cron expression"),
    ErrorDefinition("WORKFLOW_CONTRACT_INVALID", "workflow-contract-invalid",
                    ErrorCategory.WORKFLOW_CONTRACT, 422, False,
                    "Quy trình chưa hoàn chỉnh", "Workflow is incomplete"),
    # Team creation: analyze/upload validation codes
    ErrorDefinition("UNSUPPORTED_FILE_FORMAT", "unsupported-file-format",
                    ErrorCategory.VALIDATION, 400, False,
                    "Định dạng file không được hỗ trợ", "Unsupported file format"),
    ErrorDefinition("FILE_TOO_LARGE", "file-too-large", ErrorCategory.VALIDATION, 413, False,
                    "File vượt quá kích thước tối đa", "File exceeds the maximum allowed size"),
    ErrorDefinition("EMPTY_DOCUMENT", "empty-document", ErrorCategory.VALIDATION, 422, False,
                    "Tài liệu không có nội dung đọc được", "Document has no readable content"),
    ErrorDefinition("LLM_UNAVAILABLE", "llm-unavailable", ErrorCategory.DEPENDENCY, 503, True,
                    "Dịch vụ AI tạm thời không phản hồi",
                    "The AI service is temporarily unavailable"),
    # TD-0044: async job-analyze failure modes. Surfaced via the ``analysis_failed`` SSE
    # event as a canonical problem (persistent FE banner + trace id + resolution), NOT as an
    # HTTP response — the analyze runs in the background after the request already returned.
    # Both retryable: a timeout is transient, and an unclassified analyze crash is worth one
    # more try before the user edits the input.
    ErrorDefinition("ANALYSIS_TIMEOUT", "analysis-timeout", ErrorCategory.DEPENDENCY, 504, True,
                    "Phân tích yêu cầu quá thời gian",
                    "Requirement analysis timed out"),
    ErrorDefinition("ANALYSIS_FAILED", "analysis-failed", ErrorCategory.DEPENDENCY, 503, True,
                    "Không phân tích được yêu cầu",
                    "Could not analyze the requirement"),
    ErrorDefinition("PERMISSION_DENIED", "permission-denied", ErrorCategory.PERMISSION, 403, False,
                    "Bạn không có quyền thực hiện thao tác này",
                    "You do not have permission to perform this action"),
    ErrorDefinition("CONFIGURATION_REQUIRED", "configuration-required",
                    ErrorCategory.CONFIGURATION, 409, False,
                    "Hệ thống chưa được cấu hình đầy đủ", "System configuration is incomplete"),
    ErrorDefinition("DEPENDENCY_UNAVAILABLE", "dependency-unavailable", ErrorCategory.DEPENDENCY,
                    503, True, "Dịch vụ phụ trợ tạm thời không phản hồi",
                    "A dependency is temporarily unavailable"),
    ErrorDefinition("RESOURCE_CONFLICT", "resource-conflict", ErrorCategory.CONFLICT, 409, False,
                    "Dữ liệu đã thay đổi", "The resource has changed"),
    ErrorDefinition("SOURCE_SYSTEM_MISMATCH", "source-system-mismatch", ErrorCategory.CONFLICT, 409, False,
                    "Không thể kế thừa binding giữa hai cổng khác nhau",
                    "Cannot inherit bindings across different portals"),
    # Portal-catalog self-service (spec portal-catalog-self-service, R-4): add-new is
    # insert-only. The login host already belongs to another catalogued portal → reject,
    # never overwrite. The conflicting portal's display_name is baked into ``detail`` so
    # the FE surfaces it directly (the canonical error parser reads ``detail``, not
    # arbitrary RFC-9457 extensions).
    ErrorDefinition("PORTAL_HOST_CONFLICT", "portal-host-conflict", ErrorCategory.CONFLICT, 409, False,
                    "Cổng đăng nhập này đã tồn tại",
                    "This login portal already exists"),
    # Runtime operations: run start/cancel/session
    ErrorDefinition("SESSION_EXPIRED", "session-expired", ErrorCategory.CONFLICT, 409, False,
                    "Phiên đăng nhập đã hết hạn", "The login session has expired"),
    # MR394 package 2B: the unknown-only sibling of SESSION_EXPIRED. Emitted when every
    # blocking session outcome is ``unknown`` (pool/navigation/settle-cap/invalid policy /
    # nothing captured) — the harness could not verify the login either way, so the run is
    # refused rather than dispatched. ``retryable`` stays False because part of that set
    # (invalid policy / unprobeable) needs configuration, not a retry; the authoritative
    # per-session hint is ``session_outcomes[].recommended_action``.
    ErrorDefinition("SESSION_NOT_READY", "session-not-ready", ErrorCategory.CONFLICT, 409, False,
                    "Chưa xác minh được phiên đăng nhập",
                    "The login session could not be verified"),
    # MR394 follow-up (TD-0130): the trial state machine raises two faults that had NO
    # HTTP identity, so if either ever escaped a route it became a bare 500 with no code a
    # client could branch on. No production caller triggers them today (every writer of
    # trial_status uses the clearing shape and is routed), which is exactly why they need a
    # definition BEFORE one does.
    ErrorDefinition("TRIAL_STATE_CONTRADICTORY", "trial-state-contradictory",
                    ErrorCategory.CONFLICT, 409, False,
                    "Yêu cầu ghi trạng thái chạy thử tự mâu thuẫn",
                    "The trial state write is self-contradictory"),
    ErrorDefinition("TRIAL_STATE_MALFORMED", "trial-state-malformed",
                    ErrorCategory.CONFLICT, 409, False,
                    "Trạng thái chạy thử đã lưu bị sai định dạng",
                    "The stored trial state is malformed"),
    ErrorDefinition("SESSION_REQUIRED", "session-required", ErrorCategory.CONFIGURATION, 409, False,
                    "Thiếu phiên đăng nhập cần thiết", "A required login session is missing"),
    ErrorDefinition("SESSION_NOT_FOUND", "session-not-found", ErrorCategory.VALIDATION, 404, False,
                    "Không tìm thấy phiên đăng nhập", "Login session not found"),
    # MR394 package 2B (operation 4): the session-remediation contract. A revoke captures
    # a durable pre-unbind snapshot behind an opaque id; these are the frozen refusal
    # codes of that lifecycle. All of them are fail-CLOSED: the harness never guesses an
    # owner, an actor or a target set.
    ErrorDefinition("SESSION_REVOKE_FAILED", "session-revoke-failed", ErrorCategory.SYSTEM,
                    500, True, "Không thu hồi được phiên đăng nhập",
                    "The login session could not be revoked"),
    # Legacy row without a non-blank actor/source, or an expected-but-unresolvable target
    # set: raised BEFORE any mutation, so nothing is revoked on a guess.
    ErrorDefinition("REMEDIATION_CONTEXT_MISSING", "remediation-context-missing",
                    ErrorCategory.CONFLICT, 409, False,
                    "Thiếu thông tin chủ sở hữu để xử lý phiên đăng nhập này",
                    "This login session is missing the ownership context needed to repair it"),
    ErrorDefinition("REMEDIATION_NOT_FOUND", "remediation-not-found", ErrorCategory.VALIDATION,
                    404, False, "Không tìm thấy yêu cầu khôi phục phiên",
                    "Session repair request not found"),
    ErrorDefinition("REMEDIATION_FORBIDDEN", "remediation-forbidden", ErrorCategory.PERMISSION,
                    403, False, "Bạn không có quyền với yêu cầu khôi phục phiên này",
                    "You do not have permission for this session repair request"),
    ErrorDefinition("REMEDIATION_EXPIRED", "remediation-expired", ErrorCategory.CONFLICT,
                    410, False, "Yêu cầu khôi phục cũ không còn hoạt động",
                    "Legacy session repair request is inactive"),
    ErrorDefinition("REMEDIATION_ALREADY_APPLIED", "remediation-already-applied",
                    ErrorCategory.CONFLICT, 409, False,
                    "Yêu cầu khôi phục phiên đã được áp dụng",
                    "The session repair request has already been applied"),
    ErrorDefinition("REMEDIATION_STALE", "remediation-stale", ErrorCategory.CONFLICT, 409, False,
                    "Danh sách liên kết đã thay đổi kể từ khi tạo yêu cầu",
                    "The binding set changed after this repair request was created"),
    ErrorDefinition("REMEDIATION_APPLY_FAILED", "remediation-apply-failed", ErrorCategory.SYSTEM,
                    500, True, "Không áp dụng được yêu cầu khôi phục phiên",
                    "The session repair could not be applied"),
    ErrorDefinition("RUN_NOT_RUNNABLE", "run-not-runnable", ErrorCategory.WORKFLOW_CONTRACT, 422, False,
                    "Quy trình chưa có bước chạy được", "The workflow has no executable steps"),
    ErrorDefinition("RUN_NOT_FOUND", "run-not-found", ErrorCategory.VALIDATION, 404, False,
                    "Không tìm thấy lượt chạy", "Run not found"),
    ErrorDefinition("INVALID_DATE_RANGE", "invalid-date-range", ErrorCategory.VALIDATION, 422, False,
                    "Khoảng thời gian không hợp lệ", "The date range is invalid"),
    ErrorDefinition("CANCEL_INVALID_STATE", "cancel-invalid-state", ErrorCategory.CONFLICT, 409, False,
                    "Không thể hủy lượt chạy ở trạng thái này", "The run cannot be cancelled in its current state"),
    ErrorDefinition("INVALID_TIMEZONE", "invalid-timezone", ErrorCategory.VALIDATION, 422, False,
                    "Múi giờ không hợp lệ", "The timezone is invalid"),
    # #1655: a human task whose TTL passed (POST /tasks/{id}/complete) — retrying never helps.
    ErrorDefinition("TASK_EXPIRED", "task-expired", ErrorCategory.CONFLICT, 409, False,
                    "Việc này đã hết hạn", "This task has expired"),
    ErrorDefinition("SCHEDULE_CONFLICT", "schedule-conflict", ErrorCategory.CONFLICT, 409, False,
                    "Quy trình đã có lịch chạy đang hoạt động", "The workflow already has an active schedule"),
    # Authoring/catalog codes
    ErrorDefinition("WORKER_NOT_FOUND", "worker-not-found", ErrorCategory.VALIDATION, 404, False,
                    "Không tìm thấy worker", "Worker not found"),
    ErrorDefinition("SPEC_NOT_FOUND", "spec-not-found", ErrorCategory.VALIDATION, 404, False,
                    "Không tìm thấy đặc tả tác nhân", "Worker specification not found"),
    ErrorDefinition("WORKER_NAME_INVALID", "worker-name-invalid", ErrorCategory.VALIDATION, 400, False,
                    "Tên worker không hợp lệ", "Worker name is invalid"),
    # Slug is kebab-case ALL THE WAY: ``ProblemDetail.type`` is pinned to
    # ``^/problems/[a-z0-9-]+$``, so the earlier ``worker-skill_type-unknown`` (one
    # underscore, carried over from the v2 column rename) made the ERROR
    # HANDLER ITSELF raise a pydantic ValidationError — every route raising this
    # code answered 500 instead of its intended status. A URI is an identifier on a
    # URL, so it follows the English kebab-case rule like every other path.
    #
    # 404, not 400: the ONLY producer is ``GET /skill-types/{id}/config-schema``
    # (verified — one call site), i.e. a read of a sub-resource that does not
    # exist. 400 would say "your request was malformed" about a perfectly
    # well-formed GET. Same shape as SESSION_NOT_FOUND / RUN_NOT_FOUND /
    # WORKER_NOT_FOUND, which are all VALIDATION + 404.
    ErrorDefinition("WORKER_SKILL_TYPE_UNKNOWN", "worker-skill-type-unknown", ErrorCategory.VALIDATION, 404, False,
                    "Loại worker không tồn tại", "Unknown worker skill type"),
    ErrorDefinition("WORKER_CONFIG_INVALID", "worker-config-invalid", ErrorCategory.VALIDATION, 400, False,
                    "Cấu hình worker không hợp lệ", "Worker configuration is invalid"),
    ErrorDefinition("WORKER_DUPLICATE", "worker-duplicate", ErrorCategory.CONFLICT, 409, False,
                    "Worker với tên này đã tồn tại", "A worker with this name already exists"),
    # Workforce roster codes (TD-0443 — formerly spliced at import time by
    # ``_workforce_permissions.register_error_codes``): "a contract field is
    # invalid" (422) and "you are not the owner / may not share" (403).
    ErrorDefinition("WORKER_INVALID", "worker-invalid", ErrorCategory.VALIDATION, 422, False,
                    "Thông tin nhân viên số chưa hợp lệ", "The worker details are invalid"),
    ErrorDefinition("WORKER_FORBIDDEN", "worker-forbidden", ErrorCategory.PERMISSION, 403, False,
                    "Không có quyền sửa nhân viên số này", "You may not change this worker"),
    ErrorDefinition("WORKER_PUBLISH_FORBIDDEN", "worker-publish-forbidden",
                    ErrorCategory.PERMISSION, 403, False,
                    "Không có quyền chia sẻ nhân viên số", "You may not share this worker"),
    # spec cross-tenant-staff R-2: "Nhân sự của phòng" — a person outside the lead's
    # department / home tenant (403), a bad target tenant (422), a grant of another tenant (404).
    ErrorDefinition("PEOPLE_SCOPE_FORBIDDEN", "people-scope-forbidden", ErrorCategory.PERMISSION,
                    403, False, "Người này không thuộc phòng anh/chị quản lý",
                    "This person is not in a department you lead"),
    ErrorDefinition("CROSS_TENANT_GRANT_INVALID", "cross-tenant-grant-invalid",
                    ErrorCategory.VALIDATION, 422, False, "Đơn vị được làm việc không hợp lệ",
                    "The work tenant is not valid"),
    ErrorDefinition("CROSS_TENANT_GRANT_NOT_FOUND", "cross-tenant-grant-not-found",
                    ErrorCategory.VALIDATION, 404, False, "Không tìm thấy quyền làm việc này",
                    "Cross-tenant grant not found"),
    # Skill catalog codes (TD-0444 — ``_skills_access.skill_errors``). Validation
    # failures reuse VALIDATION_ERROR, owner checks reuse PERMISSION_DENIED.
    ErrorDefinition("SKILL_NOT_FOUND", "skill-not-found", ErrorCategory.VALIDATION, 404, False,
                    "Không tìm thấy kỹ năng", "Skill not found"),
    ErrorDefinition("SKILL_CONFLICT", "skill-conflict", ErrorCategory.CONFLICT, 409, False,
                    "Kỹ năng đang ở trạng thái không cho phép thao tác này",
                    "The skill's current state does not allow this action"),
    ErrorDefinition("SKILL_GATE_CLOSED", "skill-gate-closed", ErrorCategory.PERMISSION, 403, False,
                    "Cần người duyệt để chia sẻ kỹ năng ở phạm vi này",
                    "Sharing the skill at this scope needs an approver"),
    ErrorDefinition("DRAFT_NOT_FOUND", "draft-not-found", ErrorCategory.VALIDATION, 404, False,
                    "Không tìm thấy bản thảo", "Draft not found"),
    ErrorDefinition("DRAFT_ALREADY_PUBLISHED", "draft-already-published", ErrorCategory.CONFLICT, 409, False,
                    "Bản thảo đã được xuất bản", "Draft has already been published"),
    ErrorDefinition("DRAFT_DSL_INVALID", "draft-dsl-invalid", ErrorCategory.VALIDATION, 422, False,
                    "Định nghĩa quy trình chưa hợp lệ", "The workflow definition is invalid"),
    ErrorDefinition("PROPOSAL_NOT_FOUND", "proposal-not-found", ErrorCategory.VALIDATION, 404, False,
                    "Không tìm thấy đề xuất", "Proposal not found"),
    ErrorDefinition("PROPOSAL_INVALID", "proposal-invalid", ErrorCategory.CONFLICT, 409, False,
                    "Đề xuất không hợp lệ hoặc trùng ID", "The proposal is invalid or the ID already exists"),
    ErrorDefinition("PROPOSAL_NOT_PENDING", "proposal-not-pending", ErrorCategory.CONFLICT, 409, False,
                    "Đề xuất không còn ở trạng thái chờ duyệt", "The proposal is no longer pending"),
    ErrorDefinition("PROPOSAL_NOT_OWNER", "proposal-not-owner", ErrorCategory.PERMISSION, 403, False,
                    "Bạn không phải chủ sở hữu đề xuất này", "You are not the owner of this proposal"),
    ErrorDefinition("LISTING_NOT_FOUND", "listing-not-found", ErrorCategory.VALIDATION, 404, False,
                    "Không tìm thấy mẫu", "Template not found"),
    ErrorDefinition("WORKFLOW_NOT_FOUND", "workflow-not-found", ErrorCategory.VALIDATION, 404, False,
                    "Không tìm thấy quy trình", "Workflow not found"),
    ErrorDefinition("WORKFLOW_DUPLICATE", "workflow-duplicate", ErrorCategory.CONFLICT, 409, False,
                    "Quy trình với tên này đã tồn tại", "A workflow with this name already exists"),
    # Chat confirmation gate (T-16 / R-17, plan §2.1): the three outcomes of the
    # one-shot ``plan_hash`` consumption, so the problem+json ``type`` names the
    # real cause instead of a generic conflict.
    ErrorDefinition("CHAT_CONFIRMATION_NOT_FOUND", "chat-confirmation-not-found",
                    ErrorCategory.VALIDATION, 404, False,
                    "Không tìm thấy việc cần xác nhận", "Confirmation not found"),
    ErrorDefinition("CHAT_CONFIRMATION_CONSUMED", "chat-confirmation-consumed",
                    ErrorCategory.CONFLICT, 409, False,
                    "Việc này đã được xác nhận", "Confirmation already used"),
    ErrorDefinition("CHAT_PLAN_HASH_MISMATCH", "chat-plan-hash-mismatch",
                    ErrorCategory.CONFLICT, 409, False,
                    "Nội dung việc đã thay đổi", "The plan changed since the preview"),
    # Chat attachment (spec cowork-sheet-row-enrich H8): unknown id, another owner and
    # another conversation are ONE answer, so the code never confirms a file exists.
    ErrorDefinition("ATTACHMENT_NOT_FOUND", "attachment-not-found",
                    ErrorCategory.VALIDATION, 404, False,
                    "Không tìm thấy tệp đính kèm", "Attachment not found"),
    # Separation of duties (TD-0465): whoever started a run may not decide its own
    # approval barrier — not even platform.admin, which holds both permissions.
    ErrorDefinition("APPROVAL_SELF_DECISION", "approval-self-decision",
                    ErrorCategory.PERMISSION, 403, False,
                    "Không thể tự duyệt việc của chính mình",
                    "You cannot decide an approval on your own request"),
    # #2111: the run behind the approval ended (cancelled / failed / …) — nothing waits
    # for this decision any more, so the approval is closed, never decided.
    ErrorDefinition("APPROVAL_RUN_ENDED", "approval-run-ended",
                    ErrorCategory.CONFLICT, 409, False,
                    "Ca làm của phiếu này đã kết thúc",
                    "The shift behind this approval has ended"),
    # #2156: approving would act as a person (per-item ``item_actor_pat``) who has no PAT
    # with the unattended-write consent — the approval stays pending, nothing is written.
    ErrorDefinition("APPROVAL_ACTOR_NOT_READY", "approval-actor-not-ready",
                    ErrorCategory.CONFLICT, 409, False,
                    "Người đứng tên chưa đăng ký PAT",
                    "The person the writes act as has no PAT yet"),
    # Service-identity licensing (TD-0539 — ``routes_service_grants``)
    ErrorDefinition("TENANT_REQUIRED", "tenant-required", ErrorCategory.PERMISSION, 403, False,
                    "Tài khoản chưa gắn với đơn vị", "The account is not attached to a tenant"),
    ErrorDefinition("GRANT_NOT_ALLOWED", "grant-not-allowed", ErrorCategory.VALIDATION, 422, False,
                    "Không cấp phép được định danh dịch vụ",
                    "The service-identity licence cannot be issued"),
    # Organization structure codes
    ErrorDefinition("DEPARTMENT_EXISTS", "department-exists", ErrorCategory.CONFLICT, 409, False,
                    "Đơn vị đã tồn tại", "Department already exists"),
    ErrorDefinition("DEPARTMENT_NOT_FOUND", "department-not-found", ErrorCategory.VALIDATION, 404, False,
                    "Không tìm thấy đơn vị", "Department not found"),
    # Administration and integrations codes
    ErrorDefinition("KEYCLOAK_UNAVAILABLE", "keycloak-unavailable", ErrorCategory.DEPENDENCY, 503, True,
                    "Dịch vụ quản lý người dùng tạm thời không phản hồi",
                    "The identity service is temporarily unavailable"),
    ErrorDefinition("USER_NOT_FOUND", "user-not-found", ErrorCategory.VALIDATION, 404, False,
                    "Không tìm thấy người dùng", "User not found"),
    ErrorDefinition("USER_EXISTS", "user-exists", ErrorCategory.CONFLICT, 409, False,
                    "Tên đăng nhập đã tồn tại", "The username already exists"),
    ErrorDefinition("INVALID_EMAIL", "invalid-email", ErrorCategory.VALIDATION, 422, False,
                    "Địa chỉ email không hợp lệ", "The email address is invalid"),
    ErrorDefinition("INVALID_USERNAME", "invalid-username", ErrorCategory.VALIDATION, 422, False,
                    "Tên đăng nhập không hợp lệ", "The username is invalid"),
    ErrorDefinition("INVALID_ROLE", "invalid-role", ErrorCategory.VALIDATION, 422, False,
                    "Vai trò không hợp lệ hoặc không tồn tại", "The role is invalid or does not exist"),
    ErrorDefinition("INVALID_CHAIN", "invalid-chain", ErrorCategory.VALIDATION, 422, False,
                    "Tenant không hợp lệ", "The tenant is invalid"),
    ErrorDefinition("SELF_LOCKOUT", "self-lockout", ErrorCategory.CONFLICT, 409, False,
                    "Không thể tự khóa quyền admin của mình", "Cannot remove admin access from yourself"),
    ErrorDefinition("SELF_DISABLE", "self-disable", ErrorCategory.CONFLICT, 409, False,
                    "Không thể tự vô hiệu hóa tài khoản của mình", "Cannot disable your own account"),
    ErrorDefinition("TENANT_EXISTS", "tenant-exists", ErrorCategory.CONFLICT, 409, False,
                    "Tenant với slug này đã tồn tại", "A tenant with this slug already exists"),
    ErrorDefinition("TENANT_NOT_FOUND", "tenant-not-found", ErrorCategory.VALIDATION, 404, False,
                    "Không tìm thấy tenant", "Tenant not found"),
    ErrorDefinition("DOMAIN_EXISTS", "domain-exists", ErrorCategory.CONFLICT, 409, False,
                    "Domain với slug này đã tồn tại", "A domain with this slug already exists"),
    ErrorDefinition("DOMAIN_NOT_FOUND", "domain-not-found", ErrorCategory.VALIDATION, 404, False,
                    "Không tìm thấy domain", "Domain not found"),
    ErrorDefinition("PERMISSION_NOT_FOUND", "permission-not-found", ErrorCategory.VALIDATION, 404, False,
                    "Không tìm thấy permission", "Permission not found"),
    ErrorDefinition("UNKNOWN_FLAG", "unknown-flag", ErrorCategory.VALIDATION, 400, False,
                    "Feature flag không tồn tại", "The feature flag does not exist"),
    ErrorDefinition("UNKNOWN_ANALYZER_MODE", "unknown-analyzer-mode", ErrorCategory.VALIDATION, 400, False,
                    "Chế độ analyzer không hợp lệ", "The analyzer mode is not valid"),
    ErrorDefinition("POLICY_INVALID", "policy-invalid", ErrorCategory.VALIDATION, 422, False,
                    "Giá trị policy không hợp lệ", "The policy values are invalid"),
    ErrorDefinition("SSO_PROVIDER_NOT_FOUND", "sso-provider-not-found", ErrorCategory.VALIDATION,
                    404, False, "Không tìm thấy nhà cung cấp SSO",
                    "The SSO identity provider was not found"),
    ErrorDefinition("INTERNAL_ERROR", "internal-error", ErrorCategory.SYSTEM, 500, True,
                    "Hệ thống không hoàn tất được yêu cầu",
                    "The system could not complete the request"),
)

def build_error_registry(definitions: tuple[ErrorDefinition, ...]) -> dict[str, ErrorDefinition]:
    registry = {item.code: item for item in definitions}
    if len(registry) != len(definitions):
        raise RuntimeError("duplicate error code in ERROR_REGISTRY")
    return registry


ERROR_REGISTRY = build_error_registry(_DEFINITIONS)


def get_error_definition(code: str) -> ErrorDefinition:
    try:
        return ERROR_REGISTRY[code]
    except KeyError as exc:
        raise ValueError(f"unregistered error code: {code}") from exc
