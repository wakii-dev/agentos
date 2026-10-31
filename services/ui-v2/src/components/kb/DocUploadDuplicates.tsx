/**
 * Kiểm trùng TRƯỚC khi tải lên (spec kb-doc-faq-lifecycle v2 R-31 / R-49, BR-11, Autonomous
 * Decision "SHA-256 ở trình duyệt"): `POST /kb/documents/duplicate-check` với danh mục + mã
 * văn bản + SHA-256 của tệp (Web Crypto) — tệp chưa được gửi. Server tìm trong phòng ban sở
 * hữu danh mục; khi tải lên server vẫn kiểm lại (`duplicate_warnings` ở trang chi tiết).
 *
 * Trùng ⇒ KHÔNG tự chặn hẳn (BR-11 chỉ cảnh báo): người tải chọn văn bản trùng làm "văn bản
 * thay thế" (chỉ đường tệp) hoặc tick "Vẫn tải lên như văn bản mới" rồi bấm Tải lên lần nữa.
 * Kiểm trùng lỗi ⇒ nói rõ và không tải (fail-loud), bấm lại để thử.
 */
import { useId, useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { kbLifecycleApi } from "@/lib/kbLifecycleApi";
import { faqErrorMessage } from "@/lib/kbFaqApi";
import type { KbDocumentDuplicateWarning } from "@/lib/kbDocTypes";
import { sha256Hex } from "@/lib/kbDocLabels";
import { docLifecycleLabel } from "@/lib/kbLabels";
import { ErrorNote } from "@/components/ui";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  checkError: { id: "kb.doc-upload-duplicates.check-error", defaultMessage: "Không kiểm trùng được — vui lòng bấm Tải lên lần nữa.", description: "Lỗi" },
  title: { id: "kb.doc-upload-duplicates.title", defaultMessage: "Trùng với văn bản đã có — chưa tải lên.", description: "Cảnh báo" },
  pick: { id: "kb.doc-upload-duplicates.pick", defaultMessage: "Chọn {code} làm văn bản cũ (bị thay)", description: "Nút" },
  ack: { id: "kb.doc-upload-duplicates.ack", defaultMessage: "Vẫn tải lên như văn bản mới", description: "Ô chọn" },
});

export interface DuplicateCheckInput {
  categoryId: string;
  docCode: string;
  file: File | null;
  /** Văn bản đã chọn làm "văn bản thay thế" — trùng với chính nó là điều mong đợi. */
  replacingId: string;
}

export function useDocDuplicateGate() {
  const [found, setFound] = useState<KbDocumentDuplicateWarning[] | null>(null);
  const [ack, setAck] = useState(false);
  const check = useMutation({
    mutationFn: async (input: DuplicateCheckInput) => {
      const sha256 = input.file ? await sha256Hex(input.file) : null;
      return kbLifecycleApi.duplicateCheck({
        category_id: Number(input.categoryId), doc_code: input.docCode.trim() || null, sha256,
      });
    },
  });

  /** `true` = được tải lên ngay; `false` = đang hiện cảnh báo trùng / lỗi kiểm trùng. */
  const passes = async (input: DuplicateCheckInput): Promise<boolean> => {
    if (found && ack) return true;
    try {
      const out = await check.mutateAsync(input);
      const dups = out.duplicates.filter((d) => String(d.document_id) !== input.replacingId);
      setFound(dups.length ? dups : null);
      setAck(false);
      return dups.length === 0;
    } catch {
      return false;
    }
  };

  const reset = () => {
    setFound(null);
    setAck(false);
    check.reset();
  };

  return {
    found, ack, setAck, passes, reset,
    checking: check.isPending,
    error: check.isError ? faqErrorMessage(check.error, t(MSG.checkError)) : "",
  };
}

export function DocDuplicateNotice({ found, ack, onAck, onReplace, error }: {
  found: KbDocumentDuplicateWarning[] | null;
  ack: boolean;
  onAck: (next: boolean) => void;
  /** Có ⇒ nút "Chọn … làm văn bản thay thế" (chỉ đường tệp: link không nhận `supersedes_id`). */
  onReplace?: (d: KbDocumentDuplicateWarning) => void;
  error: string;
}) {
  const ackId = useId();
  if (error) return <ErrorNote message={error} />;
  if (!found) return null;
  return (
    <div className="flex flex-col gap-2 rounded-xl bg-status-warn-bg px-3 py-2 text-xs text-status-warn"
      role="alert" data-testid="doc-upload-duplicates">
      <p className="font-semibold">{t(MSG.title)}</p>
      {found.map((d) => {
        const code = d.display_code || `#${d.document_id}`;
        return (
          <div key={d.document_id} className="flex flex-col gap-1">
            <p>{d.message_vi}</p>
            <p className="text-ink" data-i18n="user-content">
              {code} · {d.title}{d.doc_code ? ` · ${d.doc_code}` : ""} · {docLifecycleLabel(d.lifecycle_status).text}
            </p>
            {onReplace && d.suggest_replacement && (
              <button type="button" onClick={() => onReplace(d)}
                className="self-start rounded-lg px-1 font-semibold underline focus:outline-none focus-visible:ring-2 focus-visible:ring-accent">
                {t(MSG.pick, { code })}
              </button>
            )}
          </div>
        );
      })}
      <label htmlFor={ackId} className="flex items-center gap-2 text-ink">
        <input id={ackId} type="checkbox" checked={ack} onChange={(e) => onAck(e.target.checked)} />
        {t(MSG.ack)}
      </label>
    </div>
  );
}
