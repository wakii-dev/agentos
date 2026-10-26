/**
 * "Trang web Cowork được phép đọc" — inside "Máy này" (spec
 * cowork-sheet-row-enrich R-5: a site read grant can be taken back here).
 *
 * Lists the person's own live read grants and offers **Thu hồi** per row, with
 * one confirm step. Revoking only reduces what Cowork may do (the server
 * re-signs the machine's rules), so it is not a decision and needs no host
 * window: next time a job needs the site, Cowork asks again.
 */
import { useCallback, useEffect, useRef, useState } from "react";
import { Globe } from "lucide-react";

import { Button, Card, ErrorNote, Spinner } from "@/components/ui";

import {
  type SiteGrant,
  SiteGrantError,
  grantedDate,
  inDesktopHost,
  siteGrantRevoke,
  siteGrantsList,
  siteHost,
} from "../ipcSiteGrant";

const messageOf = (e: unknown, fallback: string) => (e instanceof SiteGrantError ? e.message : fallback);

function GrantRow({ grant, confirming, busy, onAsk, onCancel, onRevoke }: {
  grant: SiteGrant;
  confirming: boolean;
  busy: boolean;
  onAsk: () => void;
  onCancel: () => void;
  onRevoke: () => void;
}) {
  const host = siteHost(grant.origin);
  const date = grantedDate(grant.grantedAt);
  // The shared Button takes no ref, so focus moves through its wrapper.
  const confirmRef = useRef<HTMLDivElement>(null);
  const askRef = useRef<HTMLDivElement>(null);
  const wasConfirming = useRef(false);

  // Focus follows the question: onto "Thu hồi" when it opens, back when it closes.
  useEffect(() => {
    const target = confirming ? confirmRef.current : wasConfirming.current ? askRef.current : null;
    target?.querySelector("button")?.focus();
    wasConfirming.current = confirming;
  }, [confirming]);

  return (
    <li data-testid={`site-grant-${grant.grantId}`}
      className="flex flex-col gap-2 rounded-xl border border-line bg-card-2 px-3 py-2">
      <div className="flex items-center justify-between gap-3">
        <div className="min-w-0">
          <p className="truncate text-sm font-medium text-ink">{host}</p>
          {date && <p className="text-xs text-muted">Cho phép từ ngày {date}</p>}
        </div>
        {!confirming && (
          <div ref={askRef}><Button variant="ghost" className="px-3 py-1 text-xs" disabled={busy}
            data-testid={`site-grant-revoke-${grant.grantId}`}
            aria-label={`Thu hồi quyền đọc ${host}`} onClick={onAsk}>
            Thu hồi
          </Button></div>
        )}
      </div>
      {confirming && (
        <div role="group" aria-label={`Xác nhận thu hồi quyền đọc ${host}`}
          data-testid={`site-grant-confirm-${grant.grantId}`} className="flex flex-col gap-2">
          <p className="text-xs text-ink">
            Thu hồi quyền đọc {host}? Lần sau Cowork sẽ hỏi lại trước khi mở trang này.
          </p>
          <div ref={confirmRef} className="flex gap-2">
            <Button variant="danger" className="px-3 py-1 text-xs" disabled={busy}
              data-testid={`site-grant-confirm-yes-${grant.grantId}`} onClick={onRevoke}>
              Thu hồi
            </Button>
            <Button variant="ghost" className="px-3 py-1 text-xs" disabled={busy}
              data-testid={`site-grant-confirm-no-${grant.grantId}`} onClick={onCancel}>
              Huỷ
            </Button>
          </div>
        </div>
      )}
    </li>
  );
}

export function SiteGrantsSection() {
  const [grants, setGrants] = useState<SiteGrant[] | null>(null);
  const [loadError, setLoadError] = useState("");
  const [actionError, setActionError] = useState("");
  const [note, setNote] = useState("");
  const [confirming, setConfirming] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const generation = useRef(0);
  const host = inDesktopHost();

  const load = useCallback(() => {
    const mine = ++generation.current;
    setLoadError("");
    siteGrantsList()
      .then((rows) => {
        if (mine === generation.current) setGrants(rows);
      })
      .catch((e: unknown) => {
        if (mine !== generation.current) return;
        setGrants(null);
        setLoadError(messageOf(e, "Chưa tải được danh sách trang web. Anh chị thử lại sau."));
      });
  }, []);

  useEffect(() => {
    if (host) load();
  }, [host, load]);

  // Outside the desktop host there is no machine to have granted anything.
  if (!host) return null;

  const revoke = (grant: SiteGrant) => {
    setBusy(true);
    setActionError("");
    setNote("");
    siteGrantRevoke(grant.grantId)
      .then(() => setNote(`Đã thu hồi quyền đọc ${siteHost(grant.origin)}.`))
      .catch((e: unknown) => setActionError(messageOf(e, "Chưa thu hồi được. Anh chị thử lại sau.")))
      .finally(() => {
        setBusy(false);
        setConfirming(null);
        // Re-read either way: an "already revoked" answer also means the row is gone.
        load();
      });
  };

  return (
    <Card>
      <section data-testid="site-grants" aria-labelledby="site-grants-heading" className="flex flex-col gap-3">
        <div className="flex items-center gap-2">
          <Globe className="h-4 w-4 text-accent" aria-hidden="true" />
          <h3 id="site-grants-heading" className="text-sm font-semibold text-ink">Trang web Cowork được phép đọc</h3>
        </div>
        {grants === null && !loadError && <Spinner label="Đang tải danh sách trang web…" />}
        {loadError && (
          <div data-testid="site-grants-error" className="flex flex-col gap-2">
            <ErrorNote message={loadError} />
            <div>
              <Button variant="ghost" className="px-3 py-1 text-xs" data-testid="site-grants-retry" onClick={load}>
                Thử lại
              </Button>
            </div>
          </div>
        )}
        {grants && grants.length === 0 && (
          <p data-testid="site-grants-empty" className="text-xs text-muted">
            Chưa cho phép trang nào. Khi một việc cần đọc trang web, Cowork sẽ hỏi anh chị.
          </p>
        )}
        {grants && grants.length > 0 && (
          <ul className="flex flex-col gap-2" aria-label="Các trang web Cowork được phép đọc">
            {grants.map((grant) => (
              <GrantRow key={grant.grantId} grant={grant} busy={busy}
                confirming={confirming === grant.grantId}
                onAsk={() => { setConfirming(grant.grantId); setNote(""); setActionError(""); }}
                onCancel={() => setConfirming(null)}
                onRevoke={() => revoke(grant)} />
            ))}
          </ul>
        )}
        {note && <p className="text-xs text-muted" role="status" data-testid="site-grants-note">{note}</p>}
        {actionError && <div data-testid="site-grants-action-error"><ErrorNote message={actionError} /></div>}
      </section>
    </Card>
  );
}
