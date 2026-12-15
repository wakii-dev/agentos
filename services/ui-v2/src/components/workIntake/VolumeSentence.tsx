/**
 * "Việc này tốn bao nhiêu công?" (spec work-intake T-16; prototype `.sent` + `#hrsline`, P:229-232, P:397).
 * Câu điền số lần × đơn vị × phút; dòng giờ/tháng theo công thức P:368 (ngày 26, tuần 4, tháng 1), làm tròn
 * như prototype, dấu thập phân theo ngôn ngữ (`INTL_TAG`). Ô trống ⇒ `null` (chưa điền).
 */
import { formatHours, hours } from "@/components/workIntake/workIntakeModel";
import { VOLUME_PERS, perLabel } from "@/components/workIntake/workIntakeCopy";
import { INTL_TAG, defineMessages, t, useLocale } from "@/lib/i18n";
import type { WorkIntakeStoryBody, WorkIntakeVolumePer } from "@/lib/workIntakeTypes";

const MSG = defineMessages({
  before: { id: "work.intake.volume.before", defaultMessage: "Tôi làm việc này", description: "Câu khối lượng, phần trước ô số lần (P:231)" },
  times: { id: "work.intake.volume.times", defaultMessage: "lần mỗi", description: "Câu khối lượng, giữa ô số lần và đơn vị (P:231)" },
  each: { id: "work.intake.volume.each", defaultMessage: ", mỗi lần mất khoảng", description: "Câu khối lượng, sau đơn vị (P:231)" },
  minutes: { id: "work.intake.volume.minutes", defaultMessage: "phút.", description: "Câu khối lượng, cuối câu (P:231)" },
  nAria: { id: "work.intake.volume.n-aria", defaultMessage: "Số lần", description: "Nhãn a11y ô số lần (P:231)" },
  perAria: { id: "work.intake.volume.per-aria", defaultMessage: "Đơn vị thời gian", description: "Nhãn a11y ô đơn vị (P:231)" },
  minAria: { id: "work.intake.volume.minutes-aria", defaultMessage: "Số phút mỗi lần", description: "Nhãn a11y ô số phút (P:231)" },
  hours: { id: "work.intake.volume.hours", defaultMessage: "≈ {hours} giờ mỗi tháng Oshin số có thể làm thay{per, select, day { (tính 26 ngày làm việc)} week { (tính 4 tuần)} other {}}.", description: "Dòng giờ mỗi tháng (P:397); {hours} = số giờ, {per} = day/week/month" },
});

const num = (value: string): number | null => (value.trim() === "" ? null : Number(value));

export function VolumeSentence({ volume, onChange }: {
  volume: WorkIntakeStoryBody["volume"];
  onChange: (volume: WorkIntakeStoryBody["volume"]) => void;
}) {
  const locale = useLocale();
  const per = volume.per ?? "month";
  return (
    <>
      <div className="wi-sent">
        {t(MSG.before)}{" "}
        <input
          type="number" min="0" id="wi-freq" aria-label={t(MSG.nAria)} value={volume.n ?? ""}
          onChange={(e) => onChange({ ...volume, n: num(e.target.value) })}
        />{" "}
        {t(MSG.times)}{" "}
        <select
          id="wi-unit" aria-label={t(MSG.perAria)} value={per}
          onChange={(e) => onChange({ ...volume, per: e.target.value as WorkIntakeVolumePer })}
        >
          {VOLUME_PERS.map((p) => <option key={p} value={p}>{perLabel(p)}</option>)}
        </select>
        {t(MSG.each)}{" "}
        <input
          type="number" min="0" id="wi-mins" aria-label={t(MSG.minAria)} value={volume.minutes ?? ""}
          onChange={(e) => onChange({ ...volume, minutes: num(e.target.value) })}
        />{" "}
        {t(MSG.minutes)}
      </div>
      <span className="wi-note" style={{ display: "block", marginTop: 2 }}>
        {volume.n && volume.minutes ? t(MSG.hours, { hours: formatHours(hours(volume), INTL_TAG[locale]), per }) : ""}
      </span>
    </>
  );
}
