/**
 * What the person is consenting to (spec mcp-enablement R-13): workflow · step,
 * the site, the machine, EVERY filled field and when the machine stops waiting.
 * Shared by the inbox row and the host decision window so both read the same.
 */
import { Laptop } from "lucide-react";

import { type WriteConfirmationRow, expiryLabel, fieldDisplayValue } from "../writeConfirm";

export function WriteConfirmSummary({ row }: { row: WriteConfirmationRow }) {
  const s = row.summary;
  const id = row.confirmation_id;
  return (
    <div className="flex flex-col gap-1.5">
      <p className="text-sm font-medium text-ink">{s.workflow_name} · {s.step_name}</p>
      <p className="text-xs text-muted">
        Trang <span data-testid={`write-confirm-origin-${id}`} className="font-medium text-ink">{s.origin}</span>
        {" · "}
        <Laptop className="inline h-3.5 w-3.5 align-[-2px]" aria-hidden="true" />{" "}
        máy <span className="font-medium text-ink">{row.device_name || row.device_id}</span>
      </p>
      <div className="relative overflow-x-auto">
        <table className="w-full text-left text-xs">
          <caption className="sr-only">Các ô máy đã điền trong biểu mẫu</caption>
          <thead>
            <tr className="border-b border-line text-muted">
              <th scope="col" className="py-1 pr-3 font-medium">Ô</th>
              <th scope="col" className="py-1 font-medium">Giá trị đã điền</th>
            </tr>
          </thead>
          <tbody>
            {s.fields.map((f) => (
              <tr key={f.seq} data-testid={`write-confirm-field-${id}-${f.seq}`} className="border-b border-line-soft">
                <th scope="row" className="py-1 pr-3 font-normal text-muted">{f.label}</th>
                <td className={f.sensitive || f.value === null ? "py-1 text-muted" : "py-1 text-ink"}>
                  {fieldDisplayValue(f)}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="text-xs text-muted">{expiryLabel(row.expires_at)}</p>
    </div>
  );
}

/** "Tự duyệt các lần sau…" — rendered only when the tenant offers it for this row. */
export function StandingCheckbox({ row, checked, onChange, testId }: {
  row: WriteConfirmationRow;
  checked: boolean;
  onChange: (checked: boolean) => void;
  testId: string;
}) {
  if (!row.standing_allowed) return null;
  const inputId = `${testId}-input`;
  return (
    <label htmlFor={inputId} className="flex items-center gap-2 text-xs text-ink">
      <input id={inputId} data-testid={testId} type="checkbox" className="h-4 w-4 accent-accent"
        checked={checked} onChange={(e) => onChange(e.target.checked)} />
      Tự duyệt các lần sau cho quy trình này
    </label>
  );
}
