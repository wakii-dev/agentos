/**
 * Lọc pháp nhân (tenant) của dashboard nền tảng (spec platform-overview-dashboard R-2, R-9): "Tất cả" + các tenant
 * backend trả trong `tenants` của chính phản hồi (FE không có bảng tenant nào). Chọn một nút là ghi `tenant` lên URL
 * (`overviewUrl.ts`); "Tất cả" bỏ tham số. Nút đang chọn có `aria-pressed`. Kỳ và phòng giữ nguyên.
 */
import { cn } from "@/lib/format";
import { t } from "@/lib/i18n";
import { MSG } from "@/components/insights/platform/PlatformPanel.messages";
import type { PlatformTenant } from "@/lib/insightsPlatformApi";

const BASE = "rounded-lg px-3 py-1 text-sm font-semibold transition focus:outline-none focus-visible:ring-2 focus-visible:ring-accent";

export function TenantFilter({ tenants, value, onChange }: {
  tenants: PlatformTenant[];
  /** `id` đang lọc; `undefined` = mọi tenant. */
  value: string | undefined;
  onChange: (id: string | undefined) => void;
}) {
  return (
    <div role="group" aria-label={t(MSG.tenantGroup)} data-testid="platform-tenant-filter" className="inline-flex gap-1 rounded-xl border border-line bg-card p-0.5">
      <button
        type="button"
        data-testid="platform-tenant-all"
        aria-pressed={value === undefined}
        onClick={() => onChange(undefined)}
        className={cn(BASE, value === undefined ? "bg-accent text-accent-ink" : "text-muted hover:text-ink")}
      >
        {t(MSG.tenantAll)}
      </button>
      {tenants.map((tn) => (
        <button
          key={tn.id}
          type="button"
          data-testid={`platform-tenant-${tn.id}`}
          aria-pressed={value === tn.id}
          onClick={() => onChange(tn.id)}
          data-i18n="user-content"
          className={cn(BASE, value === tn.id ? "bg-accent text-accent-ink" : "text-muted hover:text-ink")}
        >
          {tn.name}
        </button>
      ))}
    </div>
  );
}
