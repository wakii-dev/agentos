/**
 * Cột phải bước 2 "Oshin số hiểu thế này" (spec work-intake T-17; prototype `aside.rail` P:259-263,
 * `aprog` P:426). Pill "Đã trả lời n/N" (thẻ trùng tính vào N, §Design) ⇒ "Đã xác nhận đủ"; sơ đồ luồng.
 */
import { IntakeFlowDiagram } from "@/components/workIntake/IntakeFlowDiagram";
import type { IntakeModelInput } from "@/components/workIntake/workIntakeModel";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  aria: { id: "work.intake.ask.rail-aria", defaultMessage: "Oshin số hiểu yêu cầu thế này", description: "Nhãn a11y cột sơ đồ (P:260)" },
  title: { id: "work.intake.ask.rail-title", defaultMessage: "Oshin số hiểu thế này", description: "Tiêu đề cột sơ đồ (P:261)" },
  progress: { id: "work.intake.ask.progress", defaultMessage: "Đã trả lời {n}/{total}", description: "Pill tiến độ trả lời (P:426)" },
  complete: { id: "work.intake.ask.complete", defaultMessage: "Đã xác nhận đủ", description: "Pill khi đã trả lời hết (P:426)" },
});

export function QuestionsRail({ answered, total, input }: { answered: number; total: number; input: IntakeModelInput }) {
  const full = answered === total;
  return (
    <aside className="wi-rail" aria-label={t(MSG.aria)}>
      <h3>{t(MSG.title)}</h3>
      <span className={`wi-pill${full ? " wi-ok" : ""}`}>{full ? t(MSG.complete) : t(MSG.progress, { n: answered, total })}</span>
      <IntakeFlowDiagram input={input} />
    </aside>
  );
}
