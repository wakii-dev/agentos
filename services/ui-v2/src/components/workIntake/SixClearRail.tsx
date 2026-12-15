/**
 * Cột phải bước 3 "Tiến độ 6 RÕ" (spec work-intake T-18; prototype `aside.rail` P:272-278, `roRail` P:444-446).
 * Pill số ô bắt buộc còn trống; 6 nhóm (xanh khi mọi ô bắt buộc của nhóm có chữ); nút "Tôi xác nhận phiếu 6 RÕ"
 * tắt khi còn ô bắt buộc trống HOẶC thẻ trùng chưa trả lời (R-15, cùng luật cổng submit BE); dòng "Còn thiếu".
 */
import type { SixRoField } from "@/lib/workIntakeTypes";
import { sixClearGroupOf, sixClearGroupShort, sixClearLabel, type SixClearGroup } from "@/components/workIntake/workIntakeCopy";
import { sixClearMissing } from "@/components/workIntake/workIntakeModel";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  aria: { id: "work.intake.six.rail-aria", defaultMessage: "Tiến độ phiếu 6 RÕ", description: "Nhãn a11y cột tiến độ (P:272)" },
  title: { id: "work.intake.six.rail-title", defaultMessage: "Tiến độ 6 RÕ", description: "Tiêu đề cột tiến độ (P:273)" },
  confirmed: { id: "work.intake.six.confirmed", defaultMessage: "Đã xác nhận", description: "Pill khi đã xác nhận (P:445)" },
  remaining: { id: "work.intake.six.remaining", defaultMessage: "Còn {n} mục cần điền", description: "Pill số ô bắt buộc còn trống (P:445)" },
  ready: { id: "work.intake.six.ready", defaultMessage: "Đủ để xác nhận", description: "Pill khi đủ (P:445)" },
  confirm: { id: "work.intake.six.confirm", defaultMessage: "Tôi xác nhận phiếu 6 RÕ", description: "Nút xác nhận phiếu (P:276)" },
  missing: { id: "work.intake.six.missing", defaultMessage: "Còn thiếu: {items}", description: "Dòng các mục còn thiếu (P:446); {items} = danh sách nhãn" },
  dupMissing: { id: "work.intake.six.missing-duplicate", defaultMessage: "Xác nhận việc trùng", description: "Mục còn thiếu khi thẻ trùng chưa trả lời (§Design thẻ trùng)" },
});

/** Tên nút gửi phiếu của bước 3 — một nguồn cho mọi câu nhắc tới nút này (vd chi tiết phiếu khi `need_info`, D36). */
export const sixClearConfirmLabel = (): string => t(MSG.confirm);

export function SixClearRail({ fields, dupPending, confirmed, busy, message, onConfirm }: {
  fields: readonly SixRoField[];
  dupPending: boolean;
  confirmed: boolean;
  busy: boolean;
  /** Câu sau khi bấm xác nhận (đã gửi / lỗi); `null` ⇒ dòng "Còn thiếu". */
  message: string | null;
  onConfirm: () => void;
}) {
  const miss = sixClearMissing(fields);
  const groups = [...new Set(fields.map((f) => sixClearGroupOf(f.field_id)))] as SixClearGroup[];
  const items = [...miss.map((f) => sixClearLabel(f.field_id)), ...(dupPending ? [t(MSG.dupMissing)] : [])];
  return (
    <aside className="wi-rail" aria-label={t(MSG.aria)}>
      <h3>{t(MSG.title)}</h3>
      <span className={`wi-pill${miss.length ? "" : " wi-ok"}`}>
        {confirmed ? t(MSG.confirmed) : miss.length ? t(MSG.remaining, { n: miss.length }) : t(MSG.ready)}
      </span>
      <ul className="wi-todo" style={{ marginTop: 12 }}>
        {groups.map((g) => {
          const done = fields.filter((f) => sixClearGroupOf(f.field_id) === g).every((f) => !f.required || f.value.trim());
          return <li key={g} className={done ? "wi-y" : ""}>{sixClearGroupShort(g)}</li>;
        })}
      </ul>
      <button
        type="button" className="wi-btn wi-pri" style={{ marginTop: 16, width: "100%" }}
        disabled={items.length > 0 || confirmed || busy} onClick={onConfirm}
      >{t(MSG.confirm)}</button>
      <p className="wi-note" role="status" style={{ marginTop: 10 }}>
        {message ?? (items.length ? t(MSG.missing, { items: items.join(", ") }) : "")}
      </p>
    </aside>
  );
}
