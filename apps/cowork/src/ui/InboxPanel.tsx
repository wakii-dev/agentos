/** The manager's inbox ("Phiếu chờ duyệt") on the ui-v2 primitives. */
import { useCallback, useEffect, useRef, useState } from "react";
import { Inbox as InboxIcon, RefreshCw } from "lucide-react";

import { Badge, Button, Card, ErrorNote } from "@/components/ui";

import { ApiError, type Transport } from "../api";
import type { DecisionStatus } from "../cards";
import { type ApprovalRow, managerOf, toApprovalRows } from "../inbox";
import { describeDecisionError, describeReviewError } from "../session";
import { WriteConfirmSection } from "./WriteConfirmSection";

export interface InboxHandle {
  refresh(): void;
}

export function InboxPanel({ transport, active, onDecided, register }: {
  transport: Transport;
  /** Signed in — nothing to read otherwise. */
  active: boolean;
  onDecided: (row: ApprovalRow, status: DecisionStatus) => void;
  register: (handle: InboxHandle) => void;
}) {
  const [rows, setRows] = useState<ApprovalRow[] | null>(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  // Bumped on every refresh so the write-confirmation section re-reads with the inbox.
  const [tick, setTick] = useState(0);
  // Overlapping refreshes (sign-in, button, after a decision): only the LATEST
  // read may land, so an older list never overwrites a newer one.
  const generation = useRef(0);

  const refresh = useCallback(() => {
    if (!active) {
      setRows(null);
      return;
    }
    const mine = ++generation.current;
    setTick((n) => n + 1);
    setLoading(true);
    transport
      .approvals("pending")
      .then((value) => {
        if (mine !== generation.current) return;
        setRows(toApprovalRows(value));
        setError("");
      })
      .catch((e: unknown) => {
        if (mine !== generation.current) return;
        setError(e instanceof ApiError ? `Không đọc được danh sách duyệt (${e.status}).` : `Không đọc được danh sách duyệt: ${String(e)}`);
      })
      .finally(() => {
        if (mine === generation.current) setLoading(false);
      });
  }, [active, transport]);

  useEffect(() => register({ refresh }), [refresh, register]);
  useEffect(() => refresh(), [refresh]);

  const review = (row: ApprovalRow) => {
    void transport.review(row.approval_id).catch((e: unknown) => {
      if (!String(e).includes("approval_not_pending")) return setError(describeReviewError(e));
      // Decided elsewhere since this list was read.
      setRows((all) => all?.filter((r) => r.approval_id !== row.approval_id) ?? null);
      refresh();
    });
  };

  const decide = (row: ApprovalRow, status: DecisionStatus) => {
    transport
      .decide(row.approval_id, status)
      .then(() => {
        onDecided(row, status);
        refresh();
      })
      .catch((e: unknown) => setError(describeDecisionError(e instanceof ApiError ? `status_${e.status}` : e)));
  };

  return (
    <Card className="p-4">
      <div data-testid="inbox" className="flex flex-col gap-3">
        <div className="flex items-center justify-between gap-2">
          <h2 className="flex items-center gap-2 text-sm font-semibold text-ink">
            <InboxIcon className="h-4 w-4 text-accent" aria-hidden="true" />Phiếu chờ duyệt
            {rows && rows.length > 0 && <Badge className="bg-accent/10 text-accent">{rows.length}</Badge>}
          </h2>
          <Button variant="ghost" className="px-2.5 py-1 text-xs" data-testid="inbox-refresh"
            aria-label="Tải lại danh sách phiếu chờ duyệt" disabled={!active || loading} onClick={refresh}>
            <RefreshCw className={loading ? "h-3.5 w-3.5 animate-spin" : "h-3.5 w-3.5"} aria-hidden="true" />Tải lại
          </Button>
        </div>
        {error && <div data-testid="inbox-error"><ErrorNote message={error} /></div>}
        {!active && <p className="text-xs text-muted">Đăng nhập để xem phiếu chờ duyệt.</p>}
        {active && rows && rows.length === 0 && (
          <p data-testid="inbox-empty" className="text-xs text-muted">Không có phiếu nào chờ duyệt.</p>
        )}
        {rows?.map((row) => {
          const manager = managerOf(row);
          return (
            <div key={row.approval_id} data-testid={`inbox-row-${row.approval_id}`}
              data-approval-id={row.approval_id} data-run-id={row.run_id}
              className="rounded-xl border border-line-soft bg-card-2 p-3">
              <p className="text-sm font-medium text-ink">
                {typeof row.payload.summary === "string" ? row.payload.summary : `Ca làm ${row.run_id}`}
              </p>
              {/* A role code or a step id is not for a person to read: only a name is shown. */}
              {(manager?.display_name ?? manager?.username) && (
                <p className="mt-0.5 text-xs text-muted">Người duyệt: {manager?.display_name ?? manager?.username}</p>
              )}
              <div className="mt-2 flex gap-2">
                {transport.decisionMode === "native_window" ? (
                  <Button variant="ghost" className="px-3 py-1 text-xs" data-testid={`inbox-review-${row.approval_id}`}
                    onClick={() => review(row)}>
                    Mở phiếu duyệt
                  </Button>
                ) : (
                  <>
                    <Button className="px-3 py-1 text-xs" data-testid={`inbox-accept-${row.approval_id}`} onClick={() => decide(row, "approved")}>Duyệt</Button>
                    <Button variant="danger" className="px-3 py-1 text-xs" data-testid={`inbox-reject-${row.approval_id}`} onClick={() => decide(row, "rejected")}>Từ chối</Button>
                  </>
                )}
              </div>
            </div>
          );
        })}
        <WriteConfirmSection transport={transport} active={active} refreshKey={tick} />
      </div>
    </Card>
  );
}
