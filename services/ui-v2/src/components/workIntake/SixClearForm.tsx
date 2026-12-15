/**
 * Bước 3 "Phiếu 6 RÕ" (spec work-intake T-18; prototype `#v-ro`, P:267-280, `roForm` P:441-442). Phiếu là của
 * server (D8: BE `six_ro.project`); form vẽ 15 ô theo đúng thứ tự server, tag 6 trạng thái, dấu * theo
 * `required` của server, số dòng textarea theo P:442. Ô sửa tay ⇒ `EDIT_SIX_CLEAR` (hook lưu `PUT /six-clear`).
 * Mở bước ⇒ lưu + đọc lại phiếu (phiếu chiếu lại theo câu trả lời mới nhất). Xác nhận ⇒ `POST /submit`, câu
 * "Đã gửi phiếu <mã> cho team AI." rồi sang trang chi tiết (bảng lệch #4, #7, OQ-15).
 * R-12 cổng (2): chưa xác nhận che dữ liệu ⇒ bấm xác nhận mở hộp "đã che dữ liệu khách hàng" (`ConfirmDialog`,
 * portal ngoài `.wi-root`); chỉ khi người gửi đồng ý mới đặt `pii_attested` rồi gửi. Prototype không có hộp này
 * (lệch chờ dòng bảng lệch); ảnh mặc định không đổi. Đã xác nhận rồi mà server nói chưa (D31: thêm tệp xoá xác
 * nhận) ⇒ hộp hiện lại khi gửi.
 */
import { useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { ConfirmDialog } from "@/components/sessions/ConfirmDialog";
import { SixClearRail } from "@/components/workIntake/SixClearRail";
import type { WorkIntakeDraft } from "@/components/workIntake/useWorkIntakeDraft";
import { sixClearGroupOf, sixClearGroupTitle, sixClearLabel, sixClearTag, type SixClearGroup } from "@/components/workIntake/workIntakeCopy";
import { duplicateAckPending } from "@/components/workIntake/workIntakeModel";
import { displayedSixRo } from "@/components/workIntake/workIntakeReducer";
import { defineMessages, t } from "@/lib/i18n";
import type { SixRoField } from "@/lib/workIntakeTypes";

const MSG = defineMessages({
  h1: { id: "work.intake.six.title", defaultMessage: "Phiếu 6 RÕ của anh/chị", description: "Tiêu đề bước 3 (P:268)" },
  lead: { id: "work.intake.six.lead", defaultMessage: "Anh/chị tự điền và chịu trách nhiệm về phiếu này. Những gì đã kể ở hai bước trước được điền sẵn để không phải gõ lại; mục nào cũng sửa được. Phiếu chỉ chuyển cho team AI sau khi anh/chị xác nhận.", description: "Câu dẫn bước 3 (P:269; câu cuối đổi theo OQ-30: team AI là cổng duyệt duy nhất)" },
  attestTitle: { id: "work.intake.six.attest.title", defaultMessage: "Xác nhận đã che dữ liệu khách hàng", description: "Tiêu đề hộp xác nhận che dữ liệu trước khi gửi phiếu (R-12)" },
  attestBody: { id: "work.intake.six.attest.body", defaultMessage: "Oshin số chỉ che được thông tin cá nhân trong chữ anh/chị gõ, không che được trong file mẫu. Anh/chị xác nhận các file đã gửi không còn dữ liệu khách hàng (tên, số điện thoại, số tài khoản…) hoặc đã che hết.", description: "Nội dung hộp xác nhận che dữ liệu (R-12)" },
  attestOk: { id: "work.intake.six.attest.ok", defaultMessage: "Tôi xác nhận đã che dữ liệu khách hàng", description: "Nút đồng ý trong hộp xác nhận che dữ liệu (R-12)" },
  sent: { id: "work.intake.six.sent", defaultMessage: "Đã gửi phiếu {code} cho team AI.", description: "Câu sau khi xác nhận (P:448 theo OQ-16); {code} = mã phiếu OS-xxxx" },
});

/** Số dòng textarea (P:442): ⌈độ dài/72⌉ + số dòng xuống, trong [1, 18]. */
export const sixClearRows = (value: string): number =>
  Math.min(18, Math.max(1, Math.ceil(value.length / 72) + (value.match(/\n/g) ?? []).length));

/** Chờ trước khi sang trang chi tiết để câu "Đã gửi phiếu …" kịp hiện. */
const SENT_DELAY_MS = 1500;

function Field({ f, onEdit }: { f: SixRoField; onEdit: (value: string) => void }) {
  const tag = sixClearTag(f.state);
  const id = `wi-ro-${f.field_id.replace(".", "-")}`;
  return (
    <div className="wi-rof-f">
      <label htmlFor={id}>
        {sixClearLabel(f.field_id)}
        {f.required ? <> <span className="wi-req" style={{ color: "var(--color-paper-accent)" }}>*</span></> : null}
        <span className={`wi-tag${tag.variant ? ` wi-${tag.variant}` : ""}`}>{tag.label}</span>
      </label>
      <textarea id={id} rows={sixClearRows(f.value)} value={f.value} onChange={(e) => onEdit(e.target.value)} />
    </div>
  );
}

export function SixClearForm({ draft }: { draft: WorkIntakeDraft }) {
  const navigate = useNavigate();
  const { state, dispatch } = draft;
  const [message, setMessage] = useState<string | null>(null);
  const [confirmed, setConfirmed] = useState(false);
  const [attesting, setAttesting] = useState(false);
  const refreshed = useRef(false);
  const leave = useRef<number | null>(null);
  useEffect(() => () => { if (leave.current !== null) window.clearTimeout(leave.current); }, []);
  useEffect(() => {
    if (refreshed.current) return;
    refreshed.current = true;
    void draft.refresh();
  }, [draft]);
  const six = displayedSixRo(state);
  const fields = six?.fields ?? [];
  const groups = [...new Set(fields.map((f) => sixClearGroupOf(f.field_id)))] as SixClearGroup[];
  const send = async () => {
    const intake = await draft.submit();
    // Server nói chưa xác nhận che dữ liệu (D31: tệp mới xoá xác nhận cũ) ⇒ hỏi lại hộp xác nhận.
    if (intake === "attest") { setAttesting(true); return; }
    if (!intake) return;
    setConfirmed(true);
    setMessage(t(MSG.sent, { code: intake.code ?? "" }));
    leave.current = window.setTimeout(() => navigate(`/work-intake/${encodeURIComponent(intake.intake_id)}`), SENT_DELAY_MS);
  };
  const confirm = () => {
    if (state.story.pii_attested) void send();
    else setAttesting(true);
  };
  return (
    <div className="wi-view" id="wi-v-ro">
      <h1>{t(MSG.h1)}</h1>
      <p className="wi-lead">{t(MSG.lead)}</p>
      <div className="wi-main">
        <form noValidate onSubmit={(e) => e.preventDefault()}>
          {groups.map((g) => (
            <div key={g} className="wi-rog">
              <h3>{sixClearGroupTitle(g)}</h3>
              {fields.filter((f) => sixClearGroupOf(f.field_id) === g).map((f) => (
                <Field key={f.field_id} f={f} onEdit={(value) => dispatch({ type: "EDIT_SIX_CLEAR", field: f.field_id, value })} />
              ))}
            </div>
          ))}
        </form>
        <SixClearRail
          fields={fields} dupPending={duplicateAckPending(state.duplicateCheck, state.duplicateAck)} confirmed={confirmed}
          busy={draft.busy} message={message ?? draft.actionError ?? state.saveError} onConfirm={confirm}
        />
      </div>
      <ConfirmDialog
        open={attesting} title={t(MSG.attestTitle)} confirmLabel={t(MSG.attestOk)} onClose={() => setAttesting(false)}
        onConfirm={() => { dispatch({ type: "PATCH_STORY", patch: { pii_attested: true } }); void send(); }}
      >
        {t(MSG.attestBody)}
      </ConfirmDialog>
    </div>
  );
}
