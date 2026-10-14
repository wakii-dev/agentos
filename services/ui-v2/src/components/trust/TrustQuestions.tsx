import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { Card, Spinner, Badge, Button, TextInput, ErrorNote } from "@/components/ui";
import type { AnswerAction, AnswerInput, QuestionItem } from "@/lib/types";

const ACTION_LABEL: Record<AnswerAction, string> = {
  accept_offered: "Dùng giá trị đề xuất",
  provide_value: "Nhập giá trị",
  mark_unknown: "Chưa rõ",
  defer: "Để sau",
  map: "Chọn đối tượng khớp",
  keep_separate: "Để riêng",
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

  if (isLoading) return <Spinner label="Đang tải mục cần xác nhận…" />;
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
        <h2 className="font-semibold text-ink">Cần xác nhận</h2>
        <Badge className="bg-status-warn-bg text-status-warn">{open.length} mục</Badge>
      </div>
      <p className="mb-4 text-sm text-muted">
        Một số chỗ hệ thống chưa chắc chắn — không tự điền. Nhờ bạn xác nhận trước khi coi là xong.
      </p>

      {submit.isError && <ErrorNote message="Không gửi được xác nhận. Thử lại." />}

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
          {submit.isPending ? "Đang gửi…" : `Gửi xác nhận (${answers.length})`}
        </Button>
        {submit.isSuccess && <span className="text-sm text-status-ok">Đã gửi. Đang đối soát lại…</span>}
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
      <div className="text-sm font-medium text-ink">{label}</div>
      {q.offered_value && (
        <div className="mt-0.5 text-xs text-muted">Đề xuất: {q.offered_value.display}</div>
      )}
      <div className="mt-2 flex flex-wrap items-center gap-2">
        <select
          aria-label={`Cách xử lý cho ${label}`}
          className="rounded-lg border border-line bg-card px-2 py-1.5 text-sm text-ink"
          value={draft.action ?? ""}
          onChange={(e) => onChange({ ...draft, action: (e.target.value || undefined) as AnswerAction | undefined })}
        >
          <option value="">— chọn cách xử lý —</option>
          {q.allowed_actions.map((a) => (
            <option key={a} value={a}>{ACTION_LABEL[a as AnswerAction] ?? a}</option>
          ))}
        </select>

        {draft.action === "provide_value" && (
          <TextInput
            aria-label={`Giá trị cho ${label}`}
            placeholder="Nhập giá trị"
            value={draft.value ?? ""}
            onChange={(e) => onChange({ ...draft, value: e.target.value })}
          />
        )}

        {draft.action === "map" && (
          <select
            aria-label={`Đối tượng khớp cho ${label}`}
            className="rounded-lg border border-line bg-card px-2 py-1.5 text-sm text-ink"
            value={draft.target_entity_id ?? ""}
            onChange={(e) => onChange({ ...draft, target_entity_id: e.target.value })}
          >
            <option value="">— chọn —</option>
            {q.candidates.map((c) => (
              <option key={c.entity_id} value={c.entity_id}>{c.display}</option>
            ))}
          </select>
        )}
      </div>
    </div>
  );
}
