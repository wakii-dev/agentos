/**
 * Hai hộp thoại của duyệt OCR theo vòng đời (spec kb-doc-faq-lifecycle UC3/UC4, R-12):
 *
 *  - **Sửa chữ OCR** — Markdown cả văn bản, `PATCH …/ocr-text`; văn bản xử lý lại trên
 *    cùng hàng và vẫn ở Chờ duyệt OCR. Chữ ban đầu = chữ OCR GỐC (`GET …/ocr-text`,
 *    `readOcrText`, có ghi audit) và `row_version` gửi lại là của CHÍNH lần đọc đó. Chữ còn
 *    ô che «…» (`redaction_placeholders > 0`) ⇒ cảnh báo trước; lưu nguyên ⇒ server trả
 *    422 `OCR_TEXT_REDACTED`, không ghi gì — màn nói rõ phải thay các ô che bằng chữ thật.
 *  - **Từ chối OCR** — trạng thái CUỐI, nên hỏi lại; ghi chú tuỳ chọn (mockup Q6).
 */
import { useEffect, useId, useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { kbApi } from "@/lib/kbApi";
import { faqErrorCode, faqErrorMessage } from "@/lib/kbFaqApi";
import { kbLifecycleApi } from "@/lib/kbLifecycleApi";
import { Button, ErrorNote, Spinner } from "@/components/ui";
import { Modal } from "@/components/sessions/Modal";
import { DOC_TEXTAREA_CLS, REASON_MAX, docWriteError } from "@/components/kb/DocLifecycleShared";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  redacted: { id: "kb.doc-lifecycle-ocr-dialogs.redacted", defaultMessage: "Chữ còn ô che thông tin «…» — thay mọi ô che bằng chữ thật trong văn bản gốc rồi lưu lại. Chưa có gì được ghi.", description: "Lỗi chữ còn ô che" },
  editError: { id: "kb.doc-lifecycle-ocr-dialogs.edit-error", defaultMessage: "Không lưu được chữ OCR — vui lòng thử lại.", description: "Lỗi" },
  editTitle: { id: "kb.doc-lifecycle-ocr-dialogs.edit-title", defaultMessage: "Sửa chữ OCR: {title}", description: "Tiêu đề" },
  cancel: { id: "kb.doc-lifecycle-ocr-dialogs.cancel", defaultMessage: "Huỷ", description: "Nút" },
  saving: { id: "kb.doc-lifecycle-ocr-dialogs.saving", defaultMessage: "Đang lưu và xử lý lại…", description: "Đang lưu" },
  save: { id: "kb.doc-lifecycle-ocr-dialogs.save", defaultMessage: "Lưu chữ OCR", description: "Nút" },
  editNote: { id: "kb.doc-lifecycle-ocr-dialogs.edit-note", defaultMessage: "Lưu xong, văn bản được xử lý lại với chữ mới và vẫn chờ duyệt OCR.", description: "Ghi chú" },
  origChars: { id: "kb.doc-lifecycle-ocr-dialogs.orig-chars", defaultMessage: " Chữ OCR gốc: {n} ký tự.", description: "Hậu tố (giữ dấu cách đầu)" },
  loadingOrig: { id: "kb.doc-lifecycle-ocr-dialogs.loading-orig", defaultMessage: "Đang tải chữ OCR gốc…", description: "Spinner" },
  origError: { id: "kb.doc-lifecycle-ocr-dialogs.orig-error", defaultMessage: "Không tải được chữ OCR gốc — chưa sửa được.", description: "Lỗi" },
  placeholders: { id: "kb.doc-lifecycle-ocr-dialogs.placeholders", defaultMessage: "Chữ này còn {n} ô che thông tin «…». Lưu nguyên sẽ bị từ chối — thay từng ô che bằng chữ thật trong văn bản gốc trước khi lưu.", description: "Cảnh báo ô che" },
  content: { id: "kb.doc-lifecycle-ocr-dialogs.content", defaultMessage: "Nội dung (Markdown)", description: "Nhãn" },
  rejectError: { id: "kb.doc-lifecycle-ocr-dialogs.reject-error", defaultMessage: "Không từ chối được — vui lòng thử lại.", description: "Lỗi" },
  rejectTitle: { id: "kb.doc-lifecycle-ocr-dialogs.reject-title", defaultMessage: "Từ chối duyệt OCR", description: "Tiêu đề" },
  sending: { id: "kb.doc-lifecycle-ocr-dialogs.sending", defaultMessage: "Đang gửi…", description: "Đang gửi" },
  reject: { id: "kb.doc-lifecycle-ocr-dialogs.reject", defaultMessage: "Từ chối OCR", description: "Nút" },
  rejectNote: { id: "kb.doc-lifecycle-ocr-dialogs.reject-note", defaultMessage: "“Từ chối duyệt OCR” là trạng thái cuối: văn bản không bao giờ được dùng để trả lời. Muốn dùng lại thì tải lên một văn bản mới.", description: "Ghi chú" },
  note: { id: "kb.doc-lifecycle-ocr-dialogs.note", defaultMessage: "Ghi chú (tuỳ chọn)", description: "Nhãn" },
});

interface OcrDialogBase {
  documentId: number;
  title: string;
  onClose: () => void;
  onChanged: () => void;
}

interface OcrDialogProps extends OcrDialogBase {
  rowVersion: number;
}

/** Câu khi lưu chữ còn ô che (422 `OCR_TEXT_REDACTED`) — server không ghi gì. */
/** Bản tiếng Việt gốc — để test so; màn hiện `t(MSG.redacted)`. */
// eslint-disable-next-line no-restricted-syntax -- test-only Vietnamese reference (undefined in the prod build, never rendered)
export const OCR_REDACTED_TEXT = MSG.redacted.defaultMessage as string;

function useWrite<T>(fn: () => Promise<T>, fallback: string, onChanged: () => void, onDone: () => void) {
  const [error, setError] = useState("");
  const m = useMutation({
    mutationFn: fn,
    onMutate: () => setError(""),
    onSuccess: () => {
      onChanged();
      onDone();
    },
    onError: (err) => {
      const out = docWriteError(err, fallback);
      setError(out.message);
      if (out.stale) onChanged();
    },
  });
  return { m, error };
}

export function DocLifecycleOcrTextDialog({ documentId, title, onClose, onChanged }: OcrDialogBase) {
  const textId = useId();
  const [text, setText] = useState<string | null>(null);
  const original = useQuery({
    queryKey: ["kb", "documents", documentId, "ocr-text"],
    queryFn: () => kbLifecycleApi.readOcrText(documentId),
    // Mỗi lần mở là một lần đọc có audit ⇒ không dùng lại bản cache cũ, không tự đọc lại.
    gcTime: 0, staleTime: Infinity, retry: false,
  });
  useEffect(() => {
    if (text == null && original.data) setText(original.data.text);
  }, [original.data, text]);

  const rowVersion = original.data?.row_version;
  const placeholders = original.data?.redaction_placeholders ?? 0;
  const { m, error } = useWrite(
    () => kbLifecycleApi.editOcrText(documentId, { text: (text ?? "").trim(), row_version: rowVersion ?? 0 }),
    t(MSG.editError), onChanged, onClose,
  );
  const redactedRefused = m.isError && faqErrorCode(m.error) === "OCR_TEXT_REDACTED";

  return (
    <Modal
      open
      size="lg"
      onClose={onClose}
      title={t(MSG.editTitle, { title })}
      footer={
        <>
          <Button variant="ghost" onClick={onClose}>{t(MSG.cancel)}</Button>
          <Button onClick={() => m.mutate()} disabled={m.isPending || rowVersion == null || !(text ?? "").trim()}>
            {m.isPending ? t(MSG.saving) : t(MSG.save)}
          </Button>
        </>
      }
    >
      <div className="flex flex-col gap-3 text-sm text-ink">
        <p className="text-xs text-muted">
          {t(MSG.editNote)}
          {original.data ? t(MSG.origChars, { n: original.data.chars }) : ""}
        </p>
        {original.isLoading && <Spinner label={t(MSG.loadingOrig)} />}
        {original.isError && (
          <ErrorNote message={faqErrorMessage(original.error, t(MSG.origError))} />
        )}
        {placeholders > 0 && (
          <p role="status" className="rounded-xl bg-status-warn-bg px-3 py-2 text-xs text-status-warn"
            data-testid="ocr-redaction-warning">
            {t(MSG.placeholders, { n: placeholders })}
          </p>
        )}
        {original.data && (
          <div>
            <label htmlFor={textId} className="text-xs font-medium text-ink">{t(MSG.content)}</label>
            <textarea
              id={textId} className={DOC_TEXTAREA_CLS} rows={16}
              value={text ?? ""} onChange={(e) => setText(e.target.value)}
            />
          </div>
        )}
        {error && <ErrorNote message={redactedRefused ? t(MSG.redacted) : error} />}
      </div>
    </Modal>
  );
}

export function DocLifecycleOcrRejectDialog({ documentId, title, rowVersion, onClose, onChanged }: OcrDialogProps) {
  const noteId = useId();
  const [note, setNote] = useState("");
  const { m, error } = useWrite(
    () => kbApi.reviewOcrDocument(documentId, "archived", {
      row_version: rowVersion, ...(note.trim() ? { note: note.trim() } : {}),
    }),
    t(MSG.rejectError), onChanged, onClose,
  );

  return (
    <Modal
      open
      onClose={onClose}
      title={t(MSG.rejectTitle)}
      footer={
        <>
          <Button variant="ghost" onClick={onClose}>{t(MSG.cancel)}</Button>
          <Button variant="danger" onClick={() => m.mutate()} disabled={m.isPending}>
            {m.isPending ? t(MSG.sending) : t(MSG.reject)}
          </Button>
        </>
      }
    >
      <div className="flex flex-col gap-3 text-sm text-ink">
        <p className="font-semibold">{title}</p>
        <p className="text-xs text-muted">
          {t(MSG.rejectNote)}
        </p>
        <div>
          <label htmlFor={noteId} className="text-xs font-medium text-ink">{t(MSG.note)}</label>
          <textarea
            id={noteId} className={DOC_TEXTAREA_CLS} rows={3} value={note}
            maxLength={REASON_MAX} onChange={(e) => setNote(e.target.value)}
          />
        </div>
        {error && <ErrorNote message={error} />}
      </div>
    </Modal>
  );
}
