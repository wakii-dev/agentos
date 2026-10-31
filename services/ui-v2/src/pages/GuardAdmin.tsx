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
import { defineMessages, t } from "@/lib/i18n";
import { TAB_STRIP_CLASS, useTabStrip } from "@/lib/useTabStrip";
import { ErrorNote, PageHeader } from "@/components/ui";
import { GuardStatsCards } from "@/components/guard/GuardStatsCards";
import { GuardPolicyEditor } from "@/components/guard/GuardPolicyEditor";
import { GuardEventsTable } from "@/components/guard/GuardEventsTable";

const MSG = defineMessages({
  tabStats: { id: "admin.guard.page.tab-stats", defaultMessage: "Thống kê", description: "Tab thống kê" },
  tabPolicy: { id: "admin.guard.page.tab-policy", defaultMessage: "Chính sách", description: "Tab chính sách" },
  tabEvents: { id: "admin.guard.page.tab-events", defaultMessage: "Nhật ký", description: "Tab nhật ký" },
  title: { id: "admin.guard.page.title", defaultMessage: "An toàn nội dung", description: "Tiêu đề trang An toàn nội dung" },
  desc: { id: "admin.guard.page.desc", defaultMessage: "Chính sách chặn nội dung vào/ra của nhân viên số theo nhóm chủ đề, và nhật ký những câu đã bị chặn hoặc chuyển hỗ trợ (chữ đã che danh tính).", description: "Mô tả trang An toàn nội dung" },
  noAccess: { id: "admin.guard.page.no-access", defaultMessage: "Bạn chưa được cấp quyền quản trị an toàn nội dung (guard.admin). Liên hệ quản trị nền tảng — các thao tác bên dưới sẽ bị từ chối.", description: "Cảnh báo thiếu quyền guard.admin" },
  tablist: { id: "admin.guard.page.tablist", defaultMessage: "Khu vực an toàn nội dung", description: "aria-label thanh tab" },
});

const TABS = [
  { id: "stats", label: MSG.tabStats },
  { id: "policy", label: MSG.tabPolicy },
  { id: "events", label: MSG.tabEvents },
] as const;

type TabId = (typeof TABS)[number]["id"];

export function GuardAdminPage() {
  const tabStripRef = useTabStrip();
  const [tab, setTab] = useState<TabId>("stats");
  const capability = useCapability("guard.admin");

  return (
    <>
      <PageHeader
        title={t(MSG.title)}
        desc={t(MSG.desc)}
      />

      {capability.resolved && !capability.allowed && (
        <div className="mb-5">
          <ErrorNote message={t(MSG.noAccess)} />
        </div>
      )}

      <div ref={tabStripRef} role="tablist" aria-label={t(MSG.tablist)} className={`mb-5 flex gap-1 ${TAB_STRIP_CLASS}`}>
        {TABS.map((tb) => (
          <button
            key={tb.id}
            type="button"
            role="tab"
            id={`guard-tab-${tb.id}`}
            aria-selected={tab === tb.id}
            aria-controls={`guard-panel-${tb.id}`}
            onClick={() => setTab(tb.id)}
            className={cn(
              "shrink-0 rounded-xl px-4 py-2 text-sm font-semibold transition focus:outline-none focus-visible:ring-2 focus-visible:ring-accent",
              tab === tb.id ? "bg-gradient-ai text-on-ai glow-ai" : "bg-card text-muted hover:text-ink",
            )}
          >
            {t(tb.label)}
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
