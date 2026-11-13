/**
 * "Gửi tóm tắt qua FPT Chat cho ai?" ở bảng kích hoạt (spec `teach-recorded-workflow-e2e`
 * R-15 · D-12).
 *
 * Người nhận mặc định = chính người dạy / chủ lượt chạy (server tự ghi, không cần chọn).
 * Thêm người khác = ghi ra ngoài mức L3 ⇒ quy trình cần một bước duyệt trước bước gửi tin,
 * nếu không lần chạy sẽ dừng ở cổng duyệt (`approval_required`) — nói thẳng ở đây, không
 * để người dùng phát hiện lúc chạy.
 *
 * Trình bày thuần: danh sách ở `teachReducer.state.form.notifyExtras` (writer duy nhất);
 * ô nhập email mới là form không điều khiển (chỉ đọc lúc bấm "Thêm").
 */
import { type FormEvent } from "react";
import { MessageSquare, X } from "lucide-react";
import { Button, Field, TextInput } from "@/components/ui";
import { isEmail, normaliseEmails } from "@/lib/notifyRecipientsApi";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  saveNote: { id: "teach.notify-recipients.save-note", defaultMessage: "Người nhận thêm được lưu vào bản nháp và ghi vào quy trình lúc kích hoạt (có ghi nhật ký).", description: "Câu cuối lời nhắc L3 khi dạy: người nhận lưu ở đâu" },
  legend: { id: "teach.notify-recipients.legend", defaultMessage: "Gửi tóm tắt qua FPT Chat", description: "Tiêu đề nhóm người nhận tóm tắt qua FPT Chat" },
  default: { id: "teach.notify-recipients.default", defaultMessage: "Mặc định gửi cho chính bạn sau mỗi lượt chạy (tóm tắt + link xem kết quả, không đính kèm file dữ liệu).", description: "Giải thích người nhận mặc định" },
  extras: { id: "teach.notify-recipients.extras", defaultMessage: "Người nhận thêm", description: "Nhãn danh sách người nhận thêm" },
  remove: { id: "teach.notify-recipients.remove", defaultMessage: "Bỏ {email}", description: "Nút bỏ một người nhận; {email} = địa chỉ" },
  addLabel: { id: "teach.notify-recipients.add-label", defaultMessage: "Thêm người nhận (email công ty)", description: "Nhãn ô thêm người nhận" },
  add: { id: "teach.notify-recipients.add", defaultMessage: "Thêm", description: "Nút thêm người nhận" },
  l3: { id: "teach.notify-recipients.l3", defaultMessage: "Gửi cho người khác bạn là thao tác ghi ra ngoài (mức L3): quy trình cần một bước duyệt trước bước gửi tin, nếu không lần chạy sẽ dừng chờ duyệt. {note}", description: "Cảnh báo L3 khi có người nhận thêm; {note} = câu nơi lưu" },
});

export function TeachNotifyRecipients({
  extras, onChange, idBase = "teach-notify", saveNote = t(MSG.saveNote),
}: {
  extras: string[];
  onChange: (next: string[]) => void;
  /** Tiền tố id ô nhập (nhiều bước notify trên một trang ⇒ id khác nhau). */
  idBase?: string;
  /** Câu cuối của lời nhắc L3: lưu ở đâu (mặc định: lúc dạy). */
  saveNote?: string;
}) {
  const add = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const form = event.currentTarget;
    const value = String(new FormData(form).get("email") ?? "");
    if (!isEmail(value)) return;
    onChange(normaliseEmails([...extras, value]));
    form.reset();
  };

  return (
    <fieldset className="flex flex-col gap-2">
      <legend className="flex items-center gap-1.5 text-sm font-medium text-ink">
        <MessageSquare className="h-4 w-4 text-accent" aria-hidden="true" /> {t(MSG.legend)}
      </legend>
      <p className="text-xs leading-5 text-muted">
        {t(MSG.default)}
      </p>
      {extras.length > 0 && (
        <ul className="flex flex-wrap gap-2" aria-label={t(MSG.extras)}>
          {extras.map((email) => (
            <li key={email} className="flex items-center gap-1 rounded-full border border-line bg-card-2 px-3 py-1 text-xs text-ink">
              {email}
              <button type="button" aria-label={t(MSG.remove, { email })} onClick={() => onChange(extras.filter((item) => item !== email))}
                className="grid h-5 w-5 place-items-center rounded-full text-muted hover:text-ink focus:outline-none focus-visible:ring-2 focus-visible:ring-accent">
                <X className="h-3 w-3" aria-hidden="true" />
              </button>
            </li>
          ))}
        </ul>
      )}
      <form className="flex items-end gap-2" onSubmit={add}>
        <Field label={t(MSG.addLabel)} id={`${idBase}-email`}>
          <TextInput id={`${idBase}-email`} name="email" type="email" placeholder="ten.nguoi@congty.vn" />
        </Field>
        <Button type="submit" variant="ghost">{t(MSG.add)}</Button>
      </form>
      {extras.length > 0 && (
        <p className="rounded-xl border border-status-warn/30 bg-status-warn-bg px-3 py-2 text-xs leading-5 text-ink" role="note" data-testid="teach-notify-l3">
          {t(MSG.l3, { note: saveNote })}
        </p>
      )}
    </fieldset>
  );
}
