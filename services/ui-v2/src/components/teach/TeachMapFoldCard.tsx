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
        <h3 id={headingId} className="text-sm font-semibold text-ink">Gộp thành một bước lặp?</h3>
      </header>
      <p className="mt-1 text-sm leading-6 text-ink">{proposal.question}</p>
      {proposal.rows.length > 0 && (
        <ul className="mt-2 flex flex-col gap-1" aria-label="Các dòng của bước lặp">
          {proposal.rows.map((row, i) => (
            <li key={`${proposal.recording_id}-${i}`} className="text-xs leading-5 text-muted">
              • {row.label}{Object.keys(row.values).length > 0 && <span> — {rowText(row.values)}</span>}
            </li>
          ))}
        </ul>
      )}
      <p className="mt-2 text-xs leading-5 text-muted">
        Không gộp thì các bước vẫn chạy riêng như hiện tại. Gộp xong, danh sách dòng sửa được ở bước lặp.
      </p>
      <div className="mt-2 flex justify-end">
        <Button variant="ghost" disabled={busy} onClick={onAccept}>
          {busy ? "Đang gộp…" : "Gộp thành một bước lặp"}
        </Button>
      </div>
    </section>
  );
}
