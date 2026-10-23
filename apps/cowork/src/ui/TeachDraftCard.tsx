/**
 * Khung bản nháp bên cạnh hội thoại Dạy việc (spec cowork-teach-draft-samples R-3/R-4).
 *
 * Trả lời ba câu người dùng cần: hệ thống *hiểu việc* của tôi thế nào · nó sẽ làm
 * *những bước* nào · phiên đang giữ *những file mẫu* nào. Mọi thứ đọc từ bản nháp
 * durable (`GET /teach/{id}`) đã chiếu qua `teachDraftModel` (thuần) — component
 * không tự suy luận, chỉ render.
 *
 * Presentational: giá trị vào bằng prop, hành động ra bằng callback. Nút "gỡ" một
 * file mẫu đã nạp gọi lên panel (panel gọi host `teachDeleteSample` rồi nạp lại);
 * nút "Mở trên portal" mở CÙNG phiên trên portal để sửa sâu — không dựng editor
 * mới ở Cowork.
 */
import { ClipboardList, ExternalLink, ListChecks, Trash2 } from "lucide-react";

import { Badge, Button, Card, EmptyState } from "@/components/ui";

import { type TeachDraftView, type TeachSampleView, draftIsEmpty, splitSamples } from "../teachDraftModel";

/** Một khối danh sách file mẫu (đầu vào hoặc đầu ra), tách để tái dùng cho 2 khối. */
function SampleList({
  title,
  testid,
  emptyHint,
  samples,
  busy,
  onRemoveSample,
}: {
  title: string;
  testid: string;
  emptyHint: string;
  samples: readonly TeachSampleView[];
  busy: boolean;
  onRemoveSample: (slot: string, filename: string) => void;
}) {
  return (
    <Card>
      <h3 className="text-sm font-semibold text-ink">{title}</h3>
      {samples.length === 0 ? (
        <p className="mt-3 text-sm leading-6 text-muted">{emptyHint}</p>
      ) : (
        <ul className="mt-3 flex flex-col gap-2" data-testid={`teach-samples-${testid}`}>
          {samples.map((sample) => (
            <li
              key={`${sample.slot}-${sample.filename}`}
              className="flex items-start gap-2 rounded-xl border border-line bg-card-2 px-3 py-2"
            >
              <div className="min-w-0 flex-1">
                <p className="truncate text-sm font-medium text-ink">{sample.filename || "(không tên)"}</p>
                {sample.columns.length > 0 && (
                  <p className="mt-0.5 truncate text-xs text-muted">Cột: {sample.columns.join(", ")}</p>
                )}
              </div>
              <button
                type="button"
                data-testid={`teach-sample-remove-${testid}`}
                aria-label={`Gỡ dữ liệu mẫu ${sample.filename || sample.slot}`}
                disabled={busy}
                onClick={() => onRemoveSample(sample.slot, sample.filename)}
                className="shrink-0 rounded-lg p-1.5 text-muted hover:text-status-err focus:outline-none focus-visible:ring-2 focus-visible:ring-accent disabled:opacity-50"
              >
                <Trash2 className="h-4 w-4" aria-hidden="true" />
              </button>
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}

export function TeachDraftCard({
  draft,
  busy,
  onRemoveSample,
  onOpenPortal,
}: {
  draft: TeachDraftView;
  busy: boolean;
  /** Gỡ một file mẫu đã nạp khỏi phiên (theo slot · tên file). */
  onRemoveSample: (slot: string, filename: string) => void;
  /** Mở phiên hiện tại trên portal. */
  onOpenPortal: () => void;
}) {
  const { understanding, steps, samples } = draft;
  const { input: inputSamples, output: outputSamples } = splitSamples(samples);

  if (draftIsEmpty(draft)) {
    return (
      <Card>
        <EmptyState
          title="Chưa có bản nháp"
          hint="Hãy mô tả việc cần làm hoặc đưa file mẫu — hệ thống sẽ hiện ở đây hiểu việc, các bước và file mẫu."
        />
        <div className="mt-3">
          <Button variant="ghost" data-testid="teach-open-portal" onClick={onOpenPortal}>
            <ExternalLink className="h-4 w-4" aria-hidden="true" />Mở trên portal
          </Button>
        </div>
      </Card>
    );
  }

  return (
    <div className="flex flex-col gap-4" data-testid="teach-draft">
      {/* Hiểu việc */}
      <Card>
        <div className="flex items-center gap-2">
          <ClipboardList className="h-4 w-4 text-accent" aria-hidden="true" />
          <h3 className="text-sm font-semibold text-ink">Hệ thống hiểu việc của anh chị</h3>
        </div>
        {understanding.summary === "" ? (
          <p className="mt-3 text-sm leading-6 text-muted">Chưa rõ — hãy mô tả thêm bên trái.</p>
        ) : (
          <p className="mt-3 text-sm leading-6 text-ink" data-testid="teach-understanding">
            {understanding.summary}
          </p>
        )}
        {understanding.dataSources.length > 0 && (
          <dl className="mt-3 flex flex-col gap-1">
            <dt className="text-xs font-semibold uppercase tracking-wide text-muted">Dữ liệu dùng tới</dt>
            {understanding.dataSources.map((source) => (
              <dd key={`${source.name}-${source.description}`} className="text-sm leading-6 text-ink">
                <span className="font-medium">{source.name || "Nguồn chưa đặt tên"}</span>
                {source.description && <span className="text-muted"> — {source.description}</span>}
              </dd>
            ))}
          </dl>
        )}
        {understanding.rules.length > 0 && (
          <div className="mt-3">
            <p className="text-xs font-semibold uppercase tracking-wide text-muted">Quy tắc đã ghi nhận</p>
            <ul className="mt-1 flex flex-col gap-1">
              {understanding.rules.map((rule) => (
                <li key={rule} className="text-sm leading-6 text-ink">• {rule}</li>
              ))}
            </ul>
          </div>
        )}
        {understanding.openQuestions.length > 0 && (
          <div className="mt-3 rounded-xl bg-status-warn-bg px-3 py-2">
            <p className="text-xs font-semibold text-status-warn">Còn thiếu thông tin</p>
            <ul className="mt-1 flex flex-col gap-1">
              {understanding.openQuestions.map((question) => (
                <li key={question} className="text-sm leading-6 text-ink">• {question}</li>
              ))}
            </ul>
          </div>
        )}
      </Card>

      {/* Các bước — ẩn hẳn khi chưa có bước nào (0 bước là vô nghĩa với người dùng) */}
      {steps.length > 0 && (
        <Card>
          <div className="flex items-center gap-2">
            <ListChecks className="h-4 w-4 text-accent" aria-hidden="true" />
            <h3 className="text-sm font-semibold text-ink">Các bước sẽ làm</h3>
            <span className="ml-auto text-xs text-muted">{steps.length} bước</span>
          </div>
          <ol className="mt-3 flex flex-col gap-2" data-testid="teach-steps">
            {steps.map((step, index) => (
              <li key={step.id || index} className="rounded-xl border border-line bg-card-2 px-3 py-2">
                <div className="flex items-center gap-2">
                  <span className="grid h-6 w-6 shrink-0 place-items-center rounded-lg bg-accent/10 text-xs font-semibold text-accent">
                    {index + 1}
                  </span>
                  <h4 className="min-w-0 truncate text-sm font-medium text-ink">
                    {step.name || "Bước chưa đặt tên"}
                  </h4>
                  <Badge className="ml-auto shrink-0 bg-card-2 text-muted">{step.kindLabel}</Badge>
                </div>
                {step.mission && <p className="mt-1 text-xs leading-5 text-muted">{step.mission}</p>}
                {step.sources.length > 0 && (
                  <p className="mt-1 text-xs text-muted">Đọc từ: {step.sources.join(", ")}</p>
                )}
              </li>
            ))}
          </ol>
        </Card>
      )}

      {/* Dữ liệu mẫu — tách đầu vào / đầu ra */}
      <SampleList
        title="Dữ liệu đầu vào mẫu"
        testid="input"
        emptyHint="Chưa có dữ liệu đầu vào mẫu."
        samples={inputSamples}
        busy={busy}
        onRemoveSample={onRemoveSample}
      />
      <SampleList
        title="Dữ liệu đầu ra mẫu"
        testid="output"
        emptyHint="Chưa có dữ liệu đầu ra mẫu."
        samples={outputSamples}
        busy={busy}
        onRemoveSample={onRemoveSample}
      />

      <Button variant="ghost" data-testid="teach-open-portal" onClick={onOpenPortal}>
        <ExternalLink className="h-4 w-4" aria-hidden="true" />Mở trên portal
      </Button>
    </div>
  );
}
