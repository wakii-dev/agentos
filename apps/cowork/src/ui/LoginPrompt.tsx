/**
 * "Đăng nhập <portal> để chạy tiếp bước <step>" — a shift on this machine parked
 * as `awaiting_login` (R-6), shown above the chat whichever tab is open.
 *
 * The host raises the OS notification and pushes the same text as
 * `cowork://notice` (`supervisor.rs::notify`); the text is built host-side from
 * the job's origin and step parameters, never from a password or captcha field.
 * The Máy này panel holds the "Tôi đã đăng nhập" resume button, so this prompt
 * only says what is waiting and takes the person there.
 */
import { useEffect, useState } from "react";
import { KeyRound } from "lucide-react";

import { Button } from "@/components/ui";

import { type DeviceNotice, onDeviceNotice } from "../ipc";

export function LoginPrompt({ onOpen }: { onOpen: () => void }) {
  const [notice, setNotice] = useState<DeviceNotice | null>(null);

  useEffect(() => {
    const pending = onDeviceNotice((next) => {
      if (next.reason === "login_required") setNotice(next);
    });
    return () => {
      void pending.then((off) => off());
    };
  }, []);

  if (!notice) return null;
  return (
    <div
      role="alert"
      data-testid="login-prompt"
      data-job-id={notice.job_id}
      className="flex flex-wrap items-center justify-between gap-3 rounded-xl bg-status-warn-bg px-4 py-3"
    >
      <p className="flex items-center gap-2 text-sm font-medium text-status-warn">
        <KeyRound className="h-4 w-4 shrink-0" aria-hidden="true" />
        {notice.text}
      </p>
      <div className="flex gap-2">
        <Button
          className="px-3 py-1 text-xs"
          data-testid="login-prompt-open"
          onClick={() => {
            onOpen();
            setNotice(null);
          }}
        >
          Mở “Máy này”
        </Button>
        <Button variant="ghost" className="px-3 py-1 text-xs" data-testid="login-prompt-dismiss" onClick={() => setNotice(null)}>
          Để sau
        </Button>
      </div>
    </div>
  );
}
