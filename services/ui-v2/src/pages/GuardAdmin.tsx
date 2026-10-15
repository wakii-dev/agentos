/**
 * Trang "An toàn nội dung" (spec llm-guardrails T-9 · R-2, R-10).
 *
 * Quyền THỰC SỰ do backend quyết (`require_permission("guard.admin")`); ở đây chỉ
 * bật/tắt hiển thị theo `capabilities` và nói rõ khi không có quyền — màn không bao
 * giờ im lặng trống rỗng (cùng mẫu với trang Quản trị kho văn bản).
 */
import { useState } from "react";
import { useCapability } from "@/lib/useCapability";
import { cn } from "@/lib/format";
import { ErrorNote, PageHeader } from "@/components/ui";
import { GuardStatsCards } from "@/components/guard/GuardStatsCards";
import { GuardPolicyEditor } from "@/components/guard/GuardPolicyEditor";
import { GuardEventsTable } from "@/components/guard/GuardEventsTable";

const TABS = [
  { id: "stats", label: "Thống kê" },
  { id: "policy", label: "Chính sách" },
  { id: "events", label: "Nhật ký" },
] as const;

type TabId = (typeof TABS)[number]["id"];

export function GuardAdminPage() {
  const [tab, setTab] = useState<TabId>("stats");
  const capability = useCapability("guard.admin");

  return (
    <>
      <PageHeader
        title="An toàn nội dung"
        desc="Chính sách chặn nội dung vào/ra của nhân viên số theo nhóm chủ đề, và nhật ký những câu đã bị chặn hoặc chuyển hỗ trợ (chữ đã che danh tính)."
      />

      {capability.resolved && !capability.allowed && (
        <div className="mb-5">
          <ErrorNote message="Bạn chưa được cấp quyền quản trị an toàn nội dung (guard.admin). Liên hệ quản trị nền tảng — các thao tác bên dưới sẽ bị từ chối." />
        </div>
      )}

      <div role="tablist" aria-label="Khu vực an toàn nội dung" className="mb-5 flex gap-1 overflow-x-auto">
        {TABS.map((t) => (
          <button
            key={t.id}
            type="button"
            role="tab"
            id={`guard-tab-${t.id}`}
            aria-selected={tab === t.id}
            aria-controls={`guard-panel-${t.id}`}
            onClick={() => setTab(t.id)}
            className={cn(
              "shrink-0 rounded-xl px-4 py-2 text-sm font-semibold transition focus:outline-none focus-visible:ring-2 focus-visible:ring-accent",
              tab === t.id ? "bg-gradient-ai text-on-ai glow-ai" : "bg-card text-muted hover:text-ink",
            )}
          >
            {t.label}
          </button>
        ))}
      </div>

      <div role="tabpanel" id={`guard-panel-${tab}`} aria-labelledby={`guard-tab-${tab}`}>
        {tab === "stats" && <GuardStatsCards />}
        {tab === "policy" && <GuardPolicyEditor />}
        {tab === "events" && <GuardEventsTable />}
      </div>
    </>
  );
}
