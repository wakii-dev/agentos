import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { Card, Spinner, Badge, Button, TextInput, ErrorNote } from "@/components/ui";
import type { AnswerAction, AnswerInput, QuestionItem } from "@/lib/types";
import type { MessageDescriptor } from "@/lib/i18n";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  acceptOffered: { id: "misc.trust.questions.action.accept-offered", defaultMessage: "Dùng giá trị đề xuất", description: "Cách xử lý: dùng giá trị đề xuất" },
  provideValue: { id: "misc.trust.questions.action.provide-value", defaultMessage: "Nhập giá trị", description: "Cách xử lý: tự nhập giá trị (cũng là placeholder ô nhập)" },
  markUnknown: { id: "misc.trust.questions.action.mark-unknown", defaultMessage: "Chưa rõ", description: "Cách xử lý: đánh dấu chưa rõ" },
  defer: { id: "misc.trust.questions.action.defer", defaultMessage: "Để sau", description: "Cách xử lý: để sau" },
  map: { id: "misc.trust.questions.action.map", defaultMessage: "Chọn đối tượng khớp", description: "Cách xử lý: chọn đối tượng khớp" },
  keepSeparate: { id: "misc.trust.questions.action.keep-separate", defaultMessage: "Để riêng", description: "Cách xử lý: giữ riêng, không gộp" },
  loading: { id: "misc.trust.questions.loading", defaultMessage: "Đang tải mục cần xác nhận…", description: "Spinner khi tải câu hỏi xác nhận" },
  heading: { id: "misc.trust.questions.heading", defaultMessage: "Cần xác nhận", description: "Tiêu đề thẻ câu hỏi xác nhận" },
  count: { id: "misc.trust.questions.count", defaultMessage: "{n} mục", description: "Số mục cần xác nhận" },
  intro: { id: "misc.trust.questions.intro", defaultMessage: "Một số chỗ hệ thống chưa chắc chắn — không tự điền. Nhờ bạn xác nhận trước khi coi là xong.", description: "Giải thích thẻ xác nhận" },
  sendError: { id: "misc.trust.questions.send-error", defaultMessage: "Không gửi được xác nhận. Thử lại.", description: "Lỗi gửi xác nhận" },
  sending: { id: "misc.trust.questions.sending", defaultMessage: "Đang gửi…", description: "Nút gửi khi đang gửi" },
  send: { id: "misc.trust.questions.send", defaultMessage: "Gửi xác nhận ({n})", description: "Nút gửi xác nhận; {n} = số câu trả lời" },
  sent: { id: "misc.trust.questions.sent", defaultMessage: "Đã gửi. Đang đối soát lại…", description: "Đã gửi xác nhận" },
  offered: { id: "misc.trust.questions.offered", defaultMessage: "Đề xuất: {value}", description: "Giá trị đề xuất; {value} = giá trị" },
  howFor: { id: "misc.trust.questions.how-for", defaultMessage: "Cách xử lý cho {label}", description: "Nhãn a11y ô chọn cách xử lý; {label} = tên mục" },
  pickHow: { id: "misc.trust.questions.pick-how", defaultMessage: "— chọn cách xử lý —", description: "Lựa chọn trống ô cách xử lý" },
  valueFor: { id: "misc.trust.questions.value-for", defaultMessage: "Giá trị cho {label}", description: "Nhãn a11y ô nhập giá trị; {label} = tên mục" },
  matchFor: { id: "misc.trust.questions.match-for", defaultMessage: "Đối tượng khớp cho {label}", description: "Nhãn a11y ô chọn đối tượng khớp; {label} = tên mục" },
  pick: { id: "misc.trust.questions.pick", defaultMessage: "— chọn —", description: "Lựa chọn trống" },
});

const ACTION_LABEL: Record<AnswerAction, MessageDescriptor> = {
  accept_offered: MSG.acceptOffered,
  provide_value: MSG.provideValue,
  mark_unknown: MSG.markUnknown,
  defer: MSG.defer,
  map: MSG.map,
  keep_separate: MSG.keepSeparate,
};

interface Draft {
  action?: AnswerAction;
  value?: string;
  target_entity_id?: string;
}

export function TrustQuestions({ runId }: { runId: string }) {
  const qc = useQueryClient();
  const [drafts, setDrafts] = useState<Record<string, Draft>>({});

  const { data, isLoading, error } = useQuery({
    queryKey: ["questions", runId],
    queryFn: () => api.getQuestions(runId, { status: "open", page_size: 100 }),
  });

  const submit = useMutation({
    mutationFn: (answers: AnswerInput[]) =>
      api.postAnswers(runId, { idempotency_key: crypto.randomUUID(), answers }),
    onSuccess: () => {
      setDrafts({});
      qc.invalidateQueries({ queryKey: ["questions", runId] });
      qc.invalidateQueries({ queryKey: ["reconciliation", runId] });
    },
  });

  if (isLoading) return <Spinner label={t(MSG.loading)} />;
  if (error) return null;
  if (!data || data.status !== "available") return null;

  const open = data.items.filter((q) => q.state === "open");
  if (open.length === 0) return null;

  const buildAnswers = (): AnswerInput[] => {
    const out: AnswerInput[] = [];
    for (const q of open) {
      const d = drafts[q.question_id];
      if (!d?.action) continue;
      const a: AnswerInput = {
        question_id: q.question_id,
        question_version: q.version,
        action: d.action,
      };
      if (d.action === "provide_value") a.value = d.value ?? "";
      if (d.action === "map") a.target_entity_id = d.target_entity_id ?? "";
      out.push(a);
    }
    return out;
  };

  const answers = buildAnswers();

  return (
    <Card>
      <div className="mb-1 flex items-center gap-2">
        <h2 className="font-semibold text-ink">{t(MSG.heading)}</h2>
        <Badge className="bg-status-warn-bg text-status-warn">{t(MSG.count, { n: open.length })}</Badge>
      </div>
      <p className="mb-4 text-sm text-muted">
        {t(MSG.intro)}
      </p>

      {submit.isError && <ErrorNote message={t(MSG.sendError)} />}

      <div className="flex flex-col gap-3">
        {open.map((q) => (
          <QuestionRow
            key={q.question_id}
            q={q}
            draft={drafts[q.question_id] ?? {}}
            onChange={(d) => setDrafts((s) => ({ ...s, [q.question_id]: d }))}
          />
        ))}
      </div>

      <div className="mt-4 flex items-center gap-3">
        <Button disabled={answers.length === 0 || submit.isPending} onClick={() => submit.mutate(answers)}>
          {submit.isPending ? t(MSG.sending) : t(MSG.send, { n: answers.length })}
        </Button>
        {submit.isSuccess && <span className="text-sm text-status-ok">{t(MSG.sent)}</span>}
      </div>
    </Card>
  );
}

function QuestionRow({
  q, draft, onChange,
}: { q: QuestionItem; draft: Draft; onChange: (d: Draft) => void }) {
  const label = q.field?.label || q.entity?.source_entity_id || q.question_id;
  return (
    <div className="rounded-xl border border-line bg-card-2 p-3">
      <div className="text-sm font-medium text-ink" data-i18n="user-content">{label}</div>
      {q.offered_value && (
        <div className="mt-0.5 text-xs text-muted">{t(MSG.offered, { value: q.offered_value.display })}</div>
      )}
      <div className="mt-2 flex flex-wrap items-center gap-2">
        <select
          aria-label={t(MSG.howFor, { label })}
          className="rounded-lg border border-line bg-card px-2 py-1.5 text-sm text-ink"
          value={draft.action ?? ""}
          onChange={(e) => onChange({ ...draft, action: (e.target.value || undefined) as AnswerAction | undefined })}
        >
          <option value="">{t(MSG.pickHow)}</option>
          {q.allowed_actions.map((a) => (
            <option key={a} value={a}>{ACTION_LABEL[a as AnswerAction] ? t(ACTION_LABEL[a as AnswerAction]) : a}</option>
          ))}
        </select>

        {draft.action === "provide_value" && (
          <TextInput
            aria-label={t(MSG.valueFor, { label })}
            placeholder={t(MSG.provideValue)}
            value={draft.value ?? ""}
            onChange={(e) => onChange({ ...draft, value: e.target.value })}
          />
        )}

        {draft.action === "map" && (
          <select
            aria-label={t(MSG.matchFor, { label })}
            className="rounded-lg border border-line bg-card px-2 py-1.5 text-sm text-ink"
            value={draft.target_entity_id ?? ""}
            onChange={(e) => onChange({ ...draft, target_entity_id: e.target.value })}
          >
            <option value="">{t(MSG.pick)}</option>
            {q.candidates.map((c) => (
              <option key={c.entity_id} value={c.entity_id}>{c.display}</option>
            ))}
          </select>
        )}
      </div>
    </div>
  );
}
