/**
 * Trang "Quản trị kho văn bản" — vỏ 9 tab (spec kb-doc-faq-lifecycle v2 R-48, R-36, R-41, T-24;
 * trước đó kb-policy-chatbot T-7, kb-feedback-wave AD-4, kb-harness-wave-4 R-27).
 *
 * Quyền THỰC SỰ do backend quyết (`require_permission("kb.admin")`); ở đây chỉ bật/tắt hiển
 * thị theo `capabilities` và nói rõ khi không có quyền — màn không bao giờ im lặng trống rỗng.
 * Mọi tab cùng một quyền `kb.admin` (AD-4: không thêm mục nav); quyền ghi Cấu hình (`kb.config`)
 * do từng panel tự đọc.
 *
 * Dải tab là DỮ LIỆU (`KB_TABS` trong `KbAdminTabs.ts` + `TAB_PANELS` dưới đây). Badge "việc
 * cần làm" của cả dải đến từ MỘT truy vấn `/kb/worklist/counts` — `counts[t.id] ?? 0`, không `if`
 * theo tên tab (R-27 (a)).
 *
 * Liên kết sâu: tab ở `?tab=<id>` (đổi tab ⇒ URL chỉ còn `tab`, bỏ tham số của tab cũ); id lạ /
 * thiếu ⇒ "documents"; slug cũ (trước v2) ⇒ thay URL bằng đích mới (`LEGACY_TAB_REDIRECTS`).
 * Văn bản đọc `?doc=` / `?doc_view=`, Bảng bị giữ đọc `?document_id=`, Cấu hình đọc `?section=`.
 *
 * R-41: dải đỏ "Chatbot đang TẮT" nằm TRÊN dải tab (mọi tab); nút của nó mở Cấu hình → Kill switch.
 */
import { useEffect, type ComponentType } from "react";
import { useQuery } from "@tanstack/react-query";
import { useSearchParams } from "react-router-dom";
import { useCapability } from "@/lib/useCapability";
import { cn } from "@/lib/format";
import { kbWorklistApi } from "@/lib/kbWorklistApi";
import type { KbWorklistCounts } from "@/lib/kbWorklistApi";
import { CHAT_SWITCH_COPY } from "@/lib/kbChatSwitchLabels";
import { ErrorNote, PageHeader } from "@/components/ui";
import { ChatSwitchBanner } from "@/components/kb/ChatSwitchBanner";
import { ChatSwitchPanel } from "@/components/kb/ChatSwitchPanel";
import { DictionaryTab } from "@/components/kb/DictionaryTab";
import { DocumentsTab } from "@/components/kb/DocumentsTab";
import { QuarantineTab } from "@/components/kb/QuarantineTab";
import { UnansweredTab } from "@/components/kb/UnansweredTab";
import { FaqTab } from "@/components/kb/FaqTab";
import { FeedbackTab } from "@/components/kb/FeedbackTab";
import { GateLogTab } from "@/components/kb/GateLogTab";
import { LifecycleConfigTab, type ConfigSectionEntry } from "@/components/kb/LifecycleConfigTab";
import { QualityTab } from "@/components/kb/QualityTab";
import { KB_TAB_PARAM } from "@/components/kb/DocLifecycleShared";
import {
  DEFAULT_KB_TAB, KB_CONFIG_TAB, KB_SECTION_PARAM, KB_TABS, KILL_SWITCH_SECTION,
  isKbTabId, legacyTabTarget, type KbTabId,
} from "@/pages/KbAdminTabs";
import { defineMessages, t } from "@/lib/i18n";
import { TAB_STRIP_CLASS, useTabStrip } from "@/lib/useTabStrip";

const MSG = defineMessages({
  title: { id: "kb.admin-page.title", defaultMessage: "Quản trị kho văn bản", description: "Tiêu đề trang" },
  desc: { id: "kb.admin-page.desc", defaultMessage: "Nạp văn bản, khai hiệu lực · phạm vi áp dụng · quyền xem; duyệt FAQ theo chuỗi 2 cấp, giữ từ điển và theo dõi cổng xuất bản, câu hỏi chưa trả lời được.", description: "Mô tả trang" },
  noAdmin: { id: "kb.admin-page.no-admin", defaultMessage: "Bạn chưa được cấp quyền quản trị kho văn bản (kb.admin). Liên hệ quản trị nền tảng để được cấp quyền — các thao tác bên dưới sẽ bị từ chối.", description: "Thiếu quyền kb.admin" },
  tabs: { id: "kb.admin-page.tabs", defaultMessage: "Khu vực quản trị", description: "aria-label tablist" },
  badge: { id: "kb.admin-page.badge", defaultMessage: "{n} việc cần xử lý", description: "aria-label số việc cần xử lý" },
});

/** Kill switch (R-41) là sub-tab đầu của Cấu hình (R-48), trước sáu sub-tab của S9-J. */
const CONFIG_LEADING: readonly ConfigSectionEntry[] = [
  // `label` là getter: hằng mức module không được chốt chữ theo ngôn ngữ lúc nạp (#1670).
  { id: KILL_SWITCH_SECTION, get label() { return CHAT_SWITCH_COPY.subTab; }, Panel: ChatSwitchPanel },
];

/** Cấu hình: sub-tab nằm trên `?section=` (đổi sub-tab giữ `tab=config`, bỏ tham số khác). */
function ConfigTab() {
  const [params, setParams] = useSearchParams();
  return (
    <LifecycleConfigTab
      section={params.get(KB_SECTION_PARAM)}
      onSectionChange={(id) => setParams({ [KB_TAB_PARAM]: KB_CONFIG_TAB, [KB_SECTION_PARAM]: id })}
      leading={CONFIG_LEADING}
    />
  );
}

/** Nội dung từng tab là DỮ LIỆU: `id → component`; khoá trùng `KB_TABS[].id`. */
const TAB_PANELS: Record<KbTabId, ComponentType> = {
  documents: DocumentsTab,
  faq: FaqTab,
  feedback: FeedbackTab,
  "ai-dashboard": QualityTab,
  dictionary: DictionaryTab,
  unanswered: UnansweredTab,
  quarantine: QuarantineTab,
  gate: GateLogTab,
  config: ConfigTab,
};

export function KbAdminPage() {
  const tabStripRef = useTabStrip();
  const [params, setParams] = useSearchParams();
  const raw = params.get(KB_TAB_PARAM);
  const legacy = legacyTabTarget(raw);
  const tab: KbTabId = legacy?.tab ?? (isKbTabId(raw) ? raw : DEFAULT_KB_TAB);

  // Slug cũ ⇒ thay URL tại chỗ (replace, không thêm lịch sử); tham số khác giữ nguyên.
  useEffect(() => {
    if (!legacy) return;
    setParams((prev) => {
      const next = new URLSearchParams(prev);
      next.set(KB_TAB_PARAM, legacy.tab);
      if (legacy.section) next.set(KB_SECTION_PARAM, legacy.section);
      return next;
    }, { replace: true });
  }, [legacy, setParams]);

  const setTab = (id: KbTabId) => setParams({ [KB_TAB_PARAM]: id });
  const openKillSwitch = () => setParams({ [KB_TAB_PARAM]: KB_CONFIG_TAB, [KB_SECTION_PARAM]: KILL_SWITCH_SECTION });
  const capability = useCapability("kb.admin");

  // R-27 (a): MỘT truy vấn cho cả dải badge; thiếu quyền / lỗi ⇒ map rỗng (không badge).
  const worklist = useQuery({
    queryKey: ["kb", "worklist", "counts"],
    queryFn: () => kbWorklistApi.counts(),
    enabled: capability.allowed,
  });
  const counts: KbWorklistCounts = worklist.data ?? {};

  const ActivePanel = TAB_PANELS[tab];

  return (
    <>
      <PageHeader
        title={t(MSG.title)}
        desc={t(MSG.desc)}
      />

      {capability.resolved && !capability.allowed && (
        <div className="mb-5">
          <ErrorNote message={t(MSG.noAdmin)} />
        </div>
      )}

      <div className="mb-5 empty:hidden">
        <ChatSwitchBanner onOpen={openKillSwitch} enabled={capability.allowed} />
      </div>

      <div ref={tabStripRef} role="tablist" aria-label={t(MSG.tabs)} className={`mb-5 flex gap-1 ${TAB_STRIP_CLASS}`}>
        {KB_TABS.map((tb) => {
          // `counts[tb.id] ?? 0` — tab không có tín hiệu worklist vắng mặt khỏi map ⇒ không badge.
          const badge = counts[tb.id] ?? 0;
          return (
            <button
              key={tb.id}
              type="button"
              role="tab"
              id={`kb-tab-${tb.id}`}
              aria-selected={tab === tb.id}
              aria-controls={`kb-panel-${tb.id}`}
              onClick={() => setTab(tb.id)}
              className={cn(
                "relative shrink-0 rounded-xl px-4 py-2 text-sm font-semibold transition focus:outline-none focus-visible:ring-2 focus-visible:ring-accent",
                tab === tb.id ? "bg-gradient-ai text-on-ai glow-ai" : "bg-card text-muted hover:text-ink",
              )}
            >
              {tb.label}
              {badge > 0 && (
                <span
                  className="ml-2 inline-flex min-w-[1.25rem] items-center justify-center rounded-full bg-status-warn-bg px-1.5 py-0.5 text-xs font-semibold text-status-warn"
                  aria-label={t(MSG.badge, { n: badge })}
                >
                  {badge}
                </span>
              )}
            </button>
          );
        })}
      </div>

      <div role="tabpanel" id={`kb-panel-${tab}`} aria-labelledby={`kb-tab-${tab}`}>
        <ActivePanel />
      </div>
    </>
  );
}
