/**
 * Friendly presenter for TRIAL / op-execution errors (sibling of ``api-errors.ts``).
 *
 * The trial engine stays fail-loud: a failed op still returns its raw ``OperationError``
 * string in ``output_summary`` + ``error_meta.detail``. This module ONLY translates that
 * structured ``error_meta`` envelope into a friendly Vietnamese message + a concrete
 * next-step CTA, so a user is never stranded on a line like
 * ``[op_group_2:aggregate] aggregation field 'Tổng thành tiền trước VAT' absent…``.
 *
 * Pure + display-only — it never changes the verdict, never auto-fixes data. The CTA is a
 * HINT (which fix surface to open); the caller wires the actual navigation (reusing the
 * existing per-agent Đặc tả opener), so this file stays free of wizard state.
 */
import type { IntlShape } from 'react-intl';

/** The structured, display-only envelope the backend attaches to a failed trial op. */
export interface TrialErrorMeta {
  error_code?: string | null; // == OperationError.kind (aggregate/derive_column/fetch/…)
  op_id?: string | null;
  available_columns?: string[] | null;
  did_you_mean?: string | null;
  detail?: string | null; // raw technical message — kept for the "Chi tiết kỹ thuật" disclosure
  // spec derive-date-format R-7 / OQ-1: the TEXT date column(s) a derive read that still
  // need a declared format (machine-readable list from MissingDateFormats). Names the exact
  // column(s) so the user fills the format at that step — the backstop for an LLM that
  // missed flagging the column.
  missing_date_formats?: string[] | null;
  // For a Mode-B recording-replay failure the backend overlays the failing step's identity
  // (mirrors SessionNotBoundError) so the bind-session CTA can target the right agent.
  agent_id?: string | null;
  recording_id?: string | null;
}

/** Which fix surface the CTA should open. The render site performs the navigation.
 *  'bind_session' reuses the EXISTING run-page bind mechanism (BindSessionDialog) —
 *  NOT a parallel one — for a recording fetch whose login session is missing/expired. */
export type TrialCtaKind = 'open_spec' | 'reteach' | 'run_mode_b' | 'bind_session';

export interface PresentedTrialError {
  friendly: string;
  detail?: string; // raw technical, behind a disclosure (never the primary surface)
  ctaKind?: TrialCtaKind;
  // The agent the CTA targets (bind_session) — the spec agent_id from the backend
  // envelope, so the bind dialog binds a session to the right step.
  agentId?: string;
}

/** Op kinds whose failure is (almost always) a column reference that doesn't match the
 *  real data — the user fixes it by re-picking the column in that agent's Đặc tả. */
const COLUMN_OP_KINDS = new Set(['aggregate', 'derive_column', 'reconcile', 'pivot', 'transform']);

/** Strip a leftover ``[op_id:kind] `` prefix (OperationError.__init__) from a raw string. */
const OP_PREFIX_RE = /^\[[^\]]*\]\s*/;

function stripPrefix(s: string | null | undefined): string | undefined {
  const t = (s || '').replace(OP_PREFIX_RE, '').trim();
  return t || undefined;
}

// ── Trial not-ready location (``where``) friendly mapping (spec intake-branch-wiring-
// trial-gate R-4, TD-0031) ───────────────────────────────────────────────────────────
//
// The BE stamps a contract issue's location as ``step:<agent_id>:op:<op_id>`` (the DAG
// node + op that tripped the gate). That raw token must NEVER reach the user — R-4 forbids
// "a technical op-error line in the middle of the chain". These helpers turn it into a
// friendly ``An X (bước N)`` (or drop it) using the live DraftState agent names + the graph-
// derived step ordinal the wizard already shows. Pure — no wizard state, no I/O.

/** ``step:<agent_id>`` or ``step:<agent_id>:op:<op_id>`` → capture the agent id (group 1).
 *  The op id is intentionally unused: the user thinks in agents/steps, not op ids. */
const WHERE_STEP_RE = /^step:([^:]+)(?::op:.+)?$/;
/** A ``step:<agent_id>[:op:<op_id>]:`` prefix a BE message may carry inline. */
const WHERE_MSG_PREFIX_RE = /^step:[^:]+(?::op:[^:]+)?:\s*/;

/**
 * Map a trial ``where`` token to a friendly ``An X (bước N)`` label.
 *
 * @returns the friendly label, or ``null`` when the token doesn't match the
 *   ``step:<id>:op:<id>`` shape OR the agent id is unknown — the caller then HIDES the raw
 *   location (never shows ``step:…:op:…``).
 */
export function friendlyTrialWhere(
  where: string | null | undefined,
  agentNameById: Record<string, string>,
  ordinalById: Record<string, number>,
): string | null {
  if (!where) return null;
  const m = WHERE_STEP_RE.exec(where.trim());
  if (!m) return null;
  const name = agentNameById[m[1]];
  if (!name) return null;
  const step = ordinalById[m[1]];
  return step != null ? `${name} (bước ${step})` : name;
}

/** Strip an inline ``step:<id>:op:<id>:`` prefix from a BE issue message so the detail line
 *  never leaks the raw op location (the friendly ``where`` is surfaced separately). */
export function stripTrialWherePrefix(detail: string | null | undefined): string {
  return (detail || '').replace(WHERE_MSG_PREFIX_RE, '').trim();
}

/**
 * Translate a trial op error envelope to a friendly message + CTA hint.
 * Returns ``null`` when there is nothing structured to present (caller shows the raw line).
 */
export function presentTrialError(
  meta: TrialErrorMeta | null | undefined,
  intl: IntlShape,
): PresentedTrialError | null {
  if (!meta) return null;
  const code = meta.error_code || 'EXEC_ERROR';
  const detail = stripPrefix(meta.detail);

  // spec derive-date-format R-7 / OQ-1: a derive that read a TEXT date column with no
  // declared format fails LOUD carrying the exact column(s). Name them so the user fills the
  // format at this step (the picker's date-format input is keyed by column). Checked BEFORE
  // the generic column-op branch below — the fix is "enter a format", not "pick another
  // column", so the message must be specific.
  const missingFmt = (meta.missing_date_formats || []).filter(Boolean).slice(0, 12);
  if (missingFmt.length) {
    return {
      friendly: intl.formatMessage(
        {
          id: 'trialErr.missingDateFormat',
          defaultMessage:
            'Cần nhập định dạng ngày cho cột: {cols}. Hãy điền định dạng (vd dd/MM/yyyy hoặc dd/MM/yyyy HH:mm:ss) ở bước này rồi chạy lại.',
        },
        { cols: missingFmt.join(', ') },
      ),
      detail,
      ctaKind: 'open_spec',
    };
  }

  const cols = (meta.available_columns || []).filter(Boolean).slice(0, 12);
  const colsHint = cols.length
    ? intl.formatMessage(
        { id: 'trialErr.availableCols', defaultMessage: 'Cột hiện có: {cols}.' },
        { cols: cols.join(', ') },
      )
    : '';
  const didYouMean = meta.did_you_mean
    ? intl.formatMessage(
        { id: 'trialErr.didYouMean', defaultMessage: 'Có thể bạn cần: “{col}”.' },
        { col: meta.did_you_mean },
      )
    : '';

  if (COLUMN_OP_KINDS.has(code)) {
    const base = intl.formatMessage({
      id: 'trialErr.columnNotFound',
      defaultMessage: 'Một cột dùng trong bước này không có trong dữ liệu thật.',
    });
    return {
      friendly: [base, didYouMean, colsHint].filter(Boolean).join(' '),
      detail,
      ctaKind: 'open_spec',
    };
  }

  // A Mode-B recording replay could not start because the agent's bound login session is
  // missing or expired. DETERMINISTIC + user-fixable → reuse the run-page bind CTA. Carry
  // the agent_id so the bind dialog targets the right step (the gold-standard pattern).
  if (code === 'session') {
    return {
      friendly: intl.formatMessage({
        id: 'trialErr.sessionUnavailable',
        defaultMessage:
          'Phiên đăng nhập cho bước này chưa được gắn hoặc đã hết hạn — hãy gắn một phiên đăng nhập rồi chạy thử lại.',
      }),
      detail,
      ctaKind: 'bind_session',
      agentId: meta.agent_id || undefined,
    };
  }

  // A Mode-B recording replayed but downloaded nothing / a selector failed — the recording
  // itself needs RE-TEACHING (distinct from a not-yet-taught recording, which is 'fetch').
  if (code === 'recording_replay') {
    return {
      friendly: intl.formatMessage({
        id: 'trialErr.recordingReplayFailed',
        defaultMessage:
          'Bản ghi đã chạy nhưng không tải được tệp dữ liệu — có thể trang đã thay đổi hoặc cần dạy lại bộ chọn. Hãy dạy lại bản ghi cho bước này.',
      }),
      detail,
      ctaKind: 'reteach',
    };
  }

  if (code === 'fetch') {
    return {
      friendly: intl.formatMessage({
        id: 'trialErr.fetchNotReady',
        defaultMessage:
          'Bước lấy dữ liệu chưa sẵn sàng để chạy thử — hãy Ghi lại (dạy) bản ghi cho bước này, hoặc chạy “Chạy thật toàn luồng”.',
      }),
      detail,
      ctaKind: 'reteach',
    };
  }

  if (code === 'llm_generate') {
    return {
      friendly: intl.formatMessage({
        id: 'trialErr.llmMock',
        defaultMessage: 'Bước AI chạy mô phỏng (chưa gọi model thật) — kết quả chỉ là dữ liệu mẫu.',
      }),
      detail,
    };
  }

  // Unknown kind: surface the prefix-stripped detail as the message (no raw [id:kind]).
  return {
    friendly:
      detail ||
      intl.formatMessage({ id: 'trialErr.generic', defaultMessage: 'Bước này gặp lỗi khi chạy thử.' }),
    detail,
  };
}
