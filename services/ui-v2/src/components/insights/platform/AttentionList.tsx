/**
 * "Cần chú ý" của dashboard nền tảng (spec platform-overview-dashboard R-8, R-9): ba loại do backend quyết bằng luật
 * tất định — quy trình đã phát hành mà 0 lượt trong kỳ, phòng 0 lượt trong kỳ, quy trình lỗi cao. FE chỉ hiện:
 * các quy trình không có lượt gộp thành MỘT ô có số đếm (tên trong danh sách mở ra được), còn lại mỗi mục một ô.
 * Màu chỉ là phụ — mỗi ô có chữ nói rõ việc gì.
 */
import { fmtNumber } from "@/lib/format";
import { t } from "@/lib/i18n";
import { OverviewCard } from "@/components/insights/OverviewCard";
import { MSG } from "@/components/insights/platform/PlatformPanel.messages";
import { fmtPct } from "@/components/insights/platform/platformFormat";
import type { PlatformAttention } from "@/lib/insightsPlatformApi";

const WARN = "rounded-lg bg-status-warn-bg px-3 py-1.5 text-xs text-status-warn";
const ERR = "rounded-lg bg-status-err-bg px-3 py-1.5 text-xs text-status-err";

export function AttentionList({ items }: { items: PlatformAttention[] }) {
  const idleWorkflows = items.filter((a) => a.kind === "idle_workflow");
  const idleDepartments = items.filter((a) => a.kind === "idle_department");
  const highError = items.filter((a) => a.kind === "high_error");
  return (
    <OverviewCard title={t(MSG.attentionTitle)} testId="platform-attention">
      {items.length === 0 ? (
        <p className="text-sm text-muted" data-testid="platform-attention-none">{t(MSG.attentionNone)}</p>
      ) : (
        <ul className="flex flex-wrap items-start gap-2">
          {idleWorkflows.length > 0 && (
            <li data-testid="platform-attention-idle-workflows" className={WARN}>
              <details>
                <summary className="cursor-pointer">{t(MSG.idleWorkflows, { n: fmtNumber(idleWorkflows.length) })}</summary>
                <ul className="mt-1 list-disc pl-4">
                  {idleWorkflows.map((a) => <li key={a.id} data-i18n="user-content">{a.name}</li>)}
                </ul>
              </details>
            </li>
          )}
          {idleDepartments.map((a) => (
            <li key={a.id} data-testid={`platform-attention-department-${a.id}`} className={WARN} data-i18n="user-content">
              {t(MSG.idleDepartment, { name: a.name })}
            </li>
          ))}
          {highError.map((a) => (
            <li key={a.id} data-testid={`platform-attention-error-${a.id}`} className={ERR} data-i18n="user-content">
              {t(MSG.highError, { name: a.name, rate: fmtPct(a.value) })}
            </li>
          ))}
        </ul>
      )}
    </OverviewCard>
  );
}
