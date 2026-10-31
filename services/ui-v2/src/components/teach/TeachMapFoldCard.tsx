/**
 * Thẻ đề xuất "Gộp thành một bước lặp?" (contract `MapFoldProposal`,
 * `team_proposal.fold_proposals`; ADR map-step fan-out, phụ lục 2026-10-22).
 *
 * Hai bước máy trở lên dùng CHUNG một bản ghi ⇒ server đề xuất gộp thành MỘT bước lặp
 * chạy cho từng dòng (mỗi dòng = các giá trị cố định khác nhau giữa các bước). Không bao
 * giờ tự gộp: đội trên màn hình có thể đã được sửa, và hai bước cùng bản ghi khác giá trị
 * cũng là một cách làm hợp lệ. Bấm nhận ⇒ `onAccept` (đi qua `useTeachDeviceSteps`, không
 * gọi API trong component).
 */
import { Repeat } from "lucide-react";
import { Button } from "@/components/ui";
import type { TeachMapFoldProposal } from "@/lib/teachApi";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  title: { id: "teach.map-fold-card.title", defaultMessage: "Gộp thành một bước lặp?", description: "Tiêu đề thẻ đề xuất gộp bước lặp" },
  rows: { id: "teach.map-fold-card.rows", defaultMessage: "Các dòng của bước lặp", description: "Nhãn danh sách dòng của bước lặp" },
  note: { id: "teach.map-fold-card.note", defaultMessage: "Không gộp thì các bước vẫn chạy riêng như hiện tại. Gộp xong, danh sách dòng sửa được ở bước lặp.", description: "Giải thích hệ quả khi gộp/không gộp" },
  merging: { id: "teach.map-fold-card.merging", defaultMessage: "Đang gộp…", description: "Nút khi đang gộp" },
  merge: { id: "teach.map-fold-card.merge", defaultMessage: "Gộp thành một bước lặp", description: "Nút nhận đề xuất gộp" },
});

function rowText(values: Record<string, unknown>): string {
  return Object.entries(values).map(([key, value]) => `${key} = ${String(value)}`).join(", ");
}

export function TeachMapFoldCard({
  proposal, busy, onAccept,
}: { proposal: TeachMapFoldProposal; busy: boolean; onAccept: () => void }) {
  const headingId = `map-fold-${proposal.recording_id}`;
  return (
    <section
      className="rounded-xl border border-accent/30 bg-card-2 px-3 py-3"
      aria-labelledby={headingId}
      data-testid="teach-map-fold"
    >
      <header className="flex items-center gap-2">
        <Repeat className="h-4 w-4 text-accent" aria-hidden="true" />
        <h3 id={headingId} className="text-sm font-semibold text-ink">{t(MSG.title)}</h3>
      </header>
      <p className="mt-1 text-sm leading-6 text-ink" data-i18n="user-content">{proposal.question}</p>
      {proposal.rows.length > 0 && (
        <ul className="mt-2 flex flex-col gap-1" aria-label={t(MSG.rows)}>
          {proposal.rows.map((row, i) => (
            <li key={`${proposal.recording_id}-${i}`} className="text-xs leading-5 text-muted" data-i18n="user-content">
              • {row.label}{Object.keys(row.values).length > 0 && <span> — {rowText(row.values)}</span>}
            </li>
          ))}
        </ul>
      )}
      <p className="mt-2 text-xs leading-5 text-muted">
        {t(MSG.note)}
      </p>
      <div className="mt-2 flex justify-end">
        <Button variant="ghost" disabled={busy} onClick={onAccept}>
          {t(busy ? MSG.merging : MSG.merge)}
        </Button>
      </div>
    </section>
  );
}
