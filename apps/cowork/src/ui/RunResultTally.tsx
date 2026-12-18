/** The line over a result table that answers "how did it go" before the rows do (#3300). */
import type { RunResultTable } from "../cards";

const NUMBER = new Intl.NumberFormat("vi-VN");

/** More kinds than this is a list, not a summary. */
const TALLY_MAX = 5;

/**
 * How many rows ended in each declared outcome, e.g. "Đã xong 1 · Cần sửa 3": counted on the
 * first column whose every cell has a declared label. `null` when the card holds only some of
 * the rows (a count of a part would read as the whole) or no column is such a one.
 */
export function outcomeTally(table: RunResultTable): { column: string; counts: { label: string; count: number }[] } | null {
  if (table.rows.length < 2 || table.row_count !== table.rows.length) return null;
  for (const [index, column] of table.columns.entries()) {
    const labels = table.value_labels?.[column];
    if (!labels || !table.rows.every((row) => Object.prototype.hasOwnProperty.call(labels, String(row[index])))) continue;
    const counts = new Map<string, number>();
    for (const row of table.rows) {
      const label = labels[String(row[index])]!;
      counts.set(label, (counts.get(label) ?? 0) + 1);
    }
    if (counts.size <= TALLY_MAX) {
      return { column: table.column_labels?.[index] || column, counts: [...counts].map(([label, count]) => ({ label, count })) };
    }
  }
  return null;
}

export function RunResultTally({ table }: { table: RunResultTable }) {
  const tally = outcomeTally(table);
  if (!tally) return null;
  return (
    <p className="flex flex-wrap gap-x-4 gap-y-1 text-sm text-ink" data-testid="run-results-tally">
      {/* Named: the first labelled column may be a category, not an outcome. */}
      <span className="text-muted">{tally.column}</span>
      {tally.counts.map(({ label, count }) => (
        <span key={label}>{label}: <span className="font-semibold tabular-nums">{NUMBER.format(count)}</span></span>
      ))}
    </p>
  );
}
