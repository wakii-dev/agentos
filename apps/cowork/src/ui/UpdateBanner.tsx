/** Update banner (signed updater, host-driven) on the ui-v2 look. */
import { useEffect, useState } from "react";
import { Download } from "lucide-react";

import { Button } from "@/components/ui";

import { type UpdateStatus, onUpdateEvent, updateInstall, updateRelaunch, updateStatus } from "../ipcUpdate";
import { describeUpdate } from "../update";

export function UpdateBanner() {
  const [status, setStatus] = useState<UpdateStatus | null>(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    void onUpdateEvent(setStatus);
    void updateStatus().then(setStatus);
  }, []);
  if (!status) return null;
  const copy = describeUpdate(status);
  if (!copy.visible) return null;
  const act = () => {
    setBusy(true);
    const run = copy.action === "install" ? updateInstall().then(() => undefined) : updateRelaunch();
    void run.finally(() => setBusy(false));
  };
  return (
    <div data-testid="update-banner" aria-live="polite"
      className={`flex items-center justify-between gap-3 rounded-xl px-4 py-2 text-sm ${copy.failed ? "bg-status-err-bg text-status-err" : "bg-status-info-bg text-status-info"}`}>
      <span className="flex items-center gap-2"><Download className="h-4 w-4" aria-hidden="true" />{copy.message}</span>
      {copy.action && copy.actionLabel && (
        <Button className="px-3 py-1 text-xs" disabled={busy} onClick={act}>{copy.actionLabel}</Button>
      )}
    </div>
  );
}
