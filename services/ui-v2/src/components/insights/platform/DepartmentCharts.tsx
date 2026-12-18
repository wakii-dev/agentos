/**
 * Phần "theo phòng ban" của dashboard nền tảng (spec platform-overview-dashboard R-6, R-9): (1) `DepartmentComparison`
 * — thanh so sánh số lượt của các phòng cùng thang + tỉ lệ trọn luồng; (2) `DepartmentCards` — MỘT thẻ cho mỗi phòng
 * (kể cả phòng 0 lượt và nhóm "Chưa gắn phòng"): tên, pháp nhân có lượt, số nhân viên số / quy trình / lượt / p50,
 * cột nhỏ lượt theo mốc, thanh kết quả. Thẻ của phòng CÓ dashboard là một nút mở `?department=<id>`; phòng chưa có
 * dashboard thì thẻ chỉ để xem (không nút giả). Tỉ lệ = phần của số lượt phòng đó; lượt đang chạy là phần còn lại.
 */
import { cn, fmtNumber } from "@/lib/format";
import { t } from "@/lib/i18n";
import { OverviewCard } from "@/components/insights/OverviewCard";
import { SegBar, Sub } from "@/components/insights/platform/chartParts";
import { MSG } from "@/components/insights/platform/PlatformPanel.messages";
import { fmtDuration, fmtPct, maxOf, nameOf, shareOf } from "@/components/insights/platform/platformFormat";
import type { PlatformDepartment, PlatformTenant } from "@/lib/insightsPlatformApi";

export function DepartmentComparison({ departments }: { departments: PlatformDepartment[] }) {
  const max = maxOf(departments.map((d) => d.runs));
  return (
    <OverviewCard title={t(MSG.deptTitle)} aside={<Sub>{t(MSG.deptSub)}</Sub>} testId="platform-departments" className="h-full">
      <ul aria-label={t(MSG.deptListAria)} className="flex flex-1 flex-col justify-around gap-2">
        {departments.map((d) => {
          const rate = fmtPct(shareOf(d.full_auto, d.runs));
          return (
            <li
              key={d.id}
              data-testid={`platform-dept-row-${d.id}`}
              title={t(MSG.deptBarAria, { name: d.name, runs: fmtNumber(d.runs), pct: rate })}
              className="grid grid-cols-[6.5rem_minmax(0,1fr)_5rem_3rem] items-center gap-2 text-xs"
            >
              <span className="truncate text-ink" data-i18n="user-content">{d.name}</span>
              <SegBar max={max} segments={[{ value: d.runs, fill: "fill-accent" }]} />
              <span className="tabular-nums text-muted">{d.runs > 0 ? fmtNumber(d.runs) : t(MSG.deptNotRun)}</span>
              <span className="text-right font-bold tabular-nums text-ink">{rate}</span>
            </li>
          );
        })}
      </ul>
    </OverviewCard>
  );
}

const MINI_W = 200;
const MINI_H = 42;

/** Cột nhỏ số lượt theo mốc của một phòng (hợp đồng chỉ có tổng mỗi mốc, không tách kết quả). */
function MiniRuns({ series, name }: { series: number[]; name: string }) {
  const max = maxOf(series);
  const slot = MINI_W / Math.max(1, series.length);
  return (
    <svg viewBox={`0 0 ${MINI_W} ${MINI_H}`} role="img" aria-label={t(MSG.cardRunsAria, { name })} className="h-10 w-full">
      {series.map((v, i) =>
        v > 0 ? (
          <rect
            key={i} x={i * slot} y={MINI_H - Math.max(2, (v / max) * (MINI_H - 2))} width={Math.max(1, slot - 1)}
            height={Math.max(2, (v / max) * (MINI_H - 2))} className="fill-accent"
          />
        ) : null,
      )}
    </svg>
  );
}

function CardBody({ d, tenants }: { d: PlatformDepartment; tenants: PlatformTenant[] }) {
  const { runs } = d;
  const rates = {
    auto: fmtPct(shareOf(d.full_auto, runs)), human: fmtPct(shareOf(d.human, runs)), failed: fmtPct(shareOf(d.failed, runs)),
  };
  return (
    <>
      <span className="flex items-baseline justify-between gap-2">
        <b className="min-w-0 truncate text-sm text-ink" data-i18n="user-content">{d.name}</b>
        <span className="shrink-0 truncate text-xs text-muted" data-i18n="user-content">
          {d.tenants.map((id) => nameOf(tenants, id)).join(" · ")}
        </span>
      </span>
      <span className="block text-xs text-muted">
        {t(MSG.cardMeta, {
          dw: fmtNumber(d.workers), workflows: fmtNumber(d.workflows), runs: fmtNumber(runs), p50: fmtDuration(d.p50_s),
        })}
      </span>
      {runs > 0 ? (
        <>
          <MiniRuns series={d.series} name={d.name} />
          <SegBar
            max={runs}
            segments={[
              { value: d.full_auto, fill: "fill-accent" }, { value: d.human, fill: "fill-accent/40" }, { value: d.failed, fill: "fill-status-err" },
            ]}
          />
          <span className="block text-xs text-muted">{t(MSG.cardRates, { auto: rates.auto, human: rates.human, failed: rates.failed })}</span>
        </>
      ) : (
        <span className="grid h-10 place-items-center text-xs text-muted" data-testid={`platform-card-empty-${d.id}`}>{t(MSG.cardNoRuns)}</span>
      )}
      <span className={cn("block text-xs", d.has_dashboard ? "text-accent" : "text-muted")}>
        {d.has_dashboard ? <span aria-hidden="true">↗ </span> : null}
        {t(d.has_dashboard ? MSG.cardOpen : MSG.cardNoDashboard)}
      </span>
    </>
  );
}

const CARD_CLASS = "flex min-w-0 flex-col gap-1.5 rounded-xl border border-line bg-card p-3 text-left";

export function DepartmentCards({ departments, tenants, onOpen }: {
  departments: PlatformDepartment[];
  tenants: PlatformTenant[];
  /** Mở dashboard của một phòng (`?department=<id>`); chỉ gọi cho phòng `has_dashboard`. */
  onOpen: (id: string) => void;
}) {
  return (
    <OverviewCard title={t(MSG.cardsTitle)} aside={<Sub>{t(MSG.cardsSub)}</Sub>} testId="platform-cards">
      <ul className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
        {departments.map((d) => (
          <li key={d.id} className="flex min-w-0">
            {d.has_dashboard ? (
              <button
                type="button"
                aria-label={t(MSG.cardAria, { name: d.name })}
                data-testid={`platform-card-${d.id}`}
                onClick={() => onOpen(d.id)}
                className={cn(CARD_CLASS, "w-full cursor-pointer transition hover:border-accent focus:outline-none focus-visible:ring-2 focus-visible:ring-accent")}
              >
                <CardBody d={d} tenants={tenants} />
              </button>
            ) : (
              <div data-testid={`platform-card-${d.id}`} className={cn(CARD_CLASS, "w-full")}>
                <CardBody d={d} tenants={tenants} />
              </div>
            )}
          </li>
        ))}
      </ul>
    </OverviewCard>
  );
}
