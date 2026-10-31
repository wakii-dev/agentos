/**
 * Thẻ MỘT kỹ năng của bài dạy (spec `teach-compose-v2` R-17 · R-18 · R-20 · R-21; D-22 · D-24).
 * PRESENTATIONAL — chữ cái + tên ổn định, trạng thái đề xuất/đang kiểm tra/đã khoá (+ lý do quay
 * về đề xuất), lời giải thích tất định (đầu vào · quy tắc · đầu ra), câu hỏi treo, bảng trước/sau.
 *
 * Nút chỉ là: Chạy kiểm tra · Đúng rồi (khoá) · Mở khoá · Sửa bằng lời. KHÔNG có ô sửa thao tác
 * hay tham số (INV-2): lời sửa đi qua hội thoại và nhắm đúng kỹ năng ở con trỏ (R-21).
 */
import { Lock, LockOpen, MessageSquare, CirclePlay } from "lucide-react";
import { Badge, Button } from "@/components/ui";
import type { TeachSkillView } from "@/lib/teachLessonApi";
import {
  lockKind, SKILL_KIND_COPY, SKILL_STATE_COPY, SKILL_STATE_TONE, STALE_REASON_COPY,
} from "@/components/teach/teachLessonModel";
import { TeachSkillTestTable } from "@/components/teach/TeachSkillTestTable";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  inputs: { id: "teach.skill-card.inputs", defaultMessage: "Lấy từ", description: "Nhãn: kỹ năng lấy dữ liệu từ đâu" },
  inputsSample: { id: "teach.skill-card.inputs-sample", defaultMessage: "File mẫu anh/chị đã tải lên", description: "Khi kỹ năng lấy dữ liệu từ file mẫu" },
  rule: { id: "teach.skill-card.rule", defaultMessage: "Cách làm", description: "Nhãn: quy tắc của kỹ năng" },
  output: { id: "teach.skill-card.output", defaultMessage: "Ra", description: "Nhãn: đầu ra của kỹ năng" },
  questions: { id: "teach.skill-card.questions", defaultMessage: "Câu hỏi cho bước này", description: "Tiêu đề câu hỏi treo của bước" },
  retest: { id: "teach.skill-card.retest", defaultMessage: "Chạy kiểm tra lại", description: "Nút chạy kiểm tra lại kỹ năng" },
  test: { id: "teach.skill-card.test", defaultMessage: "Chạy kiểm tra", description: "Nút chạy kiểm tra kỹ năng" },
  lock: { id: "teach.skill-card.lock", defaultMessage: "Đúng rồi — khoá bước này", description: "Nút xác nhận và khoá bước" },
  lockEmpty: { id: "teach.skill-card.lock-empty", defaultMessage: "Xác nhận mẫu không có dòng bị ảnh hưởng — khoá", description: "Nút khoá khi mẫu không có dòng bị ảnh hưởng" },
  unlock: { id: "teach.skill-card.unlock", defaultMessage: "Mở khoá để sửa", description: "Nút mở khoá bước để sửa" },
  editInChat: { id: "teach.skill-card.edit-in-chat", defaultMessage: "Sửa bằng lời trong hội thoại", description: "Nút đưa con trỏ về ô hội thoại để sửa bằng lời" },
});

/** Id ô nhập hội thoại (`TeachChatPanel`) — đích của nút "Sửa bằng lời". */
const CHAT_INPUT_ID = "teach-message";

function focusChat() {
  const input = document.getElementById(CHAT_INPUT_ID);
  if (input instanceof HTMLTextAreaElement || input instanceof HTMLInputElement) input.focus();
}

export interface TeachSkillCardProps {
  skill: TeachSkillView;
  /** Kỹ năng ở con trỏ — lời sửa trong hội thoại sẽ nhắm nó. */
  isCursor: boolean;
  busy: boolean;
  onTest: () => void;
  onLock: (testDigest: string) => void;
  onUnlock: () => void;
}

export function TeachSkillCard({ skill, isCursor, busy, onTest, onLock, onUnlock }: TeachSkillCardProps) {
  const lock = lockKind(skill);
  const { explanation } = skill;
  const questions = skill.open_questions;
  return (
    <article
      className="flex flex-col gap-3 rounded-2xl border border-line bg-card p-4"
      aria-labelledby={`skill-${skill.element_id}-title`}
      data-testid="skill-card"
      data-skill-letter={skill.letter}
      data-skill-state={skill.state}
    >
      <header className="flex flex-wrap items-center gap-2">
        <span className="grid h-7 w-7 shrink-0 place-items-center rounded-lg bg-accent/10 text-sm font-semibold text-accent">
          {skill.letter}
        </span>
        <h3 id={`skill-${skill.element_id}-title`} className="min-w-0 text-sm font-semibold text-ink" data-i18n="user-content">{skill.name}</h3>
        <Badge className="bg-line-soft text-muted">{SKILL_KIND_COPY[skill.kind] ?? skill.kind}</Badge>
        <Badge className={`ml-auto ${SKILL_STATE_TONE[skill.state]}`}>{SKILL_STATE_COPY[skill.state]}</Badge>
      </header>
      {skill.stale_reason && (
        <p className="text-xs leading-5 text-status-warn" data-testid="skill-stale">{STALE_REASON_COPY[skill.stale_reason]}</p>
      )}
      <dl className="grid gap-1 text-xs leading-5">
        <dt className="font-semibold text-muted">{t(MSG.inputs)}</dt>
        <dd className="text-ink" data-i18n="user-content">
          {explanation.inputs.length === 0 ? t(MSG.inputsSample) : explanation.inputs.map((input) => (
            `${input.letter} · ${input.name}${input.columns.length ? ` (${input.columns.join(", ")})` : ""}`
          )).join("; ")}
        </dd>
        <dt className="font-semibold text-muted">{t(MSG.rule)}</dt>
        <dd className="text-ink" data-testid="skill-rule" data-i18n="user-content">{explanation.rule_text}</dd>
        <dt className="font-semibold text-muted">{t(MSG.output)}</dt>
        <dd className="text-ink" data-i18n="user-content">{explanation.output.length ? explanation.output.join(", ") : "—"}</dd>
      </dl>
      {questions.length > 0 && (
        <div>
          <p className="text-xs font-semibold text-status-warn">{t(MSG.questions)}</p>
          <ul className="mt-1 flex flex-col gap-1" data-testid="skill-questions" data-i18n="user-content">
            {questions.map((question) => (
              <li key={question.id} className="text-xs leading-5 text-ink">• {question.text}</li>
            ))}
          </ul>
        </div>
      )}
      {skill.test && <TeachSkillTestTable test={skill.test} letter={skill.letter} />}
      <div className="flex flex-wrap gap-2">
        {skill.state !== "locked" && (
          <Button variant="ghost" className="px-3 py-1.5 text-xs" disabled={busy} onClick={onTest}>
            <CirclePlay className="h-4 w-4" aria-hidden="true" />
            {t(skill.test ? MSG.retest : MSG.test)}
          </Button>
        )}
        {lock && skill.test && (
          <Button className="px-3 py-1.5 text-xs" disabled={busy} onClick={() => onLock(skill.test!.test_digest)}>
            <Lock className="h-4 w-4" aria-hidden="true" />
            {t(lock === "lock" ? MSG.lock : MSG.lockEmpty)}
          </Button>
        )}
        {skill.state === "locked" && (
          <Button variant="ghost" className="px-3 py-1.5 text-xs" disabled={busy} onClick={onUnlock}>
            <LockOpen className="h-4 w-4" aria-hidden="true" />
            {t(MSG.unlock)}
          </Button>
        )}
        {isCursor && skill.state !== "locked" && (
          <Button variant="ghost" className="px-3 py-1.5 text-xs" onClick={focusChat}>
            <MessageSquare className="h-4 w-4" aria-hidden="true" />
            {t(MSG.editInChat)}
          </Button>
        )}
      </div>
    </article>
  );
}
