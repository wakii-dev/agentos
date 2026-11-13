/**
 * The host-owned decision window (`?window=approval`, B-P0-5): the ONLY surface
 * that can send a decision. The row it shows is fetched by the host, never
 * passed in by the chat window. It serves three kinds of question: an approval
 * ([`REVIEW_EVENT`]), a device write confirmation ([`WRITE_REVIEW_EVENT`],
 * spec mcp-enablement R-13) and a site read grant ([`SITE_GRANT_REVIEW_EVENT`],
 * spec cowork-sheet-row-enrich Q1) — whichever the host emitted last is shown.
 */
import { useEffect, useState } from "react";
import { ShieldCheck } from "lucide-react";

import { Badge, Button, Card, ErrorNote } from "@/components/ui";

import type { DecisionStatus } from "../cards";
import { type ApprovalRow, managerOf, toApprovalRow } from "../inbox";
import { decisionFromHostWindow, onReviewPayload, onWriteReviewPayload } from "../ipc";
import { type SiteGrantPrompt, onSiteGrantReviewPayload } from "../ipcSiteGrant";
import { describeDecisionError } from "../session";
import { type WriteConfirmationRow, toWriteConfirmationRow } from "../writeConfirm";
import { SiteGrantDecision } from "./SiteGrantDecision";
import { WriteConfirmDecision } from "./WriteConfirmDecision";

export function DecisionView() {
  const [row, setRow] = useState<ApprovalRow | null>(null);
  const [invalid, setInvalid] = useState(false);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [write, setWrite] = useState<{ row: WriteConfirmationRow | null } | null>(null);
  const [site, setSite] = useState<{ prompt: SiteGrantPrompt | null } | null>(null);

  useEffect(() => {
    void onReviewPayload((payload) => {
      const parsed = toApprovalRow(payload);
      setWrite(null);
      setSite(null);
      setInvalid(!parsed);
      setRow(parsed);
      setError("");
    });
    void onWriteReviewPayload((payload) => {
      setSite(null);
      setWrite({ row: toWriteConfirmationRow(payload) });
    });
    // Caught: outside the host (unit lanes) there is no event bus to listen on.
    onSiteGrantReviewPayload((prompt) => {
      setWrite(null);
      setSite({ prompt });
    }).catch(() => undefined);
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

  if (site) {
    return <SiteGrantDecision key={site.prompt?.requestId ?? "invalid"} prompt={site.prompt} />;
  }
  if (write) {
    // Keyed by id so a second question never inherits the first one's checkbox.
    return <WriteConfirmDecision key={write.row?.confirmation_id ?? "invalid"} row={write.row} invalid={!write.row} />;
  }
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
