/**
 * Sub-tab Cấu hình → "Danh mục" — danh mục nghiệp vụ của văn bản (spec kb-feedback-wave
 * **R-12**; wave-4 **R-30** đầu mối; kb-doc-faq-lifecycle v2 **R-25**, **R-26**).
 *
 * Danh mục là **DỮ LIỆU, không phải code** (AD-3). v2:
 *  - **chỉ Quản trị ghi** (`kb.config`, R-26): Cấp 1 / Cấp 2 thấy ghi chú "chỉ đọc" và biểu
 *    mẫu / ô sửa / nút lưu trữ ở trạng thái KHOÁ (R-48), không có đường gửi (server vẫn chặn 403);
 *  - **mã phòng ban bắt buộc** (R-25) ở cả tạo mới lẫn sửa — 422 `DEPARTMENT_REQUIRED`;
 *    bảng có cột "Mã phòng ban".
 * Giữ nguyên hai luật cũ: hàng **dùng chung** chỉ đọc (đổi nhãn = THÊM danh mục cùng `slug`,
 * PATCH ⇒ 409 `CATEGORY_IS_SHARED`); **không có xoá** — "Lưu trữ" là xoá mềm. `slug` là định
 * danh máy (ASCII kebab-case) nên không sửa được.
 */
import { useQuery } from "@tanstack/react-query";
import { kbApi, type KbCategoryWithOwner } from "@/lib/kbApi";
import { faqErrorMessage } from "@/lib/kbFaqApi";
import { Badge, EmptyState, ErrorNote, Spinner } from "@/components/ui";
import { CategoryOwnerForm, CategoryRowActions } from "@/components/kb/CategoryRowOwner";
import { CategoryCreateForm } from "@/components/kb/CategoryCreateForm";
import { ConfigReadOnlyNote, useCanConfigure } from "@/components/kb/LifecycleConfigShared";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  loading: { id: "kb.categories-tab.loading", defaultMessage: "Đang tải danh mục…", description: "Spinner" },
  loadError: { id: "kb.categories-tab.load-error", defaultMessage: "Không tải được danh mục nghiệp vụ.", description: "Lỗi" },
  emptyTitle: { id: "kb.categories-tab.empty-title", defaultMessage: "Chưa có danh mục", description: "Rỗng" },
  emptyHint: { id: "kb.categories-tab.empty-hint", defaultMessage: "Danh mục giúp lọc kho văn bản và câu hỏi đáp theo nghiệp vụ.", description: "Rỗng" },
  caption: { id: "kb.categories-tab.caption", defaultMessage: "Danh mục nghiệp vụ của kho văn bản", description: "Caption" },
  colCategory: { id: "kb.categories-tab.col-category", defaultMessage: "Danh mục", description: "Tiêu đề cột" },
  colCode: { id: "kb.categories-tab.col-code", defaultMessage: "Mã", description: "Tiêu đề cột" },
  colDept: { id: "kb.categories-tab.col-dept", defaultMessage: "Mã phòng ban", description: "Tiêu đề cột" },
  colOrd: { id: "kb.categories-tab.col-ord", defaultMessage: "Thứ tự", description: "Tiêu đề cột" },
  colStatus: { id: "kb.categories-tab.col-status", defaultMessage: "Trạng thái", description: "Tiêu đề cột" },
  colOwner: { id: "kb.categories-tab.col-owner", defaultMessage: "Đầu mối", description: "Tiêu đề cột" },
  colActions: { id: "kb.categories-tab.col-actions", defaultMessage: "Thao tác", description: "Tiêu đề cột" },
  shared: { id: "kb.categories-tab.shared", defaultMessage: " · dùng chung toàn FRT", description: "Hậu tố (giữ dấu cách đầu)" },
  own: { id: "kb.categories-tab.own", defaultMessage: " · riêng của pháp nhân", description: "Hậu tố" },
  missing: { id: "kb.categories-tab.missing", defaultMessage: "Chưa có — cần bổ sung", description: "Thiếu mã phòng ban" },
  active: { id: "kb.categories-tab.active", defaultMessage: "Đang dùng", description: "Trạng thái" },
  archived: { id: "kb.categories-tab.archived", defaultMessage: "Đã lưu trữ", description: "Trạng thái" },
  defaultOwner: { id: "kb.categories-tab.default-owner", defaultMessage: "Theo đầu mối chung của pháp nhân.", description: "Đầu mối mặc định" },
});

export function CategoriesTab() {
  const canConfigure = useCanConfigure();
  const list = useQuery({
    queryKey: ["kb", "categories", "all"],
    queryFn: () => kbApi.listCategories(true),
  });

  const rows: KbCategoryWithOwner[] = (list.data?.categories ?? []).map((c) => ({
    ...c,
    // Response mang owner_* (T-11 `_COLS`); `KbCategory` cũ chưa khai ⇒ đọc phòng thủ.
    owner_contact: (c as Partial<KbCategoryWithOwner>).owner_contact ?? null,
    owner_department_slug: (c as Partial<KbCategoryWithOwner>).owner_department_slug ?? null,
  }));

  return (
    <div className="flex flex-col gap-5">
      {!canConfigure && <ConfigReadOnlyNote />}
      <CategoryCreateForm locked={!canConfigure} />

      {list.isLoading && <Spinner label={t(MSG.loading)} />}
      {list.isError && (
        <ErrorNote message={faqErrorMessage(list.error, t(MSG.loadError))} />
      )}
      {!list.isLoading && !list.isError && rows.length === 0 && (
        <EmptyState title={t(MSG.emptyTitle)} hint={t(MSG.emptyHint)} />
      )}

      {rows.length > 0 && (
        <div className="scrollbar-ui overflow-x-auto rounded-2xl border border-line">
          <table className="w-full min-w-[60rem] text-left text-sm">
            <caption className="sr-only">{t(MSG.caption)}</caption>
            <thead className="bg-card-2 text-xs uppercase text-muted">
              <tr>
                {[MSG.colCategory, MSG.colCode, MSG.colDept, MSG.colOrd, MSG.colStatus, MSG.colOwner, MSG.colActions].map((h) => (
                  <th key={h.id} scope="col" className="px-4 py-3">{t(h)}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {rows.map((row) => (
                <tr key={row.id} className="border-t border-line-soft align-top">
                  <td className="px-4 py-3">
                    <p className="font-medium text-ink">{row.label}</p>
                    <p className="text-xs text-muted">
                      #{row.id}{row.shared ? t(MSG.shared) : t(MSG.own)}
                    </p>
                  </td>
                  <td className="px-4 py-3 text-xs text-muted">{row.slug}</td>
                  <td className="px-4 py-3 text-xs">
                    {row.owner_department_slug
                      ? <code className="text-ink">{row.owner_department_slug}</code>
                      : <span className="text-status-warn">{t(MSG.missing)}</span>}
                  </td>
                  <td className="px-4 py-3 text-xs text-muted">{row.ord}</td>
                  <td className="px-4 py-3">
                    <Badge className={row.status === "active" ? "bg-status-ok-bg text-status-ok" : "bg-line-soft text-muted"}>
                      {row.status === "active" ? t(MSG.active) : t(MSG.archived)}
                    </Badge>
                  </td>
                  <td className="px-4 py-3">
                    {!row.shared ? (
                      <CategoryOwnerForm row={row} locked={!canConfigure} />
                    ) : (
                      <p className="text-xs text-muted">{row.owner_contact || t(MSG.defaultOwner)}</p>
                    )}
                  </td>
                  <td className="px-4 py-3">
                    <CategoryRowActions row={row} locked={!canConfigure} />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
