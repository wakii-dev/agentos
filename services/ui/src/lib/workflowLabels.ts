/**
 * Workflow id → Vietnamese display name lookup.
 *
 * Used by RunNew, RunDetail header, Dashboard "Việc chờ" cards, Approvals row
 * to surface friendlier names than the technical `workflow_id`. BE registry
 * extension (out of scope this plan) will eventually deprecate this.
 */
export const WORKFLOW_DISPLAY_NAME_VI: Record<string, string> = {
  'finance.tax_reconciliation.v2': 'Đối soát thuế CQT vs BI',
  'finance.tax_reconciliation': 'Đối soát thuế CQT vs BI',
  'finance.tax_resubmit': 'Gửi lại hoá đơn',
  'finance.bank_reconciliation': 'Đối soát ngân hàng',
  'finance.af_reconciliation': 'Đối soát AF',
};

export function workflowDisplayNameVi(
  workflowId: string | undefined | null,
  fallback?: string,
): string {
  if (!workflowId) return fallback ?? '—';
  return WORKFLOW_DISPLAY_NAME_VI[workflowId] ?? fallback ?? workflowId;
}
