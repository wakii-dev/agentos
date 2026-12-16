/**
 * Màn "Giá trị & điểm nghẽn" — `/insights` (+ `/insights/:tab`).
 *
 * Gộp ba màn v2 (`/value`, `/insights/bottlenecks`, `/insights/goals`) thành MỘT màn
 * ba tab vì chúng là một mạch đọc: giá trị đang ở đâu → chỗ nào nghẽn → đặt mục tiêu
 * cho chỗ nghẽn đó. Tab nằm trên URL (`value|bottlenecks|goals`) nên link cũ của v2
 * chuyển được 1-1 và F5/Back vẫn đúng tab (xem handoff AD-D1). Đứng đầu là tab "Tổng quan"
 * (`/insights`, `/insights/overview`, mặc định): các con số cần xử lý ngay, theo đúng quyền xem của
 * người đang mở (spec portal-topbar-dashboard-overview).
 *
 * Khoảng thời gian là state DÙNG CHUNG của tab "Giá trị" và "Điểm nghẽn" — hai tab
 * phải nói về cùng một cửa sổ, nếu không người đọc so hai số lệch nhau mà không biết.
 */
import { useMemo, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { PageHeader } from "@/components/ui";
import { cn } from "@/lib/format";
import { ValuePanel } from "@/components/insights/ValuePanel";
import { BottlenecksPanel } from "@/components/insights/BottlenecksPanel";
import { GoalsPanel } from "@/components/insights/GoalsPanel";
import { OverviewPanel } from "@/components/insights/OverviewPanel";
import { WINDOW_DAYS, isoDaysAgo, type Bottleneck } from "@/lib/insightsApi";
import { defineMessages, t } from "@/lib/i18n";
import { TAB_STRIP_CLASS, useTabStrip } from "@/lib/useTabStrip";

const MSG = defineMessages({
  tabOverview: { id: "misc.insights.page.tab.overview", defaultMessage: "Tổng quan", description: "Tab tổng quan (mặc định)" },
  tabValue: { id: "misc.insights.page.tab.value", defaultMessage: "Giá trị", description: "Tab giá trị" },
  tabBottlenecks: { id: "misc.insights.page.tab.bottlenecks", defaultMessage: "Điểm nghẽn", description: "Tab điểm nghẽn" },
  tabGoals: { id: "misc.insights.page.tab.goals", defaultMessage: "Mục tiêu", description: "Tab mục tiêu" },
  title: { id: "misc.insights.page.title", defaultMessage: "Giá trị & điểm nghẽn", description: "Tiêu đề trang Giá trị & điểm nghẽn" },
  desc: { id: "misc.insights.page.desc", defaultMessage: "Quy trình đang tiết kiệm được gì, chỗ nào đang nghẽn, và mục tiêu cải thiện đang đi tới đâu.", description: "Mô tả trang" },
  window: { id: "misc.insights.page.window", defaultMessage: "Khoảng thời gian", description: "Nhãn a11y nhóm nút khoảng thời gian" },
  days: { id: "misc.insights.page.days", defaultMessage: "{d} ngày", description: "Nút khoảng thời gian; {d} = số ngày" },
  tablist: { id: "misc.insights.page.tablist", defaultMessage: "Khu vực giá trị và điểm nghẽn", description: "Nhãn a11y dãy tab" },
});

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

function tabFromParam(raw: string | undefined): InsightsTabId {
  return isInsightsTab(raw) ? raw : "overview";
}

export function InsightsPage() {
  const tabStripRef = useTabStrip();
  const { tab: tabParam } = useParams<{ tab?: string }>();
  const navigate = useNavigate();
  const tab = tabFromParam(tabParam);

  const [days, setDays] = useState<number>(30);
  const [pendingBottleneck, setPendingBottleneck] = useState<Bottleneck | null>(null);

  // `to` chốt một lần mỗi khi cửa sổ đổi: nếu lấy Date.now() mỗi render thì queryKey
  // đổi liên tục → TanStack Query fetch lại vô hạn.
  const window = useMemo(() => ({ from: isoDaysAgo(days), to: new Date().toISOString() }), [days]);

  const go = (next: InsightsTabId) => navigate(`/insights/${next}`);

  return (
    <div className="ao-rise">
      <PageHeader
        title={t(MSG.title)}
        desc={t(MSG.desc)}
        actions={
          tab !== "goals" ? (
            <div className="flex items-center gap-1" role="group" aria-label={t(MSG.window)}>
              {WINDOW_DAYS.map((d) => (
                <button
                  key={d}
                  type="button"
                  onClick={() => setDays(d)}
                  aria-pressed={days === d}
                  className={cn(
                    "rounded-xl px-3 py-1.5 text-sm font-semibold transition focus:outline-none focus-visible:ring-2 focus-visible:ring-accent",
                    days === d ? "bg-accent/10 text-accent" : "bg-card text-muted hover:text-ink",
                  )}
                >
                  {t(MSG.days, { d })}
                </button>
              ))}
            </div>
          ) : undefined
        }
      />

      <div ref={tabStripRef} role="tablist" aria-label={t(MSG.tablist)} className={`mb-5 flex gap-1 ${TAB_STRIP_CLASS}`}>
        {TABS.map((tb) => (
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

      <div role="tabpanel" id={`insights-panel-${tab}`} aria-labelledby={`insights-tab-${tab}`}>
        {tab === "overview" && <OverviewPanel days={days} />}
        {tab === "value" && <ValuePanel from={window.from} to={window.to} />}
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
