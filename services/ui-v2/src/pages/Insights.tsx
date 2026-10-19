/**
 * Màn "Giá trị & điểm nghẽn" — `/insights` (+ `/insights/:tab`).
 *
 * Gộp ba màn v2 (`/value`, `/insights/bottlenecks`, `/insights/goals`) thành MỘT màn
 * ba tab vì chúng là một mạch đọc: giá trị đang ở đâu → chỗ nào nghẽn → đặt mục tiêu
 * cho chỗ nghẽn đó. Tab nằm trên URL (`value|bottlenecks|goals`) nên link cũ của v2
 * chuyển được 1-1 và F5/Back vẫn đúng tab (xem handoff AD-D1).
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
import { WINDOW_DAYS, isoDaysAgo, type Bottleneck } from "@/lib/insightsApi";

const TABS = [
  { id: "value", label: "Giá trị" },
  { id: "bottlenecks", label: "Điểm nghẽn" },
  { id: "goals", label: "Mục tiêu" },
] as const;

export type InsightsTabId = (typeof TABS)[number]["id"];

function tabFromParam(raw: string | undefined): InsightsTabId {
  return TABS.some((t) => t.id === raw) ? (raw as InsightsTabId) : "value";
}

export function InsightsPage() {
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
        title="Giá trị & điểm nghẽn"
        desc="Quy trình đang tiết kiệm được gì, chỗ nào đang nghẽn, và mục tiêu cải thiện đang đi tới đâu."
        actions={
          tab !== "goals" ? (
            <div className="flex items-center gap-1" role="group" aria-label="Khoảng thời gian">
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
                  {d} ngày
                </button>
              ))}
            </div>
          ) : undefined
        }
      />

      <div role="tablist" aria-label="Khu vực giá trị và điểm nghẽn" className="mb-5 flex gap-1 overflow-x-auto">
        {TABS.map((t) => (
          <button
            key={t.id}
            type="button"
            role="tab"
            id={`insights-tab-${t.id}`}
            aria-selected={tab === t.id}
            aria-controls={`insights-panel-${t.id}`}
            onClick={() => go(t.id)}
            className={cn(
              "shrink-0 rounded-xl px-4 py-2 text-sm font-semibold transition focus:outline-none focus-visible:ring-2 focus-visible:ring-accent",
              tab === t.id ? "bg-gradient-ai text-on-ai glow-ai" : "bg-card text-muted hover:text-ink",
            )}
          >
            {t.label}
          </button>
        ))}
      </div>

      <div role="tabpanel" id={`insights-panel-${tab}`} aria-labelledby={`insights-tab-${tab}`}>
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
