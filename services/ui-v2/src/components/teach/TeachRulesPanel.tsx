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

export function TeachRulesPanel({ draft }: { draft: TeachDraft | null }) {
  const steps = draftRuleSteps(draft);
  const gaps = draftRuleGaps(draft);
  if (steps.length === 0 && gaps.length === 0) return null;
  return (
    <article
      className="rounded-2xl border border-line bg-card p-5 shadow-[var(--shadow-card)]"
      aria-label="Quy tắc xử lý"
    >
      <header className="flex items-center gap-2">
        <ScrollText className="h-4 w-4 text-accent" aria-hidden="true" />
        <h2 className="text-sm font-semibold text-ink">Quy tắc xử lý file</h2>
      </header>
      <p className="mt-2 text-xs leading-5 text-muted">
        Hệ thống làm đúng các quy tắc dưới đây mỗi lần chạy. Muốn đổi, hãy nói ở khung hội thoại
        (ví dụ “bỏ các dòng có số tiền bằng 0”).
      </p>
      <ol className="mt-3 flex flex-col gap-3">
        {steps.map((step) => (
          <li key={step.stepId}>
            <h3 className="text-sm font-medium text-ink">{step.name || "Bước chưa đặt tên"}</h3>
            <ul className="mt-1 flex flex-col gap-1">
              {step.sentences.map((sentence, i) => (
                <li key={`${step.stepId}-${i}`} className="text-sm leading-6 text-ink">• {sentence}</li>
              ))}
            </ul>
          </li>
        ))}
      </ol>
      {gaps.length > 0 && (
        <div className="mt-4 rounded-xl border border-status-warn/30 bg-status-warn-bg px-3 py-2" data-testid="teach-rule-gaps">
          <p className="text-xs font-semibold text-status-warn">Quy tắc chưa biểu diễn được</p>
          <ul className="mt-1 flex flex-col gap-1">
            {gaps.map((gap) => (
              <li key={gap.key} className="text-sm leading-6 text-ink">
                • “{gap.sentence}”{gap.stepName && <span className="text-muted"> — bước “{gap.stepName}”</span>}
                <span className="text-muted"> · chưa biểu diễn được</span>
              </li>
            ))}
          </ul>
          <p className="mt-1 text-xs leading-5 text-muted">
            Hệ thống chưa làm được các quy tắc này — nói lại cụ thể hơn ở khung hội thoại (cột nào, điều kiện gì).
          </p>
        </div>
      )}
    </article>
  );
}
