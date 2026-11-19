/**
 * Một hàng chuỗi trong editor bước duyệt của thẻ "Tự duyệt" (spec approval-policy-admin R-8, R-9):
 * ô tick áp dụng (có `<label htmlFor>`), chế độ hiện tại + cảnh báo "Cần xem lại" / "Cần chú ý",
 * lệnh ghi đứng tên ai theo chiến lược của chuỗi, và nhãn "Dùng PAT của bạn".
 */
import { Badge } from "@/components/ui";
import { CheckboxField } from "@/components/admin/adminUi";
import { AUTO_APPROVAL_MSG as M, actorLabel, modeLabel } from "@/components/admin/autoApproval.messages";
import type { AutoApprovalTenant } from "@/lib/adminAutoApprovalApi";
import { fmtDateTime } from "@/lib/format";
import { t } from "@/lib/i18n";

export function AutoApprovalTenantRow({
  stepKey, tenant, label, checked, disabled, onToggle,
}: {
  /** Tiền tố id duy nhất của bước (id của checkbox). */
  stepKey: string;
  tenant: AutoApprovalTenant;
  /** Tên hiển thị của chuỗi. */
  label: string;
  checked: boolean;
  disabled: boolean;
  onToggle: (tenantId: string) => void;
}) {
  const policy = tenant.policy;
  const id = `${stepKey}-tenant-${tenant.tenant_id}`;
  return (
    <tr className="border-t border-line align-top">
      <td className="px-4 py-3">
        <CheckboxField id={id} label={label} checked={checked} disabled={disabled}
          onChange={() => onToggle(tenant.tenant_id)} />
      </td>
      <td className="px-4 py-3">
        <div className="flex flex-wrap items-center gap-2">
          <span className="text-ink">{modeLabel(policy?.mode ?? "require")}</span>
          {policy?.stale || policy?.status === "needs_review" ? (
            <Badge className="bg-status-warn-bg text-status-warn">{t(M.badgeReview)}</Badge>
          ) : null}
          {policy?.status === "needs_attention" && (
            <Badge className="bg-status-warn-bg text-status-warn">{t(M.badgeAttention)}</Badge>
          )}
        </div>
        {policy && (
          <p className="mt-1 text-xs text-muted">
            {t(M.setBy, { who: policy.set_by, when: fmtDateTime(policy.set_at) })}
          </p>
        )}
      </td>
      <td className="px-4 py-3">
        <ul className="flex flex-col gap-1">
          {tenant.writes_as.map((w) => (
            <li key={w.server_key} className="text-sm text-ink">
              <span className="font-mono text-xs text-muted">{w.server_key}</span> · {actorLabel(w.actor_kind)}
            </li>
          ))}
        </ul>
        {tenant.uses_admin_pat && (
          <Badge className="mt-1 bg-status-info-bg text-status-info">{t(M.badgeAdminPat)}</Badge>
        )}
      </td>
    </tr>
  );
}
