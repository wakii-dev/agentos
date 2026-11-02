/** XLSX/CSV → tab trang tính + bảng cuộn; phần bị cắt (dòng/cột/sheet) được nói rõ. */
import { useState, type KeyboardEvent } from "react";
import { cn } from "@/lib/format";
import { t } from "@/lib/i18n";
import type { SheetsModel } from "@/lib/artifactPreview/parseSheets";
import { PREVIEW_MSG } from "./messages";

export function SheetsPreview({ model }: { model: SheetsModel }) {
  const [active, setActive] = useState(0);
  const sheets = model.sheets;
  const sheet = sheets[Math.min(active, sheets.length - 1)];
  const onKey = (e: KeyboardEvent<HTMLButtonElement>) => {
    const delta = e.key === "ArrowRight" ? 1 : e.key === "ArrowLeft" ? -1 : 0;
    if (!delta) return;
    e.preventDefault();
    const next = (active + delta + sheets.length) % sheets.length;
    setActive(next);
    document.getElementById(`sheet-tab-${next}`)?.focus();
  };
  const [header, ...body] = sheet.rows;
  return (
    <div className="flex flex-col gap-3">
      {sheets.length > 1 && (
        <div role="tablist" aria-label={t(PREVIEW_MSG.sheetTabs)} className="flex flex-wrap gap-1 border-b border-line">
          {sheets.map((s, i) => (
            <button key={i} id={`sheet-tab-${i}`} type="button" role="tab" aria-selected={i === active}
              aria-controls="sheet-panel" tabIndex={i === active ? 0 : -1} onClick={() => setActive(i)} onKeyDown={onKey}
              data-i18n="user-content"
              className={cn("rounded-t-lg px-3 py-1.5 text-sm focus:outline-none focus-visible:ring-2 focus-visible:ring-accent",
                i === active ? "border-b-2 border-accent font-semibold text-ink" : "text-muted hover:text-ink")}>
              {s.name || `#${i + 1}`}
            </button>
          ))}
        </div>
      )}
      <div id="sheet-panel" role={sheets.length > 1 ? "tabpanel" : undefined}
        aria-labelledby={sheets.length > 1 ? `sheet-tab-${active}` : undefined}>
        {sheet.rows.length === 0 ? (
          <p className="text-sm text-muted">{t(PREVIEW_MSG.emptySheet)}</p>
        ) : (
          <div className="scrollbar-ui max-h-[60vh] overflow-auto rounded-xl border border-line" tabIndex={0}>
            <table className="w-full border-collapse text-xs" data-i18n="user-content">
              <thead className="sticky top-0 bg-card-2">
                <tr>
                  {header.map((cell, c) => (
                    <th key={c} scope="col" className="whitespace-nowrap border-b border-line px-2 py-1.5 text-left font-semibold text-ink">{cell}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {body.map((row, r) => (
                  <tr key={r} className="border-b border-line last:border-0">
                    {row.map((cell, c) => <td key={c} className="whitespace-nowrap px-2 py-1 text-ink">{cell}</td>)}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        <ul className="mt-2 flex flex-col gap-0.5 text-xs text-status-warn">
          {sheet.hiddenRows > 0 && <li>{t(PREVIEW_MSG.hiddenRows, { count: sheet.hiddenRows })}</li>}
          {sheet.hiddenCols > 0 && <li>{t(PREVIEW_MSG.hiddenCols, { count: sheet.hiddenCols })}</li>}
          {model.hiddenSheets > 0 && <li>{t(PREVIEW_MSG.hiddenSheets, { count: model.hiddenSheets })}</li>}
        </ul>
      </div>
    </div>
  );
}
