/** Khối video "Oshin số là gì" (spec work-intake T-16; prototype `.video`, P:220). Khối tĩnh, không link (OQ-13). */
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  title: { id: "work.intake.video.title", defaultMessage: "Oshin số là gì và hợp với việc nào?", description: "Tiêu đề khối video (P:220)" },
  hint: { id: "work.intake.video.hint", defaultMessage: "Video 3 phút, nên xem trước khi điền", description: "Dòng phụ khối video (P:220)" },
});

export function VideoTeaser() {
  return (
    <div className="wi-video">
      <i />
      <div><b>{t(MSG.title)}</b><small>{t(MSG.hint)}</small></div>
    </div>
  );
}
