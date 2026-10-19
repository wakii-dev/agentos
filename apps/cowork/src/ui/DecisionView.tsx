/**
 * The host-owned decision window (`?window=approval`, B-P0-5): the ONLY surface
 * that can send a decision. The row it shows is fetched by the host, never
 * passed in by the chat window.
 */
import { useEffect, useState } from "react";
import { ShieldCheck } from "lucide-react";

import { Badge, Button, Card, ErrorNote } from "@/components/ui";

import type { DecisionStatus } from "../cards";
import { type ApprovalRow, managerOf, toApprovalRow } from "../inbox";
import { decisionFromHostWindow, onReviewPayload } from "../ipc";
import { describeDecisionError } from "../session";

export function DecisionView() {
  const [row, setRow] = useState<ApprovalRow | null>(null);
  const [invalid, setInvalid] = useState(false);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    void onReviewPayload((payload) => {
      const parsed = toApprovalRow(payload);
      setInvalid(!parsed);
      setRow(parsed);
      setError("");
    });
  }, []);

  const decide = (status: DecisionStatus) => {
    if (!row) return;
    setBusy(true);
    void decisionFromHostWindow(row.approval_id, status)
      .then(async () => {
        const { getCurrentWindow } = await import("@tauri-apps/api/window");
        await getCurrentWindow().close();
      })
      .catch((e: unknown) => setError(describeDecisionError(e)))
      .finally(() => setBusy(false));
  };

  const manager = row ? managerOf(row) : null;
  return (
    <main className="min-h-screen bg-bg p-5">
      <Card>
        <h1 className="flex items-center gap-2 text-lg font-semibold text-ink">
          <ShieldCheck className="h-5 w-5 text-accent" aria-hidden="true" />Phiếu chờ duyệt
        </h1>
        {!row && !invalid && <p className="mt-3 text-sm text-muted">Đang chờ dữ liệu từ ứng dụng…</p>}
        {invalid && <div className="mt-3"><ErrorNote message="Không đọc được phiếu này." /></div>}
        {row && (
          <div data-testid="decision-row" className="mt-3 flex flex-col gap-2 text-sm">
            <p className="font-medium text-ink">
              {typeof row.payload.summary === "string" ? row.payload.summary : `Ca làm ${row.run_id}`}
            </p>
            <p className="text-muted">
              Người duyệt: <span className="text-ink">{manager?.display_name ?? manager?.username ?? row.approver_role}</span>
              {manager && <Badge className="ml-2 bg-card-2 text-muted">nguồn: {manager.source}</Badge>}
            </p>
            <p className="text-xs text-muted">{row.approval_id} · bước {row.step_id}</p>
          </div>
        )}
        {error && <div className="mt-3"><ErrorNote message={error} /></div>}
        <div className="mt-4 flex gap-2">
          <Button data-testid="decision-accept" disabled={!row || busy} onClick={() => decide("approved")}>Duyệt</Button>
          <Button variant="danger" data-testid="decision-reject" disabled={!row || busy} onClick={() => decide("rejected")}>Từ chối</Button>
        </div>
      </Card>
    </main>
  );
}
