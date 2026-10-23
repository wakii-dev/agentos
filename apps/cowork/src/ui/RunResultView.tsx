/**
 * `run_result` — the end-of-shift card (spec teach-recorded-workflow-e2e R-14),
 * drawn the same in the chat, the teach conversation and the live run view.
 *
 * Numbers first and always: they are computed by code. The narrative is shown
 * only when the server verified it; a held one is said to be held, never shown.
 * Every string reaches the DOM as text (cards.ts invariant 2).
 */
import { FileSpreadsheet } from "lucide-react";

import { Badge, Card } from "@/components/ui";

import type { RunResultCard } from "../cards";

/** Generic count names the summary uses (no domain words) → Vietnamese. */
const COUNT_LABEL: Readonly<Record<string, string>> = {
  matched: "Khớp",
  mismatched: "Lệch",
  only_left: "Chỉ có ở bên trái",
  only_right: "Chỉ có ở bên phải",
  rows: "Số dòng",
};

export function countLabel(key: string): string {
  return COUNT_LABEL[key] ?? key;
}

const NUMBER = new Intl.NumberFormat("vi-VN");

export function RunResultView({
  card,
  onDownload,
}: {
  card: RunResultCard;
  /** Tải một file kết quả theo `artifact_id` (chỉ hiện nút khi có). */
  onDownload?: (artifactId: number) => void;
}) {
  const counts = Object.entries(card.numbers.counts);
  return (
    <Card className="p-4">
      <div data-testid="card-run_result" data-card="run_result" data-run-id={card.run_id}
        data-narrative={card.narrative_status} className="flex flex-col gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <Badge className="bg-status-ok-bg text-status-ok">Kết quả ca làm</Badge>
          <span className="text-xs text-muted">{card.run_id}</span>
        </div>
        {counts.length > 0 && (
          <dl className="grid grid-cols-[max-content_1fr] gap-x-4 gap-y-1 text-sm" data-testid="run-result-counts">
            {counts.map(([key, value]) => (
              <div key={key} className="contents">
                <dt className="text-muted">{countLabel(key)}</dt>
                <dd className="font-semibold text-ink" data-count={key}>{NUMBER.format(value)}</dd>
              </div>
            ))}
          </dl>
        )}
        {(card.numbers.rules ?? []).length > 0 && (
          <ul className="flex flex-col gap-1 text-xs text-muted" data-testid="run-result-rules">
            {(card.numbers.rules ?? []).map((rule) => (
              <li key={rule.rule_id}>
                {rule.label}: {NUMBER.format(rule.rows_before)} → {NUMBER.format(rule.rows_after)} dòng
              </li>
            ))}
          </ul>
        )}
        {card.narrative_status === "verified" && card.narrative && (
          <p className="text-sm text-ink" data-testid="run-result-narrative">{card.narrative}</p>
        )}
        {card.narrative_status === "held" && (
          <p className="text-xs text-muted" data-testid="run-result-held">
            Phần tóm tắt bằng lời chưa kiểm được số liệu nên em giữ lại; các con số trên là kết quả tính.
          </p>
        )}
        {card.artifacts.length > 0 && (
          <ul className="flex flex-col gap-1" data-testid="run-result-artifacts">
            {card.artifacts.map((file) => (
              <li key={file.artifact_id} className="flex items-center gap-1.5 text-sm text-ink">
                <FileSpreadsheet className="h-4 w-4 text-muted" aria-hidden="true" />
                {onDownload ? (
                  <button
                    type="button"
                    data-testid="run-result-download"
                    onClick={() => onDownload(file.artifact_id)}
                    className="rounded text-accent underline-offset-2 hover:underline focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
                  >
                    Tải {file.name}
                  </button>
                ) : (
                  file.name
                )}
              </li>
            ))}
          </ul>
        )}
      </div>
    </Card>
  );
}
