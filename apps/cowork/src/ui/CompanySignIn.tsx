/**
 * "Đăng nhập lại" before work that needs a company system (#3301).
 *
 * The company sign-in runs out on its own while this app stays signed in, and the
 * calls to Inside are then refused in the middle of a shift. The host is asked
 * first; only a sign-in known to have run out puts the button up. "Không rõ" never
 * blocks: a shift that meets it still stops and waits (#3310).
 */
import { useCallback, useEffect, useRef, useState } from "react";
import { LogIn } from "lucide-react";

import { Button, ErrorNote } from "@/components/ui";

import { authLoginCancel, companySignIn, companySignInAgain, isLoginCancelled, onAuthEvent } from "../ipc";
import { describeAuthError } from "../session";

export type CompanySignInGate = {
  readonly needed: boolean;
  readonly busy: boolean;
  readonly error: string;
  /** Asks the host; `true` = the person signs in first. */
  readonly check: () => Promise<boolean>;
  readonly signIn: () => void;
  readonly cancel: () => void;
};

export function useCompanySignIn(): CompanySignInGate {
  const [needed, setNeeded] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  /** "Huỷ" moves it on: the cancelled attempt's late answer says nothing. */
  const attempt = useRef(0);
  /** Moved on by every question and every new sign-in: an older answer changes nothing. */
  const question = useRef(0);

  const signedIn = useCallback(() => {
    question.current += 1;
    setNeeded(false);
    setError("");
  }, []);
  // The person may have signed in from the other place that asks for it.
  useEffect(() => {
    const events = onAuthEvent((event) => { if (event.event === "sign_in_again") signedIn(); });
    return () => void events.then((off) => off());
  }, [signedIn]);

  const check = useCallback(async () => {
    const mine = ++question.current;
    setError("");
    const again = await companySignIn().then((found) => found === "sign_in_again").catch(() => false);
    if (mine !== question.current) return false;
    setNeeded(again);
    return again;
  }, []);
  const signIn = useCallback(() => {
    const mine = ++attempt.current;
    setBusy(true);
    setError("");
    void companySignInAgain()
      .then(signedIn)
      .catch((e: unknown) => {
        if (mine === attempt.current && !isLoginCancelled(e)) setError(describeAuthError(e));
      })
      .finally(() => { if (mine === attempt.current) setBusy(false); });
  }, [signedIn]);
  const cancel = useCallback(() => {
    attempt.current += 1;
    setBusy(false);
    void authLoginCancel().catch(() => undefined);
  }, []);
  return { needed, busy, error, check, signIn, cancel };
}

/** Why, and the button; `children` = what else the place offers ("Để sau"). */
export function CompanySignInAsk({ gate, children }: { gate: CompanySignInGate; children?: React.ReactNode }) {
  return (
    <div data-testid="company-sign-in" className="flex flex-col gap-3 text-sm">
      <p className="text-ink">
        Phiên đăng nhập công ty đã hết hoặc sắp hết. Anh chị đăng nhập lại rồi chọn thư mục, để lượt chạy không dừng giữa chừng.
      </p>
      {gate.busy && (
        <p role="status" aria-live="polite" className="text-xs text-muted">
          Đang chờ anh chị đăng nhập trên trình duyệt.
        </p>
      )}
      {gate.error && <ErrorNote message={gate.error} />}
      <div className="flex justify-end gap-2">
        {gate.busy ? (
          <Button variant="ghost" data-testid="company-sign-in-cancel" aria-label="Huỷ lần đăng nhập đang chờ" onClick={gate.cancel}>Huỷ</Button>
        ) : (
          <Button data-testid="company-sign-in-again" onClick={gate.signIn}>
            <LogIn className="h-4 w-4" aria-hidden="true" />Đăng nhập lại
          </Button>
        )}
        {children}
      </div>
    </div>
  );
}
