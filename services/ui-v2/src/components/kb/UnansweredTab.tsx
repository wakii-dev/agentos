/**
 * Tab "Câu chưa trả lời được" — vùng làm việc của vòng tự học KB (spec kb-learning-loop R-2,
 * R-3, R-5; trước đó kb-quality-wave-2 R-26, v2 R-37 / R-52).
 *
 * IA (ghi ở spec §Design): KHÔNG thêm tab mới vào dải 9 tab của Quản trị kho văn bản (R-48) và
 * KHÔNG thêm mục nav — ba mục con nằm TRONG tab này vì cùng một nguồn dữ liệu (backlog câu từ
 * chối) và cùng quyền `kb.admin`:
 *  - **Danh sách câu** — backlog + nhóm nguyên nhân + chẩn đoán + đánh dấu ca kiểm;
 *  - **Lỗ hổng nội dung** (R-5) — cùng danh sách, nhóm cố định `content_gap`, cho chủ tài liệu;
 *  - **Ca kiểm hồi quy** (R-3) — bộ ca, các lần chạy lại hằng đêm, báo cáo, "Chạy ngay".
 * Mục con ở `?tab=unanswered&view=<id>` (slug tiếng Anh, rules §13.1); id lạ ⇒ danh sách.
 */
import { useSearchParams } from "react-router-dom";
import { cn } from "@/lib/format";
import { CONTENT_GAP_GROUP } from "@/lib/kbLearningLabels";
import { KB_TAB_PARAM } from "@/components/kb/DocLifecycleShared";
import { UnansweredList } from "@/components/kb/UnansweredList";
import { RegressionPanel } from "@/components/kb/RegressionPanel";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  list: { id: "kb.unanswered-tab.list", defaultMessage: "Danh sách câu", description: "Tên mục con" },
  gaps: { id: "kb.unanswered-tab.gaps", defaultMessage: "Lỗ hổng nội dung", description: "Tên mục con" },
  regression: { id: "kb.unanswered-tab.regression", defaultMessage: "Ca kiểm hồi quy", description: "Tên mục con" },
  tabs: { id: "kb.unanswered-tab.tabs", defaultMessage: "Mục của câu chưa trả lời", description: "aria-label" },
  gapsDesc: { id: "kb.unanswered-tab.gaps-desc", defaultMessage: "Câu Tím không trả lời được vì kho chưa có nội dung — gửi cho phòng ban chủ quản để bổ sung văn bản. Cấp 1 / Cấp 2 chỉ thấy câu thuộc danh mục của phòng mình.", description: "Mô tả mục lỗ hổng" },
  gapsEmpty: { id: "kb.unanswered-tab.gaps-empty", defaultMessage: "Chưa có câu nào được chẩn đoán là thiếu nội dung.", description: "Rỗng" },
});

export const UNANSWERED_VIEW_PARAM = "view";

export const UNANSWERED_VIEWS = [
  { id: "list", get label(): string { return t(MSG.list); } },
  { id: "gaps", get label(): string { return t(MSG.gaps); } },
  { id: "regression", get label(): string { return t(MSG.regression); } },
] as const;

export type UnansweredViewId = (typeof UNANSWERED_VIEWS)[number]["id"];

const isView = (v: string | null): v is UnansweredViewId => UNANSWERED_VIEWS.some((x) => x.id === v);

export function UnansweredTab() {
  const [params, setParams] = useSearchParams();
  const raw = params.get(UNANSWERED_VIEW_PARAM);
  const view: UnansweredViewId = isView(raw) ? raw : "list";
  const select = (id: UnansweredViewId) =>
    setParams({ [KB_TAB_PARAM]: "unanswered", [UNANSWERED_VIEW_PARAM]: id });

  return (
    <div className="flex flex-col gap-4">
      <div role="tablist" aria-label={t(MSG.tabs)} className="flex flex-wrap gap-1">
        {UNANSWERED_VIEWS.map((v) => (
          <button
            key={v.id} type="button" role="tab" id={`kb-unanswered-view-${v.id}`}
            aria-selected={view === v.id} aria-controls={`kb-unanswered-panel-${v.id}`}
            onClick={() => select(v.id)}
            className={cn(
              "rounded-xl px-3 py-1.5 text-xs font-semibold transition focus:outline-none focus-visible:ring-2 focus-visible:ring-accent",
              view === v.id ? "bg-gradient-ai text-on-ai" : "bg-card text-muted hover:text-ink",
            )}
          >
            {v.label}
          </button>
        ))}
      </div>
      <div role="tabpanel" id={`kb-unanswered-panel-${view}`} aria-labelledby={`kb-unanswered-view-${view}`}>
        {view === "list" && <UnansweredList />}
        {view === "gaps" && (
          <div className="flex flex-col gap-3">
            <p className="text-sm text-muted">
              {t(MSG.gapsDesc)}
            </p>
            <UnansweredList
              key="gaps" fixedGroup={CONTENT_GAP_GROUP}
              emptyHint={t(MSG.gapsEmpty)}
            />
          </div>
        )}
        {view === "regression" && <RegressionPanel />}
      </div>
    </div>
  );
}
