/**
 * PermissionRequest — the `permission_request` card (cowork-sheet-row-enrich
 * R-5, §Design "Registry thẻ"): Cowork needs the person's leave to open a site
 * in their own Chrome.
 *
 * The card never decides. "Xem và cho phép" asks the HOST to open its native
 * approval window (`site_grant_review`, ADR-0059: the decision lives with the
 * host, not in a webview a page could script); the card only listens for the
 * host's word (`onSiteGrantDecided`) and says what happened. What and why come
 * first in one sentence, then what Cowork will NOT do; the request id, level and
 * scope are details.
 */
import { useEffect, useState } from "react";
import { CheckCircle2, ShieldQuestion } from "lucide-react";

import { Badge, Button, Card, ErrorNote } from "@/components/ui";

import type { PermissionRequestCard } from "../cards";
import { isDesktopHost } from "../ipc";
import { onSiteGrantDecided, siteGrantReview } from "../ipcSiteGrant";

/** `https://www.facebook.com` → `www.facebook.com` — the host is what a person recognises. */
export function originHost(origin: string): string {
  return origin.replace(/^https?:\/\//, "");
}

type Decision = "waiting" | "granted" | "denied";

export function PermissionRequestView({ card }: { card: PermissionRequestCard }) {
  const [decision, setDecision] = useState<Decision>("waiting");
  const [opening, setOpening] = useState(false);
  const [error, setError] = useState("");
  const desktop = isDesktopHost();

  useEffect(() => {
    if (!desktop) return undefined;
    let unlisten: (() => void) | null = null;
    let gone = false;
    void onSiteGrantDecided((event) => {
      // The host answers per request; a grant for the same site from another
      // door (e.g. the plan card's step) settles this card too.
      if (event.requestId !== card.request_id && event.origin !== card.origin) return;
      setDecision(event.granted ? "granted" : "denied");
      setOpening(false);
    })
      .then((stop) => (gone ? stop() : (unlisten = stop)))
      .catch((e: unknown) => setError(`Chưa nghe được phản hồi từ cửa sổ cho phép: ${String(e)}`));
    return () => {
      gone = true;
      unlisten?.();
    };
  }, [card.origin, card.request_id, desktop]);

  const review = () => {
    setError("");
    setOpening(true);
    siteGrantReview({ requestId: card.request_id, origin: card.origin })
      .catch((e: unknown) => {
        setOpening(false);
        setError(`Chưa mở được cửa sổ cho phép: ${String(e)}`);
      });
  };

  const host = originHost(card.origin);
  const reads = card.scope === "read";
  return (
    <Card className="p-4">
      <section data-testid="card-permission_request" data-card="permission_request" data-origin={card.origin}
        data-decision={decision} aria-label={`Cho phép Cowork mở ${host}`} className="flex flex-col gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <Badge className="bg-status-warn-bg text-status-warn">
            <span className="inline-flex items-center gap-1"><ShieldQuestion className="h-4 w-4" aria-hidden="true" />Cần anh chị cho phép</span>
          </Badge>
        </div>
        <p className="text-sm font-semibold text-ink">
          {reads
            ? <>Cho phép Cowork đọc <span data-testid="permission-host">{host}</span> trên Chrome của anh chị?</>
            : <>Cho phép Cowork thao tác trên <span data-testid="permission-host">{host}</span> trong Chrome của anh chị?</>}
        </p>
        <p className="text-sm text-ink">{card.reason}</p>
        <p className="text-xs text-muted">
          {reads
            ? "Em chỉ đọc, không bấm thích, bình luận hay đăng gì."
            : "Việc này có thay đổi trên trang — trước mỗi lượt em vẫn hỏi lại anh chị."}
        </p>
        {decision === "granted" ? (
          <p className="flex items-center gap-1.5 text-sm font-semibold text-status-ok" role="status" data-testid="permission-granted">
            <CheckCircle2 className="h-4 w-4" aria-hidden="true" />Đã cho phép
          </p>
        ) : (
          <div className="flex flex-wrap items-center gap-2">
            {/* The review window only ever stores a READ grant (H9); a change-on-the-page
                permission is asked per run by the native approval window (Q2), not here. */}
            {reads && (
              <Button data-testid="permission-review" disabled={!desktop || opening} onClick={review}>
                Xem và cho phép
              </Button>
            )}
            {decision === "denied" && (
              <span className="text-xs text-muted" role="status" data-testid="permission-denied">
                Anh chị chưa cho phép — em sẽ không mở trang này.
              </span>
            )}
            {!desktop && <span className="text-xs text-muted">Mở ứng dụng Cowork trên máy để cho phép.</span>}
          </div>
        )}
        {error && <ErrorNote message={error} />}
        <details className="text-xs text-muted">
          <summary className="cursor-pointer select-none rounded focus:outline-none focus-visible:ring-2 focus-visible:ring-accent">Chi tiết</summary>
          <dl className="mt-1 grid grid-cols-[max-content_1fr] gap-x-3 gap-y-0.5">
            <dt>Trang</dt><dd>{card.origin}</dd>
            <dt>Mức</dt><dd>{card.level} · {reads ? "chỉ đọc" : "có thay đổi"}</dd>
            <dt>Mã yêu cầu</dt><dd>{card.request_id}</dd>
          </dl>
        </details>
      </section>
    </Card>
  );
}
