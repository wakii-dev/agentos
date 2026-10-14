/**
 * runFailure — shared run/agent failure classification (R-4).
 *
 * Extracted from `pages-next/RunDetail.tsx` so BOTH the run-level failure banner
 * (RunDetail) and the run DAG node-level error label (NeonAgentNode) classify a
 * failure reason through ONE function (DRY — no duplicated regex tables). The
 * banner picks CTAs from the category; the node shows a short localized label.
 */

/** Error → CTA classification (R-4). */
export type FailureCategory = 'not_runnable' | 'session' | 'permission' | 'generic';

/** Turn the stable completeness error into an actionable, non-bypass message. */
export function formatDatasetCompletenessFailure(
  error: string | null | undefined,
): string | null {
  if (!error) return null;
  if (!/DATASET_PERIOD_INCOMPLETE/i.test(error)) return error;
  const payload = error.match(/\\?"missing_dates\\?"\s*:\s*\[([^\]]*)\]/i)?.[1] ?? '';
  const dates = payload.match(/\d{4}-\d{2}-\d{2}/g) ?? [];
  const detail = dates.length > 0 ? dates.join(', ') : 'trong kỳ đã chọn';
  return `Thiếu dữ liệu các ngày: ${detail}. Hãy fetch/backfill đủ dữ liệu rồi chạy lại.`;
}

/**
 * Classify a run/agent failure reason into a CTA category so the failure banner
 * can offer the right next step. Matching is intentionally tolerant of the
 * varied surfaces the reason can come from: the enriched run.error (carrying the
 * inner Temporal cause + type), or a per-step agent_invocations.error_code.
 *
 * Order matters — the most specific/actionable categories win:
 *   not_runnable → "Tạo lại đội" (the workflow has no runnable steps)
 *   session      → "Tạo phiên đăng nhập mới" + "Chạy lại" (a bound session is
 *                  missing/expired — re-auth then retry)
 *   permission   → "Liên hệ hỗ trợ" + "Xem chi tiết" (access denied)
 *   generic      → "Chạy lại" + "Xem chi tiết" (everything else)
 */
export function mapErrorToCta(
  error: string | null | undefined,
  agentId?: string,
): { reason: string | null; category: FailureCategory } {
  const reason = formatDatasetCompletenessFailure(error);
  const e = (error ?? '').toLowerCase();

  if (/not_runnable/.test(e)) {
    return { reason, category: 'not_runnable' };
  }
  // Session: explicit SESSION_* codes, "session expired", a recording-replay
  // "session unavailable" (the agent's BOUND login session is missing/expired —
  // browser_worker._handle / recording_fetch raise SessionNotBoundError), any
  // "bind a … session" remediation phrase, or the "session … has no bound <role>
  // agent" / "no bound … agent" surface. All route to the bind-session CTA so the
  // user is never left without a way to attach a fresh login (the dead-end the user
  // hit when "session unavailable" fell through to 'generic').
  if (
    /session_expired|session_required|session expired/.test(e) ||
    /session (is )?unavailable|bound login session is (unavailable|expired)/.test(e) ||
    /bind a (fresh )?(login )?session/.test(e) ||
    (/\bsession\b/.test(e) && /\bno bound\b/.test(e)) ||
    /no bound .* agent/.test(e)
  ) {
    return { reason, category: 'session' };
  }
  if (/permissionerror|access denied|permission denied|forbidden|not authorized|unauthorized/.test(e)) {
    return { reason, category: 'permission' };
  }
  void agentId; // reserved for future per-agent CTA targeting
  return { reason, category: 'generic' };
}

/**
 * Recover the failing fetch agent's id from the failure reason when no per-step
 * work-node carries it (a browser-recording fetch fails at the activity level, so
 * the run-level error is the only surface). The SessionNotBound message embeds it
 * as: "... for agent 'frt_sale_transaction_report' — bind a session at run start".
 * Without this the bind dialog can't know which step needs a session and falls back
 * to the dead-end "open Sessions to bind manually" branch the user got stuck on.
 */
export function agentIdFromReason(reason: string | null | undefined): string | undefined {
  if (!reason) return undefined;
  const m = reason.match(/\bagent ['"]([^'"]+)['"]/);
  return m?.[1] || undefined;
}

/**
 * i18n key for the SHORT, node-level label of a failure category — used by the
 * run DAG node (NeonAgentNode) to show "phiên / quyền / không chạy được / khác"
 * without re-implementing the classifier. The banner CTAs live in RunDetail.
 */
export function failureCategoryLabelKey(category: FailureCategory): string {
  switch (category) {
    case 'session':
      return 'neon.node.fail.session';
    case 'permission':
      return 'neon.node.fail.permission';
    case 'not_runnable':
      return 'neon.node.fail.notRunnable';
    default:
      return 'neon.node.fail.generic';
  }
}
