/**
 * Ô nhập danh sách người nhận cảnh báo chất lượng AI (TD-2160, setting
 * `ai_quality_recipients`): tên đăng nhập SSO, thêm/bỏ từng người. Đây là danh sách
 * NHẬN THÔNG BÁO (cấu hình nghiệp vụ), không phải phân quyền (ADR-0097). Kiểm sớm ở đây;
 * server kiểm lại (sai ⇒ 422).
 */
import { useState } from "react";
import { Button, TextInput } from "@/components/ui";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  needName: { id: "kb.lifecycle-recipients-field.need-name", defaultMessage: "Nhập tên đăng nhập của người nhận.", description: "Lỗi" },
  invalidLong: { id: "kb.lifecycle-recipients-field.invalid-long", defaultMessage: "“{name}” không phải tên đăng nhập hợp lệ (chữ thường, số, dấu . _ - @; tối đa 100 ký tự).", description: "Lỗi" },
  dup: { id: "kb.lifecycle-recipients-field.dup", defaultMessage: "“{name}” đã có trong danh sách.", description: "Lỗi" },
  max: { id: "kb.lifecycle-recipients-field.max", defaultMessage: "Tối đa {n} người nhận.", description: "Lỗi" },
  invalid: { id: "kb.lifecycle-recipients-field.invalid", defaultMessage: "“{name}” không phải tên đăng nhập hợp lệ.", description: "Lỗi" },
  add: { id: "kb.lifecycle-recipients-field.add", defaultMessage: "Thêm người nhận", description: "Nút" },
  none: { id: "kb.lifecycle-recipients-field.none", defaultMessage: "Chưa có người nhận — cảnh báo chỉ hiện trên Portal.", description: "Rỗng" },
  list: { id: "kb.lifecycle-recipients-field.list", defaultMessage: "Người nhận cảnh báo chất lượng AI", description: "aria-label" },
  removeAria: { id: "kb.lifecycle-recipients-field.remove-aria", defaultMessage: "Bỏ người nhận {name}", description: "aria-label" },
});

export const MAX_RECIPIENTS = 50;
/** Khớp server (`_kb_lifecycle_admin_db._USERNAME_RE`), sau khi chuyển chữ thường. */
export const RECIPIENT_RE = /^[a-z0-9][a-z0-9._@-]{0,99}$/;

/** Lỗi của một tên sắp thêm vào `list` ("" = hợp lệ). */
export function recipientError(raw: string, list: string[]): string {
  const name = raw.trim().toLowerCase();
  if (!name) return t(MSG.needName);
  if (!RECIPIENT_RE.test(name)) {
    return t(MSG.invalidLong, { name: raw.trim() });
  }
  if (list.includes(name)) return t(MSG.dup, { name });
  if (list.length >= MAX_RECIPIENTS) return t(MSG.max, { n: MAX_RECIPIENTS });
  return "";
}

/** Lỗi của cả danh sách trước khi lưu ("" = hợp lệ; danh sách rỗng = xoá cấu hình). */
export function recipientsError(list: string[]): string {
  if (list.length > MAX_RECIPIENTS) return t(MSG.max, { n: MAX_RECIPIENTS });
  const bad = list.find((n) => !RECIPIENT_RE.test(n));
  return bad ? t(MSG.invalid, { name: bad }) : "";
}

export function LifecycleRecipientsField({
  id, value, onChange,
}: { id: string; value: string[]; onChange: (next: string[]) => void }) {
  const [draft, setDraft] = useState("");
  const [error, setError] = useState("");

  const add = () => {
    const msg = recipientError(draft, value);
    if (msg) { setError(msg); return; }
    onChange([...value, draft.trim().toLowerCase()]);
    setDraft("");
    setError("");
  };

  return (
    <div className="flex flex-col gap-2">
      <div className="flex gap-2">
        <TextInput
          id={id} value={draft} placeholder="vd: nguyen.van.a"
          onChange={(e) => { setDraft(e.target.value); setError(""); }}
          onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); add(); } }}
        />
        <Button type="button" variant="ghost" onClick={add}>{t(MSG.add)}</Button>
      </div>
      {error && <p className="text-sm text-status-err" role="alert">{error}</p>}
      {value.length === 0 ? (
        <p className="text-xs text-muted">{t(MSG.none)}</p>
      ) : (
        <ul className="flex flex-wrap gap-2" aria-label={t(MSG.list)}>
          {value.map((name) => (
            <li key={name} className="inline-flex items-center gap-1 rounded-full border border-line bg-card-2 px-3 py-1 text-xs text-ink">
              {name}
              <button
                type="button" className="text-muted hover:text-status-err focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
                aria-label={t(MSG.removeAria, { name })} onClick={() => onChange(value.filter((n) => n !== name))}
              >
                ×
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
