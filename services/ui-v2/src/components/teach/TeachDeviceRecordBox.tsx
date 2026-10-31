/**
 * Hộp "Ghi trên Cowork" của một bước máy — tách khỏi `TeachDeviceStepCard` (ngân sách
 * 300 LOC, §6.2). Trình bày thuần: link/mã do `coworkRecordLink` dựng, đóng/mở do thẻ.
 * `copied` là phản hồi tạm của nút Copy, không phải dữ liệu bền (không thuộc reducer).
 */
import { useState } from "react";
import { Copy } from "lucide-react";
import { Button, Field, Spinner, TextInput } from "@/components/ui";
import { defineMessages, t, tNode } from "@/lib/i18n";

const MSG = defineMessages({
  region: { id: "teach.device-record-box.region", defaultMessage: "Hướng dẫn ghi trên Cowork", description: "Nhãn vùng hướng dẫn ghi bước máy trên Cowork" },
  hintForm: { id: "teach.device-record-box.hint-form", defaultMessage: "Mở app Cowork trên máy của bạn để ghi bước này: Cowork mở một tab mới, bạn làm như thường ngày (mở trang, đăng nhập, điền và gửi biểu mẫu, rồi giữ <b>Alt</b> và bấm vào ô kết quả — mã/thông báo trả về — để máy đọc lại) rồi bấm <b>Dừng</b>. Bản ghi tự gắn vào bước.", description: "Hướng dẫn ghi bước có gửi biểu mẫu; <b> in đậm phím/nút" },
  hintDownload: { id: "teach.device-record-box.hint-download", defaultMessage: "Mở app Cowork trên máy của bạn để ghi bước này: Cowork mở một tab mới, bạn làm như thường ngày (mở trang, đăng nhập, tải file) rồi bấm <b>Dừng</b>. Bản ghi tự gắn vào bước.", description: "Hướng dẫn ghi bước tải file; <b> in đậm nút" },
  open: { id: "teach.device-record-box.open", defaultMessage: "Mở Cowork để ghi", description: "Liên kết mở app Cowork để ghi" },
  codeLabel: { id: "teach.device-record-box.code-label", defaultMessage: "Hoặc dán mã này vào Cowork", description: "Nhãn ô mã ghi để dán tay vào Cowork" },
  copy: { id: "teach.device-record-box.copy", defaultMessage: "Copy mã", description: "Nút copy mã ghi" },
  copied: { id: "teach.device-record-box.copied", defaultMessage: "Đã copy", description: "Phản hồi sau khi copy mã" },
  waiting: { id: "teach.device-record-box.waiting", defaultMessage: "Đang chờ bản ghi từ Cowork…", description: "Spinner chờ bản ghi từ Cowork" },
});

export function TeachDeviceRecordBox({
  idBase, link, submitsForm,
}: { idBase: string; link: string; submitsForm: boolean }) {
  const [copied, setCopied] = useState(false);

  const copy = async () => {
    try {
      await navigator.clipboard?.writeText(link);
      setCopied(true);
    } catch {
      setCopied(false); // không có quyền clipboard: mã vẫn hiện nguyên văn để tự copy
    }
  };

  return (
    <div className="mt-3 flex flex-col gap-2 rounded-xl border border-accent/30 bg-card px-3 py-3" role="region" aria-label={t(MSG.region)}>
      <p className="text-sm leading-6 text-ink">
        {tNode(submitsForm ? MSG.hintForm : MSG.hintDownload, { b: (chunks) => <b>{chunks}</b> })}
      </p>
      {/* Scheme NGOÀI (`rai-cowork://`, app Cowork) — anchor thường, không phải điều hướng
          trong app (rules §3.7). Không mở được app ⇒ mã bên dưới để dán tay. */}
      <a className="text-sm font-semibold text-accent underline" href={link}>{t(MSG.open)}</a>
      <Field label={t(MSG.codeLabel)} id={`${idBase}-code`}>
        <TextInput id={`${idBase}-code`} readOnly value={link} onFocus={(e) => e.currentTarget.select()} />
      </Field>
      <div className="flex items-center gap-2">
        <Button variant="ghost" onClick={copy}><Copy className="h-4 w-4" aria-hidden="true" /> {t(MSG.copy)}</Button>
        {copied && <span className="text-xs text-status-ok" role="status">{t(MSG.copied)}</span>}
      </div>
      <Spinner label={t(MSG.waiting)} />
    </div>
  );
}
