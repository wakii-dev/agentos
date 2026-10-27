/**
 * Trang "Quản trị kho văn bản" (spec kb-policy-chatbot T-7 · R-01, R-02, R-07, R-17
 * + spec kb-feedback-wave **AD-4** + spec kb-harness-wave-4 **R-27** · **AD-4**).
 *
 * Quyền THỰC SỰ do backend quyết (`require_permission("kb.admin")`); ở đây chỉ
 * bật/tắt hiển thị theo `capabilities` và nói rõ khi không có quyền — màn không
 * bao giờ im lặng trống rỗng.
 *
 * AD-4: các màn mới của đợt kb-feedback-wave là **tab của trang này** (Đánh giá ·
 * Từ điển · Danh mục), của đợt kb-harness-wave-3 (Chuỗi duyệt, R-13), và của đợt
 * kb-harness-wave-4 (Bảng bị giữ / quarantine, R-27) — KHÔNG thêm mục nav mới:
 * chúng cùng một việc "trông kho tri thức" và cùng một quyền. Id tab là tiếng Anh
 * kebab-case (rules.md §13.1), nhãn hiển thị tiếng Việt.
 *
 * R-27 (a): badge "việc cần làm" cho cả dải tab đến từ MỘT truy vấn duy nhất
 * (`/kb/worklist/counts`) + `select`. Màn render `counts[t.id] ?? 0`, KHÔNG có một
 * `if` nào theo tên tab — thêm badge cho tab tương lai là việc của backend (thêm
 * một dòng vào registry dữ liệu), không phải sửa handler ở đây.
 *
 * Liên kết sâu (spec kb-doc-faq-lifecycle R-15/R-19/R-20): tab đang mở nằm ở `?tab=<id>`
 * (react-router search params, đổi tab ⇒ cập nhật URL, bỏ tham số của tab cũ); id lạ /
 * thiếu ⇒ "documents". Tab Văn bản đọc thêm `?doc=<id>`. Định dạng: `kbDocumentSearch`.
 */
import { type ComponentType } from "react";
import { useQuery as useWorklistQuery } from "@tanstack/react-query";
import { useSearchParams } from "react-router-dom";
import { useCapability } from "@/lib/useCapability";
import { cn } from "@/lib/format";
import { kbWorklistApi } from "@/lib/kbWorklistApi";
import type { KbWorklistCounts } from "@/lib/kbWorklistApi";
import { ErrorNote, PageHeader } from "@/components/ui";
import { ApprovalStagesTab } from "@/components/kb/ApprovalStagesTab";
import { CategoriesTab } from "@/components/kb/CategoriesTab";
import { DictionaryTab } from "@/components/kb/DictionaryTab";
import { DocumentsTab } from "@/components/kb/DocumentsTab";
import { QuarantineTab } from "@/components/kb/QuarantineTab";
import { ScopesTab } from "@/components/kb/ScopesTab";
import { SourcesTab } from "@/components/kb/SourcesTab";
import { UnansweredTab } from "@/components/kb/UnansweredTab";
import { FaqTab } from "@/components/kb/FaqTab";
import { FeedbackTab } from "@/components/kb/FeedbackTab";
import { GateLogTab } from "@/components/kb/GateLogTab";
import { LifecycleConfigTab } from "@/components/kb/LifecycleConfigTab";
import { QualityTab } from "@/components/kb/QualityTab";
import { WarningsTab } from "@/components/kb/WarningsTab";
import { KB_TAB_PARAM } from "@/components/kb/DocLifecycleShared";

const TABS = [
  { id: "documents", label: "Văn bản" },
  { id: "faq", label: "FAQ" },
  // spec kb-doc-faq-lifecycle R-15 / R-19 / D-7: cảnh báo, chỉ số AI, cấu hình vòng đời.
  { id: "warnings", label: "Cảnh báo" },
  { id: "quality", label: "Chỉ số AI" },
  { id: "lifecycle-config", label: "Cấu hình vòng đời" },
  { id: "feedback", label: "Đánh giá" },
  { id: "dictionary", label: "Từ điển" },
  { id: "categories", label: "Danh mục" },
  // R-13: chuỗi phê duyệt là DỮ LIỆU — cấu hình ở đây, không phải release.
  { id: "approval-stages", label: "Chuỗi duyệt" },
  // R-27 (b) / AD-4: bảng bị cổng nạp giữ lại là một TAB, không thêm nav.
  { id: "quarantine", label: "Bảng bị giữ" },
  { id: "sources", label: "Nguồn đồng bộ" },
  { id: "gate", label: "Nhật ký cổng" },
  { id: "scopes", label: "Phạm vi" },
  { id: "unanswered", label: "Câu chưa trả lời được" },
] as const;

type TabId = (typeof TABS)[number]["id"];

/**
 * Nội dung từng tab là DỮ LIỆU: `id → component`, không phải chuỗi `if`/`&&`. Khoá
 * trùng `TABS[].id`; thêm tab là thêm một dòng ở `TABS` + một dòng ở đây.
 */
const TAB_PANELS: Record<TabId, ComponentType> = {
  documents: DocumentsTab,
  faq: FaqTab,
  warnings: WarningsTab,
  quality: QualityTab,
  "lifecycle-config": LifecycleConfigTab,
  feedback: FeedbackTab,
  dictionary: DictionaryTab,
  categories: CategoriesTab,
  "approval-stages": ApprovalStagesTab,
  quarantine: QuarantineTab,
  sources: SourcesTab,
  gate: GateLogTab,
  scopes: ScopesTab,
  unanswered: UnansweredTab,
};

const isTabId = (v: string | null): v is TabId => TABS.some((t) => t.id === v);

export function KbAdminPage() {
  const [params, setParams] = useSearchParams();
  const raw = params.get(KB_TAB_PARAM);
  const tab: TabId = isTabId(raw) ? raw : "documents";
  // Đổi tab = URL mới chỉ mang `tab` (tham số riêng của tab cũ, vd `doc`, bị bỏ).
  const setTab = (id: TabId) => setParams({ [KB_TAB_PARAM]: id });
  const capability = useCapability("kb.admin");

  // R-27 (a): MỘT truy vấn cho cả dải badge. `select` trả thẳng map `{tab_id: n}`;
  // thiếu quyền / lỗi ⇒ map rỗng (không badge), không làm hỏng dải tab.
  const worklist = useWorklistQuery({
    queryKey: ["kb", "worklist", "counts"],
    queryFn: () => kbWorklistApi.counts(),
    select: (data): KbWorklistCounts => data,
    enabled: capability.allowed,
  });
  const counts: KbWorklistCounts = worklist.data ?? {};

  const ActivePanel = TAB_PANELS[tab];

  return (
    <>
      <PageHeader
        title="Quản trị kho văn bản"
        desc="Nạp văn bản, khai hiệu lực · phạm vi áp dụng · quyền xem; sửa FAQ tự sinh và theo dõi cổng xuất bản, mâu thuẫn, câu hỏi chưa trả lời được."
      />

      {capability.resolved && !capability.allowed && (
        <div className="mb-5">
          <ErrorNote message="Bạn chưa được cấp quyền quản trị kho văn bản (kb.admin). Liên hệ quản trị nền tảng để được cấp quyền — các thao tác bên dưới sẽ bị từ chối." />
        </div>
      )}

      <div role="tablist" aria-label="Khu vực quản trị" className="mb-5 flex gap-1 overflow-x-auto">
        {TABS.map((t) => {
          // `counts[t.id] ?? 0` — zero if theo tên tab (R-27 (a)): một tab không có
          // tín hiệu worklist thì vắng mặt khỏi map ⇒ không badge.
          const badge = counts[t.id] ?? 0;
          return (
            <button
              key={t.id}
              type="button"
              role="tab"
              id={`kb-tab-${t.id}`}
              aria-selected={tab === t.id}
              aria-controls={`kb-panel-${t.id}`}
              onClick={() => setTab(t.id)}
              className={cn(
                "relative shrink-0 rounded-xl px-4 py-2 text-sm font-semibold transition focus:outline-none focus-visible:ring-2 focus-visible:ring-accent",
                tab === t.id ? "bg-gradient-ai text-on-ai glow-ai" : "bg-card text-muted hover:text-ink",
              )}
            >
              {t.label}
              {badge > 0 && (
                <span
                  className="ml-2 inline-flex min-w-[1.25rem] items-center justify-center rounded-full bg-status-warn-bg px-1.5 py-0.5 text-xs font-semibold text-status-warn"
                  aria-label={`${badge} việc cần xử lý`}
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
