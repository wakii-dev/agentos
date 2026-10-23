/**
 * "Phiên dạy của tôi" (spec teach-recorded-workflow-e2e R-1): the caller's own
 * sessions (`GET /teach?mine=1` — owner-filtered even for an admin), so a
 * session started in the Portal can be continued here by id.
 */
import { useEffect, useState } from "react";
import { History } from "lucide-react";

import { Button, Card, ErrorNote } from "@/components/ui";

import { teachSessionsMine } from "../ipc";
import { type TeachSessionSummary, readTeachSessionPage } from "../teachLive";

export function TeachSessionList({ onOpen }: { onOpen: (sessionId: string) => void }) {
  const [rows, setRows] = useState<TeachSessionSummary[] | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    let live = true;
    void teachSessionsMine()
      .then((payload) => live && setRows(readTeachSessionPage(payload)))
      .catch((e: unknown) => live && setError(String(e)));
    return () => {
      live = false;
    };
  }, []);

  return (
    <Card>
      <div className="flex items-center gap-2">
        <History className="h-4 w-4 text-accent" aria-hidden="true" />
        <h3 className="text-sm font-semibold text-ink">Phiên dạy của tôi</h3>
      </div>
      {error && <div className="mt-2"><ErrorNote message={`Không tải được danh sách phiên: ${error}`} /></div>}
      {rows !== null && rows.length === 0 && (
        <p className="mt-2 text-xs text-muted" data-testid="teach-sessions-empty">Chưa có phiên dạy nào.</p>
      )}
      {rows !== null && rows.length > 0 && (
        <ul className="mt-2 flex flex-col gap-1.5" data-testid="teach-sessions">
          {rows.map((row) => (
            <li key={row.session_id} className="flex items-center justify-between gap-2 rounded-xl border border-line bg-card-2 px-3 py-2">
              <span className="min-w-0 truncate text-sm text-ink">
                {row.name || row.session_id}
                <span className="ml-2 text-xs text-muted">{row.phase}</span>
              </span>
              <Button variant="ghost" className="px-3 py-1 text-xs" data-testid={`teach-open-${row.session_id}`}
                onClick={() => onOpen(row.session_id)}>
                Mở
              </Button>
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}
