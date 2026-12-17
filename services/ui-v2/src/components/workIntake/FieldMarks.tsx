/**
 * Dấu mức độ của ô trong form Kể việc (feedback BU 17/12): `*` = bắt buộc (khớp các mục rail `needItems`, BE
 * `story.checklist`), **(Nên có)** = khuyến khích. Ô không bắt buộc không ghi gì thêm.
 */
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  req: { id: "work.intake.mark.required", defaultMessage: "bắt buộc", description: "Chữ cho trình đọc màn hình sau dấu * của ô bắt buộc" },
  rec: { id: "work.intake.mark.recommended", defaultMessage: "(Nên có)", description: "Dấu in đậm cạnh nhãn ô khuyến khích điền" },
  legend: { id: "work.intake.mark.legend", defaultMessage: "Mục có dấu * là bắt buộc.", description: "Chú thích dấu * ở đầu form Kể việc" },
});

/** Dấu `*` đỏ; trình đọc màn hình đọc "bắt buộc". */
export function ReqMark() {
  return (
    <>
      <span className="wi-req" aria-hidden="true">*</span>
      <span className="sr-only">{` (${t(MSG.req)})`}</span>
    </>
  );
}

/** **(Nên có)** cạnh nhãn ô khuyến khích. */
export function RecMark() {
  return <b className="wi-rec">{t(MSG.rec)}</b>;
}

/** Dòng chú thích dấu `*` ở đầu form. */
export function MarkLegend() {
  return (
    <p className="wi-note wi-mark-legend">{t(MSG.legend)}</p>
  );
}
