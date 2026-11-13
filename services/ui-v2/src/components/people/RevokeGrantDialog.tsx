/**
 * Xác nhận gỡ quyền làm việc ở một đơn vị (spec cross-tenant-staff R-4, D-5): hiệu lực ngay, lượt
 * chạy đang chờ người này ở đơn vị đó kết thúc với câu "đã bị gỡ quyền". Ghi chú (tuỳ chọn) đi kèm
 * tin FPT Chat gửi người bị gỡ. Trên `Modal` chung (focus-trap, Esc, aria-modal).
 */
import { useState } from "react";
import { Button } from "@/components/ui";
import { Modal } from "@/components/sessions/Modal";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  title: { id: "admin.people.revoke.title", defaultMessage: "Gỡ quyền làm việc ở {unit}?", description: "Tiêu đề hộp xác nhận gỡ; {unit} đơn vị" },
  body: { id: "admin.people.revoke.body", defaultMessage: "{person} sẽ không làm việc được ở {unit} nữa, có hiệu lực ngay. Quy trình đang chờ người này ở {unit} sẽ dừng với lý do \"đã bị gỡ quyền\".", description: "Nội dung hộp xác nhận gỡ; {person} người, {unit} đơn vị" },
  note: { id: "admin.people.revoke.note", defaultMessage: "Ghi chú gửi kèm (tuỳ chọn)", description: "Nhãn ô ghi chú khi gỡ" },
  noteHint: { id: "admin.people.revoke.note-hint", defaultMessage: "Gửi trong tin FPT Chat tới người bị gỡ. Không chèn liên kết.", description: "Gợi ý ô ghi chú khi gỡ" },
  cancel: { id: "admin.people.revoke.cancel", defaultMessage: "Huỷ", description: "Nút huỷ hộp xác nhận gỡ" },
  confirm: { id: "admin.people.revoke.confirm", defaultMessage: "Gỡ quyền", description: "Nút xác nhận gỡ" },
});

export function RevokeGrantDialog({ person, tenant, pending, onConfirm, onClose }: {
  person: string;
  tenant: string;
  pending: boolean;
  onConfirm: (note: string) => void;
  onClose: () => void;
}) {
  const [note, setNote] = useState("");
  return (
    <Modal open onClose={onClose} title={t(MSG.title, { unit: tenant })}
      footer={
        <>
          <Button type="button" variant="ghost" onClick={onClose}>{t(MSG.cancel)}</Button>
          <Button type="button" variant="danger" disabled={pending} onClick={() => onConfirm(note.trim())}>
            {t(MSG.confirm)}
          </Button>
        </>
      }>
      <p className="text-sm text-ink">{t(MSG.body, { person, unit: tenant })}</p>
      <div className="mt-4 flex flex-col gap-1.5">
        <label htmlFor="revoke-grant-note" className="text-sm font-medium text-ink">{t(MSG.note)}</label>
        <textarea id="revoke-grant-note" rows={3} maxLength={300} value={note}
          aria-describedby="revoke-grant-note-hint" onChange={(e) => setNote(e.target.value)}
          className="rounded-xl border border-line bg-card-2 px-3 py-2 text-sm text-ink placeholder:text-muted focus:outline-none focus-visible:border-accent focus-visible:ring-2 focus-visible:ring-accent" />
        <p id="revoke-grant-note-hint" className="text-xs text-muted">{t(MSG.noteHint)}</p>
      </div>
    </Modal>
  );
}
