/**
 * Tổng quan "Đăng ký Oshin số" (spec work-intake T-16; prototype `#v-home`, P:188-209). Khối tĩnh: 4 bước có
 * hình SVG inline, khối so sánh 9/15/3 (prototype ghi 13 — sửa 15 theo OQ-1), ghi chú. Lệch đã duyệt:
 * "AgentOS" (OQ-18); bỏ câu "Bản minh hoạ…" ở P:209 (OQ-16); "Xem màn hình" về bước 1 (AD-12, bảng lệch #10);
 * thẻ «Xem video» có nút «Phát video» mở hộp phát (OQ-13, #3245).
 */
import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { IntroVideoDialog } from "@/components/workIntake/VideoTeaser";
import { defineMessages, t } from "@/lib/i18n";

export const WORK_INTAKE_NEW_PATH = "/work-intake/new";

const MSG = defineMessages({
  h1: { id: "work.intake.home.title", defaultMessage: "Kể việc bằng vài câu, giao việc cho Oshin số", description: "Tiêu đề trang Tổng quan (P:189)" },
  lead: { id: "work.intake.home.lead", defaultMessage: "Form đăng ký Oshin số trên AgentOS, dùng chung cho văn phòng, shop FPTShop và nhà thuốc Long Châu.", description: "Câu dẫn Tổng quan (P:190; 'AgentOS' theo OQ-18)" },
  flowAria: { id: "work.intake.home.flow-aria", defaultMessage: "Luồng đăng ký gồm 4 bước", description: "Nhãn a11y của 4 thẻ bước (P:192)" },
  videoTitle: { id: "work.intake.home.step.video.title", defaultMessage: "Xem video", description: "Thẻ bước 1 (P:193)" },
  videoText: { id: "work.intake.home.step.video.text", defaultMessage: "Oshin số là gì", description: "Thẻ bước 1 (P:194)" },
  storyTitle: { id: "work.intake.home.step.story.title", defaultMessage: "Kể việc", description: "Thẻ bước 2 (P:196)" },
  storyText: { id: "work.intake.home.step.story.text", defaultMessage: "Từng bước một, kèm file hoặc ảnh", description: "Thẻ bước 2 (P:196)" },
  askTitle: { id: "work.intake.home.step.ask.title", defaultMessage: "Oshin số hỏi lại", description: "Thẻ bước 3 (P:198)" },
  askText: { id: "work.intake.home.step.ask.text", defaultMessage: "Chọn đáp án để xác nhận", description: "Thẻ bước 3 (P:198)" },
  roTitle: { id: "work.intake.home.step.ro.title", defaultMessage: "Phiếu 6 RÕ", description: "Thẻ bước 4 (P:200)" },
  roText: { id: "work.intake.home.step.ro.text", defaultMessage: "Tự điền, xác nhận, gửi team AI", description: "Thẻ bước 4 (P:200; đuôi đổi theo OQ-30: team AI là cổng duyệt duy nhất)" },
  play: { id: "work.intake.home.step.video.play", defaultMessage: "Phát video", description: "Nút mở video Oshin số là gì ở thẻ bước 1 (#3245)" },
  see: { id: "work.intake.home.see", defaultMessage: "Xem màn hình", description: "Nút mở màn hình của bước (P:196-200)" },
  cmpStory: { id: "work.intake.home.cmp.story", defaultMessage: "mục kể việc, kể theo từng bước có dẫn dắt (shop: 8 mục)", description: "Khối so sánh: số mục kể việc (P:204)" },
  cmpRo: { id: "work.intake.home.cmp.ro", defaultMessage: "mục 6 RÕ, phần đã kể được điền sẵn", description: "Khối so sánh: số mục 6 RÕ (P:205; số 15 theo OQ-1)" },
  cmpWho: { id: "work.intake.home.cmp.who", defaultMessage: "nhóm người dùng, một form", description: "Khối so sánh: số nhóm người dùng (P:206)" },
  note: { id: "work.intake.home.note", defaultMessage: "Các bước trong ví dụ dựng theo tài liệu nghiệp vụ và ticket Jira thật của FPT Retail; tên người, tên file mẫu, số lần và số phút là giả định. Khung 6 RÕ lấy theo phiếu order trên Jira BO.", description: "Ghi chú cuối Tổng quan (P:209, bỏ câu 'Bản minh hoạ' theo OQ-16)" },
});

const LINE = "var(--color-paper-line)";
const MUT = "var(--color-paper-muted)";
const ACC = "var(--color-paper-accent)";
const ACCBG = "var(--color-paper-accent-bg)";
const OK = "var(--color-paper-ok)";

function Bar({ d }: { d: string }) {
  return <path d={d} stroke={MUT} strokeWidth="3" strokeLinecap="round" />;
}

/** Ô danh sách 6 RÕ (P:200): 5 chấm xong + 1 chấm còn thiếu. */
function RoArt() {
  const dots: [number, number, boolean][] = [[38, 22, true], [90, 22, true], [38, 42, true], [90, 42, true], [38, 62, true], [90, 62, false]];
  return (
    <svg viewBox="0 0 160 84" aria-hidden="true">
      <rect x="22" y="6" width="116" height="72" rx="8" stroke={LINE} strokeWidth="2" fill="none" />
      {dots.map(([cx, cy, done]) => (
        <g key={`${cx}-${cy}`}>
          <circle cx={cx} cy={cy} r="5" fill={done ? OK : "none"} stroke={done ? "none" : ACC} strokeWidth="2" />
          <Bar d={`M${cx + 10} ${cy}h28`} />
        </g>
      ))}
    </svg>
  );
}

export function WorkIntakeOverview() {
  const navigate = useNavigate();
  const go = () => navigate(WORK_INTAKE_NEW_PATH);
  const [video, setVideo] = useState(false);
  return (
    <div className="wi-view" id="wi-v-home">
      <h1>{t(MSG.h1)}</h1>
      <p className="wi-lead">{t(MSG.lead)}</p>

      <IntroVideoDialog open={video} onClose={() => setVideo(false)} />
      <div className="wi-flow4" role="group" aria-label={t(MSG.flowAria)}>
        <div className="wi-st">
          <svg viewBox="0 0 160 84" aria-hidden="true">
            <rect x="22" y="8" width="116" height="68" rx="8" stroke={LINE} strokeWidth="2" fill="none" />
            <circle cx="80" cy="42" r="17" fill={ACC} />
            <path d="M75 33v18l15-9z" fill="var(--color-paper-accent-ink)" />
          </svg>
          <b>{t(MSG.videoTitle)}</b><span>{t(MSG.videoText)}</span>
          <button type="button" className="wi-btn wi-sm" onClick={() => setVideo(true)}>{t(MSG.play)}</button>
        </div>
        <div className="wi-st">
          <svg viewBox="0 0 160 84" aria-hidden="true">
            <rect x="22" y="6" width="116" height="72" rx="8" stroke={LINE} strokeWidth="2" fill="none" />
            <Bar d="M34 22h70M34 34h92M34 46h56" />
            <rect x="34" y="57" width="42" height="13" rx="4" fill={ACCBG} stroke={ACC} />
            <rect x="82" y="57" width="42" height="13" rx="4" fill={ACCBG} stroke={ACC} />
          </svg>
          <b>{t(MSG.storyTitle)}</b><span>{t(MSG.storyText)}</span>
          <button type="button" className="wi-btn wi-sm" onClick={go}>{t(MSG.see)}</button>
        </div>
        <div className="wi-st">
          <svg viewBox="0 0 160 84" aria-hidden="true">
            <rect x="22" y="6" width="116" height="72" rx="8" stroke={LINE} strokeWidth="2" fill="none" />
            <Bar d="M34 24h80" />
            <rect x="34" y="38" width="44" height="18" rx="9" fill="var(--color-paper-ink)" />
            <rect x="84" y="38" width="42" height="18" rx="9" stroke={LINE} strokeWidth="2" fill="none" />
            <path d="M49 47l5 5 9-10" stroke="var(--color-paper)" strokeWidth="2.5" fill="none" strokeLinecap="round" />
          </svg>
          <b>{t(MSG.askTitle)}</b><span>{t(MSG.askText)}</span>
          <button type="button" className="wi-btn wi-sm" onClick={go}>{t(MSG.see)}</button>
        </div>
        <div className="wi-st">
          <RoArt />
          <b>{t(MSG.roTitle)}</b><span>{t(MSG.roText)}</span>
          <button type="button" className="wi-btn wi-sm" onClick={go}>{t(MSG.see)}</button>
        </div>
      </div>

      <div className="wi-cmp">
        <div><b>9</b><span>{t(MSG.cmpStory)}</span></div>
        <div><b>15</b><span>{t(MSG.cmpRo)}</span></div>
        <div><b>3</b><span>{t(MSG.cmpWho)}</span></div>
      </div>

      <p className="wi-note" style={{ marginTop: 32, maxWidth: "72ch" }}>{t(MSG.note)}</p>
    </div>
  );
}
