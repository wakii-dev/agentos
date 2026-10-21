/**
 * Hộp "Ghi trên Cowork" của một bước máy — tách khỏi `TeachDeviceStepCard` (ngân sách
 * 300 LOC, §6.2). Trình bày thuần: link/mã do `coworkRecordLink` dựng, đóng/mở do thẻ.
 * `copied` là phản hồi tạm của nút Copy, không phải dữ liệu bền (không thuộc reducer).
 */
import { useState } from "react";
import { Copy } from "lucide-react";
import { Button, Field, Spinner, TextInput } from "@/components/ui";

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
    <div className="mt-3 flex flex-col gap-2 rounded-xl border border-accent/30 bg-card px-3 py-3" role="region" aria-label="Hướng dẫn ghi trên Cowork">
      <p className="text-sm leading-6 text-ink">
        Mở app Cowork trên máy của bạn để ghi bước này: Cowork mở một tab mới, bạn làm như thường ngày
        {submitsForm
          ? <> (mở trang, đăng nhập, điền và gửi biểu mẫu, rồi giữ <b>Alt</b> và bấm vào ô kết quả — mã/thông báo trả về — để máy đọc lại)</>
          : " (mở trang, đăng nhập, tải file)"}{" "}
        rồi bấm <b>Dừng</b>. Bản ghi tự gắn vào bước.
      </p>
      {/* Scheme NGOÀI (`rai-cowork://`, app Cowork) — anchor thường, không phải điều hướng
          trong app (rules §3.7). Không mở được app ⇒ mã bên dưới để dán tay. */}
      <a className="text-sm font-semibold text-accent underline" href={link}>Mở Cowork để ghi</a>
      <Field label="Hoặc dán mã này vào Cowork" id={`${idBase}-code`}>
        <TextInput id={`${idBase}-code`} readOnly value={link} onFocus={(e) => e.currentTarget.select()} />
      </Field>
      <div className="flex items-center gap-2">
        <Button variant="ghost" onClick={copy}><Copy className="h-4 w-4" aria-hidden="true" /> Copy mã</Button>
        {copied && <span className="text-xs text-status-ok" role="status">Đã copy</span>}
      </div>
      <Spinner label="Đang chờ bản ghi từ Cowork…" />
    </div>
  );
}
