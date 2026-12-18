/**
 * Màn "Giá trị & điểm nghẽn" — `/insights` (+ `/insights/:tab`).
 *
 * Gộp ba màn v2 (`/value`, `/insights/bottlenecks`, `/insights/goals`) thành MỘT màn
 * ba tab vì chúng là một mạch đọc: giá trị đang ở đâu → chỗ nào nghẽn → đặt mục tiêu
 * cho chỗ nghẽn đó. Tab nằm trên URL (`value|bottlenecks|goals`) nên link cũ của v2
 * chuyển được 1-1 và F5/Back vẫn đúng tab (xem handoff AD-D1). Đứng đầu là tab "Tổng quan"
 * (`/insights/overview`): ticket theo phòng ban (spec insights-ticket-dashboard), chỉ người có
 * `insights.view_domain` thấy; người chỉ có `metrics.read` vào thẳng tab Giá trị (§Design 1, 1b).
 *
 * Khoảng thời gian (`?window=`) là state DÙNG CHUNG của các tab, nằm trên URL: hai tab phải nói về
 * cùng một cửa sổ, nếu không người đọc so hai số lệch nhau mà không biết. "Hôm nay" chỉ có ở tab
 * Tổng quan; sang tab khác thì về 7 ngày (§Design 7). Riêng tab Tổng quan còn có nút "Khoảng ngày" (`?from=&to=`,
 * thay cho `window`, tính theo ngày tạo trên Jira — R-18); sang tab khác thì khoảng ngày được bỏ.
 *
 * Khối đầu (phòng + kỳ, dãy tab, dòng "Kỳ này…" + bộ lọc pháp nhân của dashboard nền tảng) dính ở đầu vùng cuộn
 * (`data-testid="insights-sticky-header"`); chỉ phần thân tab cuộn (#3399).
 */
import { useState } from "react";
import { useNavigate, useParams, useSearchParams } from "react-router-dom";
import { EmptyState, PageHeader, Spinner } from "@/components/ui";
import { cn } from "@/lib/format";
import { ValuePanel } from "@/components/insights/ValuePanel";
import { BottlenecksPanel } from "@/components/insights/BottlenecksPanel";
import { GoalsPanel } from "@/components/insights/GoalsPanel";
import { OverviewPanel, OverviewSubheader, OverviewToolbar } from "@/components/insights/OverviewPanel";
import { DateRangePicker } from "@/components/insights/DateRangePicker";
import {
  DEPARTMENT_PARAM, FROM_PARAM, TENANT_PARAM, OVERVIEW_DEFAULT_WINDOW, TO_PARAM, WINDOW_PARAM, parseTicketWindow, rangeFromParams,
} from "@/components/insights/overviewUrl";
import { isoDaysAgo, type Bottleneck } from "@/lib/insightsApi";
import { TICKET_WINDOWS, type DateRange, type TicketWindow } from "@/lib/insightsTicketsApi";
import { defineMessages, t } from "@/lib/i18n";
import { useCapabilitySet } from "@/lib/useCapability";
import { TAB_STRIP_CLASS, useTabStrip } from "@/lib/useTabStrip";

const MSG = defineMessages({
  tabOverview: { id: "misc.insights.page.tab.overview", defaultMessage: "Tổng quan", description: "Tab tổng quan (ticket theo phòng ban)" },
  tabValue: { id: "misc.insights.page.tab.value", defaultMessage: "Giá trị", description: "Tab giá trị" },
  tabBottlenecks: { id: "misc.insights.page.tab.bottlenecks", defaultMessage: "Điểm nghẽn", description: "Tab điểm nghẽn" },
  tabGoals: { id: "misc.insights.page.tab.goals", defaultMessage: "Mục tiêu", description: "Tab mục tiêu" },
  title: { id: "misc.insights.page.title", defaultMessage: "Giá trị & điểm nghẽn", description: "Tiêu đề trang Giá trị & điểm nghẽn" },
  desc: { id: "misc.insights.page.desc", defaultMessage: "Quy trình đang tiết kiệm được gì, chỗ nào đang nghẽn, và mục tiêu cải thiện đang đi tới đâu.", description: "Mô tả trang" },
  window: { id: "misc.insights.page.window", defaultMessage: "Khoảng thời gian", description: "Nhãn a11y nhóm nút khoảng thời gian" },
  days: { id: "misc.insights.page.days", defaultMessage: "{d} ngày", description: "Nút khoảng thời gian; {d} = số ngày" },
  today: { id: "misc.insights.page.today", defaultMessage: "Hôm nay", description: "Nút kỳ 'Hôm nay' (chỉ tab Tổng quan)" },
  tablist: { id: "misc.insights.page.tablist", defaultMessage: "Khu vực giá trị và điểm nghẽn", description: "Nhãn a11y dãy tab" },
  noOverview: { id: "misc.insights.page.no-overview", defaultMessage: "Bạn chưa có quyền xem tab Tổng quan", description: "Người không có insights.view_domain mở /insights/overview" },
  noOverviewHint: { id: "misc.insights.page.no-overview-hint", defaultMessage: "Tab này dành cho trưởng phòng và quản trị nền tảng. Các tab Giá trị, Điểm nghẽn, Mục tiêu vẫn mở được.", description: "Giải thích thiếu quyền tab Tổng quan" },
  loading: { id: "misc.insights.page.loading", defaultMessage: "Đang tải…", description: "Spinner khi chưa biết quyền của người xem" },
});

/** Quyền của tab Tổng quan (spec insights-ticket-dashboard §Design 1b). */
export const OVERVIEW_PERMISSION = "insights.view_domain";

const TABS = [
  { id: "overview", label: MSG.tabOverview },
  { id: "value", label: MSG.tabValue },
  { id: "bottlenecks", label: MSG.tabBottlenecks },
  { id: "goals", label: MSG.tabGoals },
] as const;

export type InsightsTabId = (typeof TABS)[number]["id"];

/** `true` khi `raw` là mã tab có thật (`/insights/:tab`); route dùng để báo 404 cho tab lạ (#1736). */
export function isInsightsTab(raw: string | undefined): raw is InsightsTabId {
  return TABS.some((tb) => tb.id === raw);
}

/** Kỳ của ba tab cũ (giữ hành vi: mặc định 30 ngày; "Hôm nay" không có ở đây ⇒ 7). */
const DAY_WINDOWS: readonly TicketWindow[] = ["7", "30", "90"];
const DAYS_DEFAULT = 30;

function daysOf(raw: TicketWindow | null): number {
  if (raw === "today") return 7;
  return raw ? Number(raw) : DAYS_DEFAULT;
}

interface DayRange {
  days: number;
  from: string;
  to: string;
}

const dayRange = (days: number): DayRange => ({ days, from: isoDaysAgo(days), to: new Date().toISOString() });

/**
 * `[from, to]` của tab Giá trị, chốt một lần mỗi khi số ngày đổi: lấy giờ hiện tại mỗi render thì queryKey đổi liên
 * tục → TanStack Query fetch lại vô hạn. Giữ trong state và chỉ tính lại khi `days` khác lần chốt (mẫu "điều chỉnh
 * state khi prop đổi" của React) — đổi kỳ bằng nút, Back hay sửa URL đều đi qua đây.
 */
function useDayRange(days: number): DayRange {
  const [range, setRange] = useState(() => dayRange(days));
  if (range.days !== days) {
    const next = dayRange(days);
    setRange(next);
    return next;
  }
  return range;
}

export function InsightsPage() {
  const tabStripRef = useTabStrip();
  const { tab: tabParam } = useParams<{ tab?: string }>();
  const navigate = useNavigate();
  const [params, setParams] = useSearchParams();
  const { can, loading } = useCapabilitySet();
  const canOverview = can(OVERVIEW_PERMISSION);
  const tab: InsightsTabId = isInsightsTab(tabParam) ? tabParam : canOverview ? "overview" : "value";
  const tabs = TABS.filter((tb) => tb.id !== "overview" || canOverview);

  const rawWindow = parseTicketWindow(params.get(WINDOW_PARAM));
  const overviewWindow: TicketWindow = rawWindow ?? OVERVIEW_DEFAULT_WINDOW;
  const days = daysOf(rawWindow);
  const current: TicketWindow = tab === "overview" ? overviewWindow : (String(days) as TicketWindow);

  const [pendingBottleneck, setPendingBottleneck] = useState<Bottleneck | null>(null);
  const range = useDayRange(days);

  /** Phòng + tenant đang chọn đi theo khi đổi kỳ / tab (spec platform-overview-dashboard R-9). */
  const keptParams = () => {
    const p = new URLSearchParams();
    for (const key of [DEPARTMENT_PARAM, TENANT_PARAM]) {
      const v = params.get(key);
      if (v) p.set(key, v);
    }
    return p;
  };
  const go = (next: InsightsTabId) => {
    const p = keptParams();
    p.set(WINDOW_PARAM, next !== "overview" && current === "today" ? "7" : current);
    navigate(`/insights/${next}?${p.toString()}`);
  };
  const setWindow = (w: TicketWindow) => {
    const p = keptParams();
    p.set(WINDOW_PARAM, w);
    setParams(p);
  };
  // Khoảng ngày thay cho kỳ có sẵn: URL giữ `from` + `to` và bỏ `window` (F5 / Back / gửi link giữ đúng khoảng).
  const setRange = (r: DateRange) => {
    const p = keptParams();
    p.set(FROM_PARAM, r.from);
    p.set(TO_PARAM, r.to);
    setParams(p);
  };

  const showOverview = tab === "overview" && canOverview;
  const options: readonly TicketWindow[] = tab === "overview" ? TICKET_WINDOWS : DAY_WINDOWS;
  /** Khoảng ngày đang chọn (chỉ tab Tổng quan có); có khoảng ngày thì không nút kỳ nào được bấm. */
  const dateRange = tab === "overview" ? rangeFromParams(params) : null;

  return (
    <div className="ao-rise">
      {/* Khối đầu dính khi cuộn (spec platform-overview-dashboard, #3399): ô chọn phòng + kỳ + khoảng ngày, dãy tab,
          dòng "Kỳ này…" và bộ lọc pháp nhân. Chỉ phần thân bên dưới cuộn.
          `<main>` của AppShell là vùng cuộn (không có tổ tiên `overflow-hidden` nào chặn `sticky`); `z-20` dưới thanh
          trên `z-30`. Khoảng cách dưới PageHeader thu lại để khối dính thấp hơn. */}
      <div
        data-testid="insights-sticky-header"
        className="border-b border-line bg-bg pb-3 sticky top-0 z-20 [&>div:first-child]:mb-3"
      >
        <PageHeader
          title={t(MSG.title)}
          desc={t(MSG.desc)}
          actions={
            tab !== "goals" && (tab !== "overview" || showOverview) ? (
              <div className="flex flex-wrap items-center justify-end gap-2">
                {showOverview && <OverviewToolbar win={overviewWindow} />}
                <div className="flex items-center gap-1" role="group" aria-label={t(MSG.window)}>
                  {options.map((w) => (
                    <button
                      key={w}
                      type="button"
                      onClick={() => setWindow(w)}
                      aria-pressed={!dateRange && current === w}
                      className={cn(
                        "rounded-xl px-3 py-1.5 text-sm font-semibold transition focus:outline-none focus-visible:ring-2 focus-visible:ring-accent",
                        !dateRange && current === w ? "bg-accent/10 text-accent" : "bg-card text-muted hover:text-ink",
                      )}
                    >
                      {w === "today" ? t(MSG.today) : t(MSG.days, { d: Number(w) })}
                    </button>
                  ))}
                  {showOverview && <DateRangePicker range={dateRange} onApply={setRange} />}
                </div>
              </div>
            ) : undefined
          }
        />

        <div ref={tabStripRef} role="tablist" aria-label={t(MSG.tablist)} className={`flex gap-1 ${TAB_STRIP_CLASS}`}>
          {tabs.map((tb) => (
            <button
              key={tb.id}
              type="button"
              role="tab"
              id={`insights-tab-${tb.id}`}
              aria-selected={tab === tb.id}
              aria-controls={`insights-panel-${tb.id}`}
              onClick={() => go(tb.id)}
              className={cn(
                "shrink-0 rounded-xl px-4 py-2 text-sm font-semibold transition focus:outline-none focus-visible:ring-2 focus-visible:ring-accent",
                tab === tb.id ? "bg-gradient-ai text-on-ai glow-ai" : "bg-card text-muted hover:text-ink",
              )}
            >
              {t(tb.label)}
            </button>
          ))}
        </div>
        {showOverview && !loading && <div className="mt-3"><OverviewSubheader win={overviewWindow} /></div>}
      </div>

      <div role="tabpanel" id={`insights-panel-${tab}`} aria-labelledby={`insights-tab-${tab}`} className="pt-4">
        {tab === "overview" && (loading ? (
          <Spinner label={t(MSG.loading)} />
        ) : showOverview ? (
          <OverviewPanel win={overviewWindow} />
        ) : (
          <EmptyState title={t(MSG.noOverview)} hint={t(MSG.noOverviewHint)} />
        ))}
        {tab === "value" && <ValuePanel from={range.from} to={range.to} />}
        {tab === "bottlenecks" && (
          <BottlenecksPanel
            windowDays={days}
            onCreateGoal={(b) => {
              setPendingBottleneck(b);
              go("goals");
            }}
          />
        )}
        {tab === "goals" && (
          <GoalsPanel
            pendingBottleneck={pendingBottleneck}
            onConsumeBottleneck={() => setPendingBottleneck(null)}
          />
        )}
      </div>
    </div>
  );
}
