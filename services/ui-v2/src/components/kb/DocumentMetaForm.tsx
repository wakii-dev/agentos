/**
 * Sửa 3 thuộc tính quản trị của một văn bản (spec kb-feedback-wave):
 *  - **danh mục nghiệp vụ** (R-12) — FAQ kế thừa danh mục này từ văn bản nguồn;
 *  - **cho tải về** (R-5 / #4) — mặc định tắt: người dùng thường chỉ XEM trực tiếp;
 *  - **link bản gốc ngoài** (AD-2) — chỗ gắn URL QMS khi có, backend buộc `http(s)://`.
 *
 * Gửi đúng những field người dùng đổi, dùng `clear_*` cho "bỏ giá trị" — JSON không
 * phân biệt "không gửi" với "set null", nên không có cờ đó thì không bỏ được danh
 * mục/link đã gán (handoff stage-1-E §2.3).
 */
import { useEffect, useId, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { kbApi } from "@/lib/kbApi";
import { faqErrorMessage } from "@/lib/kbFaqApi";
import type { KbDocument } from "@/lib/kbTypes";
import type { KbCategory, KbDocumentPatch } from "@/lib/kbDocTypes";
import { Button, ErrorNote, Field, TextInput } from "@/components/ui";

export function DocumentMetaForm({
  doc, categories,
}: { doc: KbDocument; categories: KbCategory[] }) {
  const qc = useQueryClient();
  const ids = useId();
  const [categoryId, setCategoryId] = useState(doc.category_id ? String(doc.category_id) : "");
  const [allowDownload, setAllowDownload] = useState(!!doc.allow_download);
  const [externalUrl, setExternalUrl] = useState(doc.external_url ?? "");
  const [error, setError] = useState("");
  const [saved, setSaved] = useState(false);

  // Đổi sang văn bản khác (panel dùng lại) ⇒ nạp lại giá trị của văn bản đó.
  useEffect(() => {
    setCategoryId(doc.category_id ? String(doc.category_id) : "");
    setAllowDownload(!!doc.allow_download);
    setExternalUrl(doc.external_url ?? "");
    setSaved(false);
    setError("");
  }, [doc.id, doc.category_id, doc.allow_download, doc.external_url]);

  const save = useMutation({
    mutationFn: () => {
      const body: KbDocumentPatch = { allow_download: allowDownload };
      if (categoryId) body.category_id = Number(categoryId);
      else if (doc.category_id) body.clear_category = true;
      const url = externalUrl.trim();
      if (url) body.external_url = url;
      else if (doc.external_url) body.clear_external_url = true;
      return kbApi.patchDocument(doc.id, body);
    },
    onMutate: () => {
      setError("");
      setSaved(false);
    },
    onSuccess: () => {
      setSaved(true);
      qc.invalidateQueries({ queryKey: ["kb", "documents"] });
      // Danh mục của FAQ kế thừa từ văn bản (AD-10) ⇒ màn FAQ phải tươi lại.
      qc.invalidateQueries({ queryKey: ["kb", "faq"] });
    },
    onError: (err) =>
      setError(faqErrorMessage(err, "Không lưu được thay đổi — vui lòng thử lại.")),
  });

  const submit = () => {
    const url = externalUrl.trim();
    // Chặn sớm cho đỡ một vòng 422: backend có CHECK `^https?://` ở cả tầng dữ liệu.
    if (url && !/^https?:\/\//i.test(url)) {
      setError("Link bản gốc phải bắt đầu bằng http:// hoặc https://");
      return;
    }
    save.mutate();
  };

  return (
    <form
      className="flex flex-col gap-4"
      onSubmit={(e) => {
        e.preventDefault();
        submit();
      }}
    >
      <Field
        id={`${ids}-category`}
        label="Danh mục nghiệp vụ"
        hint="Câu hỏi đáp sinh từ văn bản này kế thừa danh mục đang chọn."
      >
        <select
          id={`${ids}-category`}
          className="rounded-xl border border-line bg-card-2 px-3 py-2 text-sm text-ink focus:outline-none focus-visible:border-accent focus-visible:ring-2 focus-visible:ring-accent"
          value={categoryId}
          onChange={(e) => setCategoryId(e.target.value)}
        >
          <option value="">Chưa phân loại</option>
          {categories.map((c) => (
            <option key={c.id} value={c.id}>{c.label}</option>
          ))}
        </select>
      </Field>

      <div className="flex items-start gap-2">
        <input
          id={`${ids}-download`}
          type="checkbox"
          checked={allowDownload}
          onChange={(e) => setAllowDownload(e.target.checked)}
          className="mt-1 h-4 w-4 rounded border-line text-accent focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
        />
        <label htmlFor={`${ids}-download`} className="text-sm text-ink">
          Cho phép tải tệp gốc về
          <span className="block text-xs text-muted">
            Mặc định TẮT: nhân viên chỉ xem trực tiếp trong trình duyệt. Người có quyền
            quản trị kho (kb.admin) luôn tải được, không phụ thuộc cờ này.
          </span>
        </label>
      </div>

      <Field
        id={`${ids}-external`}
        label="Link bản gốc ngoài hệ thống"
        hint="Ví dụ link trên QMS. Phải là http:// hoặc https://; để trống nếu chưa có."
      >
        <TextInput
          id={`${ids}-external`}
          value={externalUrl}
          onChange={(e) => setExternalUrl(e.target.value)}
          placeholder="https://qms.example.com/van-ban/123"
        />
      </Field>

      {error && <ErrorNote message={error} />}
      {saved && !error && (
        <p className="text-sm text-status-ok" role="status">Đã lưu thay đổi.</p>
      )}

      <Button type="submit" className="self-start" disabled={save.isPending}>
        {save.isPending ? "Đang lưu…" : "Lưu thay đổi"}
      </Button>
    </form>
  );
}
