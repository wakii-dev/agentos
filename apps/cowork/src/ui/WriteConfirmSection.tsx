/**
 * Inbox section "Xác nhận gửi biểu mẫu trên máy" (spec mcp-enablement R-13).
 *
 * The machine has filled a form and stopped before submit. On the web bundle
 * (`decisionMode: "direct"`) the person answers here; on the desktop the main
 * window may only ask the host to open its own decision window (B-P0-5), so no
 * answer button exists in it.
 */
import { useCallback, useEffect, useRef, useState } from "react";

import { Button, ErrorNote } from "@/components/ui";

import { ApiError, type Transport } from "../api";
import {
  type WriteConfirmationRow,
  type WriteDecision,
  describeWriteDecisionError,
  standingFor,
  toWriteConfirmationRows,
} from "../writeConfirm";
import { StandingCheckbox, WriteConfirmSummary } from "./WriteConfirmSummary";

const errorCode = (e: unknown): unknown => (e instanceof ApiError ? `status_${e.status}` : e);

function WriteConfirmRow({ row, transport, onDecided, onError }: {
  row: WriteConfirmationRow;
  transport: Transport;
  onDecided: () => void;
  onError: (message: string) => void;
}) {
  const [standing, setStanding] = useState(false);
  const [busy, setBusy] = useState(false);
  const id = row.confirmation_id;
  const title = `${row.summary.workflow_name} · ${row.summary.step_name}`;

  const decide = (decision: WriteDecision) => {
    setBusy(true);
    transport
      .decideWriteConfirmation(id, decision, standingFor(row, decision, standing))
      .then(onDecided)
      .catch((e: unknown) => onError(describeWriteDecisionError(errorCode(e))))
      .finally(() => setBusy(false));
  };

  return (
    <div data-testid={`write-confirm-row-${id}`} data-confirmation-id={id}
      className="flex flex-col gap-2 rounded-xl border border-line-soft bg-card-2 p-3">
      <WriteConfirmSummary row={row} />
      {transport.decisionMode === "native_window" ? (
        <div>
          <Button variant="ghost" className="px-3 py-1 text-xs" data-testid={`write-confirm-review-${id}`}
            aria-label={`Mở cửa sổ xác nhận: ${title}`}
            onClick={() => void transport.reviewWriteConfirmation(id)
              .catch((e: unknown) => onError(`Không mở được cửa sổ xác nhận: ${String(e)}`))}>
            Mở cửa sổ xác nhận
          </Button>
        </div>
      ) : (
        <>
          <StandingCheckbox row={row} checked={standing} onChange={setStanding} testId={`write-confirm-standing-${id}`} />
          <div className="flex gap-2">
            <Button className="px-3 py-1 text-xs" data-testid={`write-confirm-accept-${id}`} disabled={busy}
              aria-label={`Xác nhận gửi biểu mẫu: ${title}`} onClick={() => decide("confirm")}>Xác nhận</Button>
            <Button variant="danger" className="px-3 py-1 text-xs" data-testid={`write-confirm-cancel-${id}`} disabled={busy}
              aria-label={`Huỷ gửi biểu mẫu: ${title}`} onClick={() => decide("cancel")}>Huỷ</Button>
          </div>
        </>
      )}
    </div>
  );
}

export function WriteConfirmSection({ transport, active, refreshKey }: {
  transport: Transport;
  /** Signed in — nothing to read otherwise. */
  active: boolean;
  /** Inbox reads so far (0 = none yet); each bump re-reads, so both lists move together. */
  refreshKey: number;
}) {
  const [rows, setRows] = useState<WriteConfirmationRow[] | null>(null);
  const [error, setError] = useState("");
  const generation = useRef(0);

  const load = useCallback(() => {
    if (!active) return;
    const mine = ++generation.current;
    transport
      .writeConfirmations("pending")
      .then((value) => {
        if (mine !== generation.current) return;
        // The list asked for `pending`; a row that is no longer pending is not a question.
        setRows(toWriteConfirmationRows(value).filter((row) => row.status === "pending"));
        setError("");
      })
      .catch((e: unknown) => {
        if (mine !== generation.current) return;
        setError(e instanceof ApiError
          ? `Không đọc được biểu mẫu chờ xác nhận (${e.status}).`
          : `Không đọc được biểu mẫu chờ xác nhận: ${String(e)}`);
      });
  }, [active, transport]);

  // The inbox is the one trigger: read once per inbox refresh, never on our own
  // mount as well (that would be two reads for one refresh).
  const seen = useRef(0);
  useEffect(() => {
    if (refreshKey === seen.current) return;
    seen.current = refreshKey;
    load();
  }, [load, refreshKey]);
  useEffect(() => {
    if (!active) setRows(null);
  }, [active]);

  if (!active) return null;
  return (
    <section data-testid="write-confirms" aria-labelledby="write-confirms-heading" className="flex flex-col gap-2">
      <h3 id="write-confirms-heading" className="text-sm font-semibold text-ink">Xác nhận gửi biểu mẫu trên máy</h3>
      {error && <div data-testid="write-confirms-error"><ErrorNote message={error} /></div>}
      {rows && rows.length === 0 && (
        <p data-testid="write-confirms-empty" className="text-xs text-muted">Không có biểu mẫu nào chờ xác nhận.</p>
      )}
      {rows?.map((row) => (
        <WriteConfirmRow key={row.confirmation_id} row={row} transport={transport}
          onDecided={() => { setError(""); load(); }} onError={setError} />
      ))}
    </section>
  );
}
