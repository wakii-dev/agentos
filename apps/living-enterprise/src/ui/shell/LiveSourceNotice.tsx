/**
 * Why a Live figure is N/A (LIVEFIX): one calm line per source the platform refused or could not give, e.g.
 * "Không có quyền xem chỉ số chi phí và giá trị". The header shows a compact chip, Settings the full list.
 * Both read the per-source issues of adapters/liveSources.ts and render nothing while every source reads.
 */
import { t, useLocale } from "@/i18n";
import { Chip } from "@/ui/common";
import { SOURCE_MSG, issueRows, useLiveSources } from "@/adapters/liveSources";

/** Header chip: the reason itself when one source is N/A, a count (reasons in the tooltip) when several are. */
export function LiveSourceNotice() {
  useLocale();
  const issues = useLiveSources((s) => s.issues);
  const rows = issueRows(issues);
  if (rows.length === 0) return null;
  const text = rows.length === 1 ? rows[0].text : t(SOURCE_MSG.several, { n: rows.length });
  return (
    <Chip tone="idle" className="min-w-0 max-w-[18rem]" testId="live-source-notice">
      <span className="truncate" title={rows.map((r) => r.text).join("\n")}>{text}</span>
    </Chip>
  );
}

/** Settings: every reason, one line each. */
export function LiveSourceList() {
  useLocale();
  const rows = issueRows(useLiveSources((s) => s.issues));
  if (rows.length === 0) return null;
  return (
    <ul className="space-y-0.5 text-ink-2" data-testid="live-source-list">
      {rows.map((r) => <li key={r.source} data-testid={`live-source-${r.source}`}>{r.text}</li>)}
    </ul>
  );
}
