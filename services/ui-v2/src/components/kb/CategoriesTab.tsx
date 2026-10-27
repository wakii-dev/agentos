/**
 * Tab "Danh mục" — danh mục nghiệp vụ của văn bản (spec kb-feedback-wave **R-12**, #12;
 * wave-4 **R-30** mở bề mặt nhập **đầu mối** của danh mục, đóng **TD-0560**).
 *
 * Danh mục là **DỮ LIỆU, không phải code** (AD-3): HR/AF tự thêm, đổi nhãn, đổi thứ
 * tự, lưu trữ — đổi danh sách không cần release.
 *
 * Hai điều màn này phải nói rõ, vì cả hai đều từng làm người dùng tưởng mình đã sửa:
 *  - hàng **dùng chung** (10 dòng seed cho cả tập đoàn) chỉ đọc; đổi nhãn cho riêng
 *    đơn vị = THÊM danh mục cùng `slug` (backend upsert thành bản riêng, PATCH hàng
 *    dùng chung trả 409 `CATEGORY_IS_SHARED` kèm đúng câu hướng dẫn này);
 *  - **không có xoá**: "Lưu trữ" là xoá mềm, vì văn bản đã gán vẫn phải trỏ được
 *    tới một danh mục hợp lệ.
 *
 * `slug` là định danh máy (ASCII kebab-case) đi trên filter đã lưu nên **không sửa
 * được** — muốn đổi thì lưu trữ rồi tạo slug mới.
 *
 * **R-30 / TD-0560 — đầu mối của danh mục.** Mỗi danh mục của đơn vị có hai trường
 * bàn giao (`owner_contact`, `owner_department_slug`) mà nhánh trả lời `ai/kb_contact`
 * đọc trên basis `category`. Trước wave-4 không có đường HTTP/UI nào ghi được chúng
 * nên mọi câu rơi "đầu mối chung" (`tenant_default`); giờ sửa đầu mối ngay trên dòng.
 * `owner_department_slug` cũng là ASCII kebab-case (CHECK của R-14) ⇒ chặn sớm ở FE.
 */
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Plus } from "lucide-react";
import { kbApi, type KbCategoryOwnerFields, type KbCategoryWithOwner } from "@/lib/kbApi";
import { faqErrorMessage } from "@/lib/kbFaqApi";
import { Badge, Button, Card, EmptyState, ErrorNote, Field, Spinner, TextInput } from "@/components/ui";
import { CategoryOwnerForm, CategoryRowActions, SLUG_RE } from "@/components/kb/CategoryRowOwner";
import { useCanConfigure } from "@/components/kb/LifecycleConfigShared";

export function CategoriesTab() {
  const qc = useQueryClient();
  const [slug, setSlug] = useState("");
  const [label, setLabel] = useState("");
  const [ord, setOrd] = useState("");
  const [ownerContact, setOwnerContact] = useState("");
  const [ownerDept, setOwnerDept] = useState("");
  const [error, setError] = useState("");
  // Phòng ban sở hữu quyết định chuỗi duyệt của danh mục ⇒ quyền kb.config (review pass 1).
  const canConfigure = useCanConfigure();

  const list = useQuery({
    queryKey: ["kb", "categories", "all"],
    queryFn: () => kbApi.listCategories(true),
  });

  const create = useMutation({
    mutationFn: () => {
      const contact = ownerContact.trim();
      const dept = ownerDept.trim().toLowerCase();
      // Chỉ kèm đầu mối khi có — tạo danh mục không đầu mối gửi đúng {slug,label,ord}.
      const owner: KbCategoryOwnerFields = {};
      if (contact) owner.owner_contact = contact;
      if (dept) owner.owner_department_slug = dept;
      return kbApi.createCategory({
        slug: slug.trim().toLowerCase(),
        label: label.trim(),
        ord: ord.trim() ? Number(ord) : 0,
        ...owner,
      });
    },
    onMutate: () => setError(""),
    onSuccess: () => {
      setSlug("");
      setLabel("");
      setOrd("");
      setOwnerContact("");
      setOwnerDept("");
      qc.invalidateQueries({ queryKey: ["kb", "categories"] });
    },
    onError: (err) => setError(faqErrorMessage(err, "Không tạo được danh mục.")),
  });

  const submit = () => {
    setError("");
    const s = slug.trim().toLowerCase();
    if (!s || !SLUG_RE.test(s)) {
      setError("Mã danh mục phải là tiếng Anh, chữ thường, nối bằng dấu “-” (ví dụ: payroll-ops).");
      return;
    }
    if (!label.trim()) {
      setError("Nhập nhãn tiếng Việt để hiển thị.");
      return;
    }
    const dept = ownerDept.trim().toLowerCase();
    if (dept && !SLUG_RE.test(dept)) {
      setError("Mã phòng ban phải là tiếng Anh, chữ thường, nối bằng dấu “-” (ví dụ: tax-ops).");
      return;
    }
    create.mutate();
  };

  const rows: KbCategoryWithOwner[] = (list.data?.categories ?? []).map((c) => ({
    ...c,
    // Response mang owner_* (T-11 `_COLS`); `KbCategory` của bề mặt cũ chưa khai,
    // nên đọc phòng thủ ở đây — bề mặt khác không đổi hợp đồng.
    owner_contact: (c as Partial<KbCategoryWithOwner>).owner_contact ?? null,
    owner_department_slug: (c as Partial<KbCategoryWithOwner>).owner_department_slug ?? null,
  }));

  return (
    <div className="flex flex-col gap-5">
      <Card>
        <h3 className="text-base font-semibold text-ink">Thêm / đổi nhãn danh mục</h3>
        <p className="mt-1 text-xs text-muted">
          Nhập lại đúng mã của một danh mục dùng chung để tạo bản riêng của đơn vị (đổi
          nhãn cho riêng mình mà không ảnh hưởng đơn vị khác).
        </p>
        <form
          className="mt-4 grid gap-4 sm:grid-cols-3"
          onSubmit={(e) => {
            e.preventDefault();
            submit();
          }}
        >
          <Field id="kb-cat-slug" label="Mã danh mục" hint="Tiếng Anh, chữ thường, ví dụ: payroll-ops.">
            <TextInput id="kb-cat-slug" value={slug} maxLength={80} onChange={(e) => setSlug(e.target.value)} />
          </Field>
          <Field id="kb-cat-label" label="Nhãn tiếng Việt" hint="Chữ hiện trên văn bản và bộ lọc.">
            <TextInput id="kb-cat-label" value={label} maxLength={200} onChange={(e) => setLabel(e.target.value)} />
          </Field>
          <Field id="kb-cat-ord" label="Thứ tự" hint="Số nhỏ hiện trước. Để trống = 0.">
            <TextInput id="kb-cat-ord" inputMode="numeric" value={ord} onChange={(e) => setOrd(e.target.value)} />
          </Field>
          <Field
            id="kb-cat-new-owner"
            label="Đầu mối liên hệ"
            hint="Tuỳ chọn — hiện trong lời từ chối khi câu thuộc danh mục này thiếu căn cứ."
          >
            <TextInput
              id="kb-cat-new-owner"
              value={ownerContact}
              maxLength={200}
              onChange={(e) => setOwnerContact(e.target.value)}
            />
          </Field>
          <Field
            id="kb-cat-new-dept"
            label="Mã phòng ban"
            hint={canConfigure
              ? "Tuỳ chọn, tiếng Anh chữ thường (ví dụ: human-resources)."
              : "Chỉ quản trị nền tảng (kb.config) gán phòng ban sở hữu — phòng ban quyết chuỗi duyệt."}
          >
            <TextInput
              id="kb-cat-new-dept"
              disabled={!canConfigure}
              value={ownerDept}
              maxLength={80}
              onChange={(e) => setOwnerDept(e.target.value)}
            />
          </Field>
          <div className="flex flex-col gap-3 sm:col-span-3">
            {error && <ErrorNote message={error} />}
            <Button type="submit" className="self-start" disabled={create.isPending}>
              <Plus className="h-4 w-4" aria-hidden="true" />
              {create.isPending ? "Đang lưu…" : "Lưu danh mục"}
            </Button>
          </div>
        </form>
      </Card>

      {list.isLoading && <Spinner label="Đang tải danh mục…" />}
      {list.isError && (
        <ErrorNote message={faqErrorMessage(list.error, "Không tải được danh mục nghiệp vụ.")} />
      )}
      {!list.isLoading && !list.isError && rows.length === 0 && (
        <EmptyState title="Chưa có danh mục" hint="Danh mục giúp lọc kho văn bản và câu hỏi đáp theo nghiệp vụ." />
      )}

      {rows.length > 0 && (
        <div className="overflow-x-auto rounded-2xl border border-line">
          <table className="w-full min-w-[56rem] text-left text-sm">
            <caption className="sr-only">Danh mục nghiệp vụ của kho văn bản</caption>
            <thead className="bg-card-2 text-xs uppercase text-muted">
              <tr>
                <th scope="col" className="px-4 py-3">Danh mục</th>
                <th scope="col" className="px-4 py-3">Mã</th>
                <th scope="col" className="px-4 py-3">Thứ tự</th>
                <th scope="col" className="px-4 py-3">Trạng thái</th>
                <th scope="col" className="px-4 py-3">Đầu mối</th>
                <th scope="col" className="px-4 py-3">Thao tác</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((row) => (
                <tr key={row.id} className="border-t border-line-soft align-top">
                  <td className="px-4 py-3">
                    <p className="font-medium text-ink">{row.label}</p>
                    <p className="text-xs text-muted">
                      #{row.id}
                      {row.shared ? " · dùng chung toàn FRT" : ""}
                    </p>
                  </td>
                  <td className="px-4 py-3 text-xs text-muted">{row.slug}</td>
                  <td className="px-4 py-3 text-xs text-muted">{row.ord}</td>
                  <td className="px-4 py-3">
                    <Badge
                      className={row.status === "active"
                        ? "bg-status-ok-bg text-status-ok"
                        : "bg-line-soft text-muted"}
                    >
                      {row.status === "active" ? "Đang dùng" : "Đã lưu trữ"}
                    </Badge>
                  </td>
                  <td className="px-4 py-3">
                    {!row.shared ? (
                      <CategoryOwnerForm row={row} canSetDepartment={canConfigure} />
                    ) : (
                      <p className="text-xs text-muted">
                        {row.owner_contact || "Theo đầu mối chung của đơn vị."}
                      </p>
                    )}
                  </td>
                  <td className="px-4 py-3"><CategoryRowActions row={row} /></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
