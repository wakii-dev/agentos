/**
 * Update banner (App Center through the core, host-driven) on the ui-v2 look.
 * "Có bản mới" for an offer; a forced build covers the app with
 * [`UpdateRequiredLayer`]. Either way "Cập nhật" asks the HOST to open the
 * download link — the webview never sees it (spec cowork-appcenter-distribution R-7).
 */
import { useEffect, useState } from "react";
import { Download } from "lucide-react";

import { Button } from "@/components/ui";

import { type UpdateStatus, onUpdateEvent, updateInstall, updateStatus } from "../ipcUpdate";
import { describeInstall, describeUpdate } from "../update";
import { AppNotice } from "./AppNotice";
import { UpdateRequiredLayer } from "./UpdateRequiredLayer";

export function UpdateBanner() {
  const [status, setStatus] = useState<UpdateStatus | null>(null);
  const [busy, setBusy] = useState(false);
  const [outcome, setOutcome] = useState("");
  /** A failed check the person put away: the same one, asked every 15 minutes, stays away. */
  const [hidden, setHidden] = useState<string | null>(null);
  useEffect(() => {
    let unlisten: (() => void) | undefined;
    let gone = false;
    void onUpdateEvent(setStatus).then((stop) => {
      if (gone) stop();
      else unlisten = stop;
    });
    void updateStatus().then(setStatus);
    return () => {
      gone = true;
      unlisten?.();
    };
  }, []);
  if (!status) return null;
  const copy = describeUpdate(status);
  if (!copy.visible) return null;
  const update = () => {
    setBusy(true);
    setOutcome("");
    void updateInstall()
      .then((version) => setOutcome(describeInstall({ ok: true, version })))
      .catch((error: unknown) => setOutcome(describeInstall({ ok: false, error })))
      .finally(() => setBusy(false));
  };
  if (copy.blocking && copy.actionLabel) {
    return (
      <UpdateRequiredLayer message={copy.message} notes={status.notes} actionLabel={copy.actionLabel}
        busy={busy} outcome={outcome} onUpdate={update} />
    );
  }
  if (copy.failed) {
    // Nothing to do about it here, so it does not shout.
    return hidden === copy.detail ? null : (
      <AppNotice testId="update-banner" tone="quiet" message={copy.message} detail={copy.detail} onClose={() => setHidden(copy.detail ?? "")} />
    );
  }
  return (
    <div data-testid="update-banner" aria-live="polite"
      className="flex flex-col gap-1 rounded-xl bg-status-info-bg px-4 py-2 text-sm text-status-info">
      <div className="flex items-center justify-between gap-3">
        <span className="flex items-center gap-2"><Download className="h-4 w-4" aria-hidden="true" />{copy.message}</span>
        {copy.actionLabel && (
          <Button className="px-3 py-1 text-xs" disabled={busy} onClick={update}>{copy.actionLabel}</Button>
        )}
      </div>
      {outcome && <p role="status" className="text-xs">{outcome}</p>}
    </div>
  );
}
