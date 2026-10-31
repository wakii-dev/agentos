/**
 * "Quy tắc xử lý" của bản nháp, đọc bằng lời (spec `tax-reconciliation-onboarding`
 * R-10). CHỈ ĐỌC — `ui-v2` cố ý không có bề mặt sửa chuỗi thao tác (ADR
 * `adr-v2-experience-layer-no-opchain-surface`, rules §3.5); sửa một quy tắc bằng
 * hội thoại. Form sửa từng quy tắc là Open Question (handoff stage 2c).
 *
 * Quy tắc hệ thống CHƯA biểu diễn được sau 3 lần hỏi lại (`rule_gaps`, S2-H) hiện riêng với
 * nhãn "chưa biểu diễn được" — không im lặng bỏ qua một câu người dạy đã nói.
 */
import { ScrollText } from "lucide-react";
import { draftRuleGaps, draftRuleSteps } from "@/components/teach/teachRulesModel";
import type { TeachDraft } from "@/lib/teachApi";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  region: { id: "teach.rules-panel.region", defaultMessage: "Quy tắc xử lý", description: "Nhãn vùng quy tắc xử lý" },
  title: { id: "teach.rules-panel.title", defaultMessage: "Quy tắc xử lý file", description: "Tiêu đề thẻ quy tắc xử lý file" },
  intro: { id: "teach.rules-panel.intro", defaultMessage: "Hệ thống làm đúng các quy tắc dưới đây mỗi lần chạy. Muốn đổi, hãy nói ở khung hội thoại (ví dụ “bỏ các dòng có số tiền bằng 0”).", description: "Giải thích: sửa quy tắc bằng hội thoại" },
  unnamed: { id: "teach.rules-panel.unnamed", defaultMessage: "Bước chưa đặt tên", description: "Tên thay thế khi bước chưa có tên" },
  gaps: { id: "teach.rules-panel.gaps", defaultMessage: "Quy tắc chưa biểu diễn được", description: "Tiêu đề danh sách quy tắc hệ thống chưa biểu diễn được" },
  gapStep: { id: "teach.rules-panel.gap-step", defaultMessage: " — bước “{name}”", description: "Hậu tố: quy tắc thuộc bước {name} (giữ dấu cách đầu)" },
  gapTag: { id: "teach.rules-panel.gap-tag", defaultMessage: " · chưa biểu diễn được", description: "Hậu tố đánh dấu quy tắc chưa biểu diễn được (giữ dấu cách đầu)" },
  gapsHint: { id: "teach.rules-panel.gaps-hint", defaultMessage: "Hệ thống chưa làm được các quy tắc này — nói lại cụ thể hơn ở khung hội thoại (cột nào, điều kiện gì).", description: "Gợi ý cách xử lý quy tắc chưa biểu diễn được" },
});

export function TeachRulesPanel({ draft }: { draft: TeachDraft | null }) {
  const steps = draftRuleSteps(draft);
  const gaps = draftRuleGaps(draft);
  if (steps.length === 0 && gaps.length === 0) return null;
  return (
    <article
      className="rounded-2xl border border-line bg-card p-5 shadow-[var(--shadow-card)]"
      aria-label={t(MSG.region)}
    >
      <header className="flex items-center gap-2">
        <ScrollText className="h-4 w-4 text-accent" aria-hidden="true" />
        <h2 className="text-sm font-semibold text-ink">{t(MSG.title)}</h2>
      </header>
      <p className="mt-2 text-xs leading-5 text-muted">
        {t(MSG.intro)}
      </p>
      <ol className="mt-3 flex flex-col gap-3">
        {steps.map((step) => (
          <li key={step.stepId}>
            <h3 className="text-sm font-medium text-ink" data-i18n="user-content">{step.name || t(MSG.unnamed)}</h3>
            <ul className="mt-1 flex flex-col gap-1" data-i18n="user-content">
              {step.sentences.map((sentence, i) => (
                <li key={`${step.stepId}-${i}`} className="text-sm leading-6 text-ink">• {sentence}</li>
              ))}
            </ul>
          </li>
        ))}
      </ol>
      {gaps.length > 0 && (
        <div className="mt-4 rounded-xl border border-status-warn/30 bg-status-warn-bg px-3 py-2" data-testid="teach-rule-gaps">
          <p className="text-xs font-semibold text-status-warn">{t(MSG.gaps)}</p>
          <ul className="mt-1 flex flex-col gap-1">
            {gaps.map((gap) => (
              <li key={gap.key} className="text-sm leading-6 text-ink">
                <span data-i18n="user-content">• “{gap.sentence}”</span>{gap.stepName && <span className="text-muted">{t(MSG.gapStep, { name: gap.stepName })}</span>}
                <span className="text-muted">{t(MSG.gapTag)}</span>
              </li>
            ))}
          </ul>
          <p className="mt-1 text-xs leading-5 text-muted">
            {t(MSG.gapsHint)}
          </p>
        </div>
      )}
    </article>
  );
}
