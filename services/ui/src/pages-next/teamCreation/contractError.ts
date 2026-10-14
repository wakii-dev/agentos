// ── Activate contract-error helpers (P2-B) ──────────────────────────────────
// Pure, no-JSX helpers split out of phaseHelpers.tsx (TD-0092) so the .tsx file
// stays under the React-component LOC budget. Moved VERBATIM — the code→i18n map
// (CONTRACT_ISSUE_MESSAGE), the friendly per-issue text (contractIssueText) and the
// RFC-9457 contract-blocked ApiError builder (buildContractBlockedError). Their sole
// consumer is ActivateForm's contract-blocked banner; behaviour is unchanged.
import { type IntlShape } from 'react-intl';
import { type IntakeReadinessIssueDetail } from '@/lib/api';
import { ApiError } from '@/lib/api-errors';

// ── Activate contract-issue text (P2-B) ──────────────────────────────────────
// Moved VERBATIM out of TeamCreation.tsx (TD-0092) alongside the ActivatePhase
// split — its sole consumer is now ActivateForm's contract-blocked banner.
// A friendly VI line for one front-door contract issue ({code, severity, where,
// message}). The backend already humanizes its `message` (a VI accountant-readable
// line); for the activate-only HARD codes we add a clearer, action-oriented sentence
// keyed by code, falling back to the server `message`, then the code itself. NEVER
// renders "[object Object]" (the structured-issue display bug class).
const CONTRACT_ISSUE_MESSAGE: Record<string, { id: string; defaultMessage: string }> = {
  COLUMN_NOT_IN_SAMPLE: {
    id: 'team_creation.activate.contract_issue.COLUMN_NOT_IN_SAMPLE',
    defaultMessage: 'Một bước dùng cột không có trong dữ liệu mẫu — hãy kiểm tra lại tên cột hoặc tải lại mẫu đúng.',
  },
  NEEDS_SAMPLE_PREFLIGHT: {
    id: 'team_creation.activate.contract_issue.NEEDS_SAMPLE_PREFLIGHT',
    defaultMessage: 'Luồng đọc dữ liệu theo cột nhưng chưa chạy thử với dữ liệu mẫu — hãy tải mẫu và chạy thử trước khi kích hoạt.',
  },
  MISSING_OP_PARAM: {
    id: 'team_creation.activate.contract_issue.MISSING_OP_PARAM',
    defaultMessage: 'Một bước còn thiếu lựa chọn bắt buộc — hãy mở bước đó và điền đủ.',
  },
  ORPHAN_NODE: {
    id: 'team_creation.activate.contract_issue.ORPHAN_NODE',
    defaultMessage: 'Có một bước chưa được nối vào luồng — hãy nối hoặc bỏ bước đó.',
  },
  UNDECLARED_SESSION: {
    id: 'team_creation.activate.contract_issue.UNDECLARED_SESSION',
    defaultMessage: 'Một bước cần đăng nhập cổng nhưng chưa được dạy phiên — hãy dạy đăng nhập trước.',
  },
  GRAPH_INVALID: {
    id: 'team_creation.activate.contract_issue.GRAPH_INVALID',
    defaultMessage: 'Luồng chưa hợp lệ — hãy kiểm tra lại các bước và kết nối.',
  },
  // teams-unified-flow R-05 (OQ-5, HARD no-silent gate): a synthesized no-op placeholder
  // op the user has not refined BLOCKS activate — the backend (contract_validator) now
  // emits this; the FE renders it with an action-oriented line so "sẵn sàng rồi chạy ra
  // rỗng" can never happen silently. Mirrors the AgentIOFlow per-op "cần làm rõ" state.
  NEEDS_REFINEMENT: {
    id: 'team_creation.activate.contract_issue.NEEDS_REFINEMENT',
    defaultMessage: 'Một bước AI mới dựng khung, chưa rõ điều kiện/cột thật — hãy mở bước đó và điền cụ thể trước khi kích hoạt.',
  },
};
export function contractIssueText(issue: IntakeReadinessIssueDetail, intl: IntlShape): string {
  const meta = issue.code ? CONTRACT_ISSUE_MESSAGE[issue.code] : undefined;
  if (meta) return intl.formatMessage({ id: meta.id, defaultMessage: meta.defaultMessage });
  const msg = String(issue.message ?? issue.code ?? '').trim();
  return issue.where && msg ? `${msg} (${issue.where})` : msg;
}

// P2-B: build the canonical RFC-9457 problem the activate contract-blocked banner
// renders through the shared ErrorMessage presenter. Extracted VERBATIM from the
// former inline `new ApiError(...)` in TeamCreation.tsx (TD-0092) — same status,
// same body — so ActivateForm stays a lean presentational component. The per-issue
// `errors[]` are humanized via contractIssueText (never "[object Object]").
export function buildContractBlockedError(
  contractBlocking: IntakeReadinessIssueDetail[],
  intl: IntlShape,
): ApiError {
  return new ApiError(422, 'Contract Blocked', JSON.stringify({
    type: '/problems/workflow-contract-invalid',
    title: intl.formatMessage({ id: 'errors.title.workflow_contract' }),
    status: 422,
    detail: intl.formatMessage({
      id: 'team_creation.activate.contract_blocked.title',
      defaultMessage: 'Chưa thể kích hoạt — còn lỗi cần xử lý',
    }),
    instance: '/problem-instances/contract-blocked',
    code: 'WORKFLOW_CONTRACT_INVALID',
    category: 'workflow_contract',
    retryable: false,
    trace_id: 'contract-blocked',
    location: { scope: 'team_creation', phase: 'activate' },
    context: {
      phase_label: intl.formatMessage({ id: 'team_creation.phase.activate' }),
      step_name: intl.formatMessage({ id: 'team_creation.phase.activate' }),
      step_task: intl.formatMessage({
        id: 'team_creation.activate.contract_blocked.title',
        defaultMessage: 'Chưa thể kích hoạt — còn lỗi cần xử lý',
      }),
    },
    resolution: { detail: intl.formatMessage({
      id: 'team_creation.activate.contract_blocked.resolution',
      defaultMessage: 'Kiểm tra và hoàn tất từng vấn đề được liệt kê, sau đó thử kích hoạt lại.',
    }) },
    errors: contractBlocking.map((issue) => ({
      code: (issue.code ?? 'WORKFLOW_ISSUE').toUpperCase().replace(/-/g, '_').replace(/\s/g, '_') || 'WORKFLOW_ISSUE',
      detail: contractIssueText(issue, intl),
      pointer: issue.where ? `/${issue.where.replace(/\./g, '/')}` : undefined,
    })),
  }));
}
