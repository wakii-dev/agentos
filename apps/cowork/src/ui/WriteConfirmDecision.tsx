/**
 * The host decision window in write-confirmation mode (spec mcp-enablement R-13,
 * B-P0-5): the ONLY desktop surface that can answer "may this machine submit
 * this form?". The row is the one the host fetched and emitted, never one
 * handed over by the chat window.
 */
import { useState } from "react";
import { ShieldCheck } from "lucide-react";

import { Button, Card, ErrorNote } from "@/components/ui";

import { writeConfirmDecisionFromHostWindow } from "../ipc";
import {
  type WriteConfirmationRow,
  type WriteDecision,
  describeWriteDecisionError,
  standingFor,
} from "../writeConfirm";
import { StandingCheckbox, WriteConfirmSummary } from "./WriteConfirmSummary";

export function WriteConfirmDecision({ row, invalid }: {
  row: WriteConfirmationRow | null;
  /** The host sent something this window cannot read. */
  invalid: boolean;
}) {
  const [standing, setStanding] = useState(false);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const decide = (decision: WriteDecision) => {
    if (!row) return;
    setBusy(true);
    void writeConfirmDecisionFromHostWindow(row.confirmation_id, decision, standingFor(row, decision, standing))
      .then(async () => {
        const { getCurrentWindow } = await import("@tauri-apps/api/window");
        await getCurrentWindow().close();
      })
      .catch((e: unknown) => setError(describeWriteDecisionError(e)))
      .finally(() => setBusy(false));
  };

  return (
    <main className="min-h-screen bg-bg p-5">
      <Card>
        <h1 className="flex items-center gap-2 text-lg font-semibold text-ink">
          <ShieldCheck className="h-5 w-5 text-accent" aria-hidden="true" />Xác nhận gửi biểu mẫu trên máy
        </h1>
        {invalid && <div className="mt-3"><ErrorNote message="Không đọc được biểu mẫu này." /></div>}
        {row && (
          <div data-testid="write-decision-row" className="mt-3 flex flex-col gap-3">
            <WriteConfirmSummary row={row} />
            <StandingCheckbox row={row} checked={standing} onChange={setStanding} testId="write-decision-standing" />
          </div>
        )}
        {error && <div className="mt-3"><ErrorNote message={error} /></div>}
        <div className="mt-4 flex gap-2">
          <Button data-testid="write-decision-accept" disabled={!row || busy} onClick={() => decide("confirm")}>Xác nhận</Button>
          <Button variant="danger" data-testid="write-decision-cancel" disabled={!row || busy} onClick={() => decide("cancel")}>Huỷ</Button>
        </div>
      </Card>
    </main>
  );
}
