/**
 * ExcelPreview — the `sheet_preview` card (cowork-sheet-row-enrich §Design
 * "Registry thẻ"): what Cowork understood of a dropped spreadsheet, at a glance.
 *
 * File · sheet · row count, then a compact table of the first rows (≤5, the
 * server's sample) with a plain-word hint under each header, the link column
 * marked. The per-column fill counts are details, behind "Chi tiết". Every cell
 * reaches the DOM as text (cards.ts invariant 2).
 */
import { FileSpreadsheet, Link2 } from "lucide-react";

import { Card } from "@/components/ui";

import type { SheetPreviewCard } from "../cards";

type ColumnKind = SheetPreviewCard["columns"][number]["kind"];

/** Column kind → the word a non-technical person reads under the header. */
const KIND_HINT: Readonly<Record<ColumnKind, string>> = {
  url: "Đường link",
  number: "Số",
  date: "Ngày",
  text: "Chữ",
  empty: "Trống",
};

const NUMBER = new Intl.NumberFormat("vi-VN");

export function SheetPreviewView({ card }: { card: SheetPreviewCard }) {
  const linkIndex = card.link_column === null ? -1 : card.columns.findIndex((c) => c.name === card.link_column);
  const more = card.row_count - card.sample_rows.length;
  return (
    <Card className="p-4">
      <section data-testid="card-sheet_preview" data-card="sheet_preview" aria-label={`Xem trước ${card.filename}`}
        className="flex flex-col gap-3">
        <div className="flex flex-wrap items-center gap-2 text-sm">
          <FileSpreadsheet className="h-4 w-4 text-muted" aria-hidden="true" />
          <span className="font-semibold text-ink">{card.filename}</span>
          {card.sheet && <span className="text-muted">· trang tính “{card.sheet}”</span>}
          <span className="text-muted" data-testid="sheet-preview-rows">· {NUMBER.format(card.row_count)} dòng</span>
          {card.sheets.length > 1 && <span className="text-xs text-muted">(file có {card.sheets.length} trang tính)</span>}
        </div>
        {card.link_column && (
          <p className="flex items-center gap-1.5 text-xs text-ink" data-testid="sheet-preview-link-column">
            <Link2 className="h-3.5 w-3.5 text-accent" aria-hidden="true" />
            Em sẽ dùng cột <span className="font-semibold">{card.link_column}</span> làm danh sách link.
          </p>
        )}
        {card.columns.length > 0 && (
          <div className="relative overflow-x-auto rounded-xl border border-line">
            <table className="w-full border-collapse text-left text-xs">
              <caption className="sr-only">
                {card.sample_rows.length} dòng đầu của {card.filename}
              </caption>
              <thead className="bg-card-2">
                <tr>
                  {card.columns.map((col, i) => (
                    <th key={`${col.name}:${i}`} scope="col" data-kind={col.kind}
                      data-link-column={i === linkIndex ? "true" : undefined}
                      className={`border-b border-line px-2 py-1.5 align-bottom font-semibold text-ink ${i === linkIndex ? "bg-accent/10" : ""}`}>
                      <span className="block">{col.name}</span>
                      <span className="block font-normal text-muted">{KIND_HINT[col.kind]}</span>
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {card.sample_rows.map((row, r) => (
                  <tr key={r} className="border-b border-line-soft last:border-b-0">
                    {card.columns.map((col, i) => (
                      <td key={`${col.name}:${i}`}
                        className={`max-w-[14rem] truncate px-2 py-1 text-ink ${i === linkIndex ? "bg-accent/10 text-accent" : ""}`}
                        title={row[i] ?? ""}>
                        {row[i] ?? ""}
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {more > 0 && <p className="text-xs text-muted">… và {NUMBER.format(more)} dòng nữa.</p>}
        <details className="text-xs text-muted" data-testid="sheet-preview-details">
          <summary className="cursor-pointer select-none rounded focus:outline-none focus-visible:ring-2 focus-visible:ring-accent">
            Chi tiết
          </summary>
          <ul className="mt-1 flex flex-col gap-0.5">
            {card.columns.map((col, i) => (
              <li key={`${col.name}:${i}`}>
                {col.name}: {KIND_HINT[col.kind].toLowerCase()} · có dữ liệu {NUMBER.format(col.filled)}/{NUMBER.format(card.row_count)} dòng
              </li>
            ))}
          </ul>
        </details>
      </section>
    </Card>
  );
}
