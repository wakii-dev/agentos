/**
 * Sửa 4 thuộc tính quản trị của một văn bản (spec kb-feedback-wave, #2737):
 *  - **danh mục nghiệp vụ** (R-12) — FAQ kế thừa danh mục này từ văn bản nguồn;
 *  - **cho tải về** (R-5 / #4) — mặc định tắt: người dùng thường chỉ XEM trực tiếp;
 *  - **link bản gốc ngoài** (AD-2) — chỗ gắn URL QMS khi có, backend buộc `http(s)://`;
 *  - **Quyền xem** (#2737 R-8) — chọn nhóm / vai trò từ danh bạ; chỉ gửi khi KHÁC giá trị
 *    ban đầu (so không phụ thuộc thứ tự), 422 `fields.audience` hiện ngay dưới khối này.
 *    #2751: văn bản chưa có dòng quyền xem nào (`[]` ⇒ không ai đọc được) hiện đúng là
 *    "Chưa ai được xem" và CHẶN lưu tới khi người dùng chọn — không tự đổi thành "Tất cả".
 *
 * Gửi đúng những field người dùng đổi, dùng `clear_*` cho "bỏ giá trị" — JSON không
 * phân biệt "không gửi" với "set null", nên không có cờ đó thì không bỏ được danh
 * mục/link đã gán (handoff stage-1-E §2.3).
 */
import { useEffect, useId, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { kbApi } from "@/lib/kbApi";
import { audienceFieldError } from "@/lib/kbAudienceApi";
import { faqErrorMessage } from "@/lib/kbFaqApi";
import type { KbAudienceEntry, KbDocument } from "@/lib/kbTypes";
import type { KbCategory, KbDocumentPatch } from "@/lib/kbDocTypes";
import { Button, ErrorNote, Field, TextInput } from "@/components/ui";
import { AudienceEditor, audienceMode } from "@/components/kb/AudienceEditor";
import { DLM } from "@/lib/kbDocLabels.messages";
import { defineMessages, t } from "@/lib/i18n";

/** Dạng chuẩn để so hai quyền xem: rỗng ⇒ "none"; có `all` ⇒ "all"; còn lại sắp theo kind:value. */
function audienceSig(rows: KbAudienceEntry[]): string {
  const mode = audienceMode(rows);
  if (mode !== "limited") return mode;
  return rows.map((r) => `${r.kind}:${r.value ?? ""}`).sort().join("|");
}

const MSG = defineMessages({
  saveError: { id: "kb.document-meta-form.save-error", defaultMessage: "Không lưu được thay đổi — vui lòng thử lại.", description: "Lỗi" },
  urlFormat: { id: "kb.document-meta-form.url-format", defaultMessage: "Link bản gốc phải bắt đầu bằng http:// hoặc https://", description: "Lỗi" },
  category: { id: "kb.document-meta-form.category", defaultMessage: "Danh mục nghiệp vụ", description: "Nhãn" },
  categoryHint: { id: "kb.document-meta-form.category-hint", defaultMessage: "Câu hỏi đáp sinh từ văn bản này kế thừa danh mục đang chọn.", description: "Gợi ý" },
  noCategory: { id: "kb.document-meta-form.no-category", defaultMessage: "Chưa phân loại", description: "Lựa chọn" },
  allowDownload: { id: "kb.document-meta-form.allow-download", defaultMessage: "Cho phép tải tệp gốc về", description: "Nhãn" },
  downloadHint: { id: "kb.document-meta-form.download-hint", defaultMessage: "Mặc định TẮT: nhân viên chỉ xem trực tiếp trong trình duyệt. Người có quyền quản trị kho (kb.admin) luôn tải được, không phụ thuộc cờ này.", description: "Gợi ý" },
  external: { id: "kb.document-meta-form.external", defaultMessage: "Link bản gốc ngoài hệ thống", description: "Nhãn" },
  externalHint: { id: "kb.document-meta-form.external-hint", defaultMessage: "Ví dụ link trên QMS. Phải là http:// hoặc https://; để trống nếu chưa có.", description: "Gợi ý" },
  audienceIncomplete: { id: "kb.document-meta-form.audience-incomplete", defaultMessage: "Quyền xem còn dòng chưa chọn nhóm / vai trò — chọn trong danh bạ hoặc xóa dòng đó.", description: "Lỗi" },
  saved: { id: "kb.document-meta-form.saved", defaultMessage: "Đã lưu thay đổi.", description: "Thông báo" },
  saving: { id: "kb.document-meta-form.saving", defaultMessage: "Đang lưu…", description: "Đang lưu" },
  save: { id: "kb.document-meta-form.save", defaultMessage: "Lưu thay đổi", description: "Nút" },
});

export function DocumentMetaForm({
  doc, categories,
}: { doc: KbDocument; categories: KbCategory[] }) {
  const qc = useQueryClient();
  const ids = useId();
  const [categoryId, setCategoryId] = useState(doc.category_id ? String(doc.category_id) : "");
  const [allowDownload, setAllowDownload] = useState(!!doc.allow_download);
  const [externalUrl, setExternalUrl] = useState(doc.external_url ?? "");
  // Thiếu `audience` = không có dòng nào ⇒ không ai đọc được (cùng nghĩa với backend), không phải "Tất cả".
  const initialAudience = doc.audience ?? [];
  const initialSig = audienceSig(initialAudience);
  const [audience, setAudience] = useState<KbAudienceEntry[]>(initialAudience);
  const [audienceError, setAudienceError] = useState("");
  const [error, setError] = useState("");
  const [saved, setSaved] = useState(false);

  // Đổi sang văn bản khác (panel dùng lại) ⇒ nạp lại giá trị của văn bản đó.
  useEffect(() => {
    setCategoryId(doc.category_id ? String(doc.category_id) : "");
    setAllowDownload(!!doc.allow_download);
    setExternalUrl(doc.external_url ?? "");
    setAudience(doc.audience ?? []);
    setSaved(false);
    setError("");
    setAudienceError("");
    // `initialSig` thay `doc.audience` (mảng mới mỗi lần fetch) để không reset khi nội dung không đổi.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [doc.id, doc.category_id, doc.allow_download, doc.external_url, initialSig]);

  const save = useMutation({
    mutationFn: () => {
      const body: KbDocumentPatch = { allow_download: allowDownload };
      if (audienceSig(audience) !== initialSig) body.audience = audience;
      if (categoryId) body.category_id = Number(categoryId);
      else if (doc.category_id) body.clear_category = true;
      const url = externalUrl.trim();
      if (url) body.external_url = url;
      else if (doc.external_url) body.clear_external_url = true;
      return kbApi.patchDocument(doc.id, body);
    },
    onMutate: () => {
      setError("");
      setAudienceError("");
      setSaved(false);
    },
    onSuccess: () => {
      setSaved(true);
      qc.invalidateQueries({ queryKey: ["kb", "documents"] });
      // Sửa Quyền xem có thể làm cảnh báo `audience_unmatched` của văn bản này biến mất.
      qc.invalidateQueries({ queryKey: ["kb", "warnings"] });
      // Danh mục của FAQ kế thừa từ văn bản (AD-10) ⇒ màn FAQ phải tươi lại.
      qc.invalidateQueries({ queryKey: ["kb", "faq"] });
    },
    onError: (err) => {
      const audMsg = audienceFieldError(err);
      if (audMsg) setAudienceError(audMsg);
      else setError(faqErrorMessage(err, t(MSG.saveError)));
    },
  });

  const submit = () => {
    const url = externalUrl.trim();
    // Chặn sớm cho đỡ một vòng 422: backend có CHECK `^https?://` ở cả tầng dữ liệu.
    if (url && !/^https?:\/\//i.test(url)) {
      setError(t(MSG.urlFormat));
      return;
    }
    // Chưa có dòng quyền xem nào ⇒ người dùng phải chọn trước khi lưu (#2751), không gửi ngầm `[]`
    // hay tự đổi thành "Tất cả".
    if (audienceMode(audience) === "none") {
      setAudienceError(t(DLM.needAudience));
      return;
    }
    // Dòng giới hạn chưa chọn gì ⇒ server sẽ 422; chặn sớm cho đỡ một vòng.
    const incomplete = audienceMode(audience) === "limited" && audience.some((r) => !r.value);
    if (incomplete) {
      setAudienceError(t(MSG.audienceIncomplete));
      return;
    }
    setAudienceError("");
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
        label={t(MSG.category)}
        hint={t(MSG.categoryHint)}
      >
        <select
          id={`${ids}-category`}
          className="rounded-xl border border-line bg-card-2 px-3 py-2 text-sm text-ink focus:outline-none focus-visible:border-accent focus-visible:ring-2 focus-visible:ring-accent"
          value={categoryId}
          onChange={(e) => setCategoryId(e.target.value)}
        >
          <option value="">{t(MSG.noCategory)}</option>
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
          {t(MSG.allowDownload)}
          <span className="block text-xs text-muted">
            {t(MSG.downloadHint)}
          </span>
        </label>
      </div>

      <Field
        id={`${ids}-external`}
        label={t(MSG.external)}
        hint={t(MSG.externalHint)}
      >
        <TextInput
          id={`${ids}-external`}
          value={externalUrl}
          onChange={(e) => setExternalUrl(e.target.value)}
          placeholder="https://qms.example.com/van-ban/123"
        />
      </Field>

      <AudienceEditor value={audience} onChange={setAudience} />
      {audienceError && <ErrorNote message={audienceError} />}

      {error && <ErrorNote message={error} />}
      {saved && !error && (
        <p className="text-sm text-status-ok" role="status">{t(MSG.saved)}</p>
      )}

      <Button type="submit" className="self-start" disabled={save.isPending}>
        {save.isPending ? t(MSG.saving) : t(MSG.save)}
      </Button>
    </form>
  );
}
