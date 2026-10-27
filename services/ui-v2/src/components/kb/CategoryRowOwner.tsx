/**
 * Phần theo-hàng của tab "Danh mục" (tách khỏi `CategoriesTab.tsx` cho gọn file,
 * **không đổi hành vi**): form sửa đầu mối của một danh mục riêng (R-30) và cụm
 * thao tác lưu trữ / dùng lại. Xem docstring đầu `CategoriesTab.tsx` cho bối cảnh
 * R-12 / R-30 / TD-0560.
 */
import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { kbApi, type KbCategoryOwnerFields, type KbCategoryWithOwner } from "@/lib/kbApi";
import { faqErrorMessage } from "@/lib/kbFaqApi";
import { Button, Field, TextInput } from "@/components/ui";

/** Chữ hoa/tiếng Việt/khoảng trắng đều bị backend từ chối ⇒ chặn sớm cho dễ hiểu. */
export const SLUG_RE = /^[a-z0-9]+(-[a-z0-9]+)*$/;

/**
 * Sửa đầu mối của MỘT danh mục riêng (R-30). Form cục bộ, chỉ PATCH đúng những
 * trường đã đổi — `""` gửi đi để XOÁ đầu mối, bỏ qua trường không đổi để backend
 * giữ nguyên (ngữ nghĩa `KbCategoryOwnerFields`). Không tự ghi gì khác.
 */
export function CategoryOwnerForm({ row, canSetDepartment = true }: {
  row: KbCategoryWithOwner;
  /** `kb.config` — phòng ban sở hữu quyết chuỗi duyệt (review pass 1); không có ⇒ chỉ xem. */
  canSetDepartment?: boolean;
}) {
  const qc = useQueryClient();
  const [contact, setContact] = useState(row.owner_contact ?? "");
  const [dept, setDept] = useState(row.owner_department_slug ?? "");
  const [error, setError] = useState("");

  const patch = useMutation({
    mutationFn: (body: KbCategoryOwnerFields) => kbApi.patchCategory(row.id, body),
    onMutate: () => setError(""),
    onSuccess: (updated) => {
      setContact(updated.owner_contact ?? "");
      setDept(updated.owner_department_slug ?? "");
      qc.invalidateQueries({ queryKey: ["kb", "categories"] });
    },
    onError: (err) => setError(faqErrorMessage(err, "Không lưu được đầu mối danh mục.")),
  });

  const dirty =
    contact.trim() !== (row.owner_contact ?? "") || dept.trim() !== (row.owner_department_slug ?? "");

  const save = () => {
    setError("");
    const slug = dept.trim().toLowerCase();
    if (slug && !SLUG_RE.test(slug)) {
      setError("Mã phòng ban phải là tiếng Anh, chữ thường, nối bằng dấu “-” (ví dụ: tax-ops).");
      return;
    }
    // Chỉ gửi trường đã đổi; "" XOÁ, giữ nguyên nếu không đổi.
    const body: KbCategoryOwnerFields = {};
    if (contact.trim() !== (row.owner_contact ?? "")) body.owner_contact = contact.trim();
    if (slug !== (row.owner_department_slug ?? "")) body.owner_department_slug = slug;
    patch.mutate(body);
  };

  return (
    <div className="flex flex-col gap-2">
      <Field
        id={`kb-cat-owner-${row.id}`}
        label="Đầu mối liên hệ"
        hint="Hiện trong lời từ chối khi câu hỏi thuộc danh mục này mà thiếu căn cứ."
      >
        <TextInput
          id={`kb-cat-owner-${row.id}`}
          value={contact}
          maxLength={200}
          placeholder="Ví dụ: Phòng Nhân sự · hr@fpt.com"
          onChange={(e) => setContact(e.target.value)}
        />
      </Field>
      <Field
        id={`kb-cat-dept-${row.id}`}
        label="Mã phòng ban"
        hint={canSetDepartment
          ? "Tiếng Anh, chữ thường (ví dụ: human-resources). Để trống nếu không dùng."
          : "Chỉ quản trị nền tảng (kb.config) đổi phòng ban sở hữu."}
      >
        <TextInput
          id={`kb-cat-dept-${row.id}`}
          disabled={!canSetDepartment}
          value={dept}
          maxLength={80}
          onChange={(e) => setDept(e.target.value)}
        />
      </Field>
      {error && <p className="max-w-xs text-xs text-status-err">{error}</p>}
      <Button
        variant="ghost"
        className="self-start px-2 py-1 text-xs"
        disabled={patch.isPending || !dirty}
        onClick={save}
        aria-label={`Lưu đầu mối danh mục ${row.label}`}
      >
        {patch.isPending ? "Đang lưu…" : "Lưu đầu mối"}
      </Button>
    </div>
  );
}

export function CategoryRowActions({ row }: { row: KbCategoryWithOwner }) {
  const qc = useQueryClient();
  const [error, setError] = useState("");

  const patch = useMutation({
    mutationFn: (body: { status?: string; label?: string }) => kbApi.patchCategory(row.id, body),
    onMutate: () => setError(""),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["kb", "categories"] }),
    onError: (err) => setError(faqErrorMessage(err, "Không cập nhật được danh mục.")),
  });

  if (row.shared) {
    return (
      <div className="text-xs text-muted">
        <p>Dùng chung — chỉ đọc.</p>
        <p>Thêm danh mục cùng slug “{row.slug}” ở biểu mẫu trên để có bản riêng của đơn vị.</p>
      </div>
    );
  }

  return (
    <div className="flex flex-col gap-1">
      <Button
        variant="ghost"
        className="self-start px-2 py-1 text-xs"
        disabled={patch.isPending}
        onClick={() => patch.mutate({ status: row.status === "active" ? "archived" : "active" })}
        aria-label={`${row.status === "active" ? "Lưu trữ" : "Dùng lại"} danh mục ${row.label}`}
      >
        {row.status === "active" ? "Lưu trữ" : "Dùng lại"}
      </Button>
      {error && <p className="max-w-xs text-xs text-status-err">{error}</p>}
    </div>
  );
}
