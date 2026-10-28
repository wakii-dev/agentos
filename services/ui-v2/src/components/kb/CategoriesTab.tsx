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

      {list.isLoading && <Spinner label="Đang tải danh mục…" />}
      {list.isError && (
        <ErrorNote message={faqErrorMessage(list.error, "Không tải được danh mục nghiệp vụ.")} />
      )}
      {!list.isLoading && !list.isError && rows.length === 0 && (
        <EmptyState title="Chưa có danh mục" hint="Danh mục giúp lọc kho văn bản và câu hỏi đáp theo nghiệp vụ." />
      )}

      {rows.length > 0 && (
        <div className="overflow-x-auto rounded-2xl border border-line">
          <table className="w-full min-w-[60rem] text-left text-sm">
            <caption className="sr-only">Danh mục nghiệp vụ của kho văn bản</caption>
            <thead className="bg-card-2 text-xs uppercase text-muted">
              <tr>
                {["Danh mục", "Mã", "Mã phòng ban", "Thứ tự", "Trạng thái", "Đầu mối", "Thao tác"].map((h) => (
                  <th key={h} scope="col" className="px-4 py-3">{h}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {rows.map((row) => (
                <tr key={row.id} className="border-t border-line-soft align-top">
                  <td className="px-4 py-3">
                    <p className="font-medium text-ink">{row.label}</p>
                    <p className="text-xs text-muted">
                      #{row.id}{row.shared ? " · dùng chung toàn FRT" : " · riêng của đơn vị"}
                    </p>
                  </td>
                  <td className="px-4 py-3 text-xs text-muted">{row.slug}</td>
                  <td className="px-4 py-3 text-xs">
                    {row.owner_department_slug
                      ? <code className="text-ink">{row.owner_department_slug}</code>
                      : <span className="text-status-warn">Chưa có — cần bổ sung</span>}
                  </td>
                  <td className="px-4 py-3 text-xs text-muted">{row.ord}</td>
                  <td className="px-4 py-3">
                    <Badge className={row.status === "active" ? "bg-status-ok-bg text-status-ok" : "bg-line-soft text-muted"}>
                      {row.status === "active" ? "Đang dùng" : "Đã lưu trữ"}
                    </Badge>
                  </td>
                  <td className="px-4 py-3">
                    {!row.shared ? (
                      <CategoryOwnerForm row={row} locked={!canConfigure} />
                    ) : (
                      <p className="text-xs text-muted">{row.owner_contact || "Theo đầu mối chung của đơn vị."}</p>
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
