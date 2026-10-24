/**
 * A fake CDP session.
 *
 * The recorder and the replayer take a `CdpSession`, so their behaviour is
 * tested against this instead of a live browser: commands are recorded, page
 * expressions are answered by a stub, and protocol events are injected by the
 * test. What cannot be covered this way is the thin `chrome.debugger` adapter
 * in `src/cdp.ts`, which is exercised by the real-machine E2E in the handoff.
 */
import type { CdpEvent, CdpListener, CdpSession } from "../src/cdp";

export type FakeCdp = CdpSession & {
  /** Every `send(method, params)` in order. */
  readonly sent: Array<{ method: string; params?: Record<string, unknown> }>;
  /** Pushes a protocol event to every listener. */
  emit(event: CdpEvent): void;
  /** Answers the next `Runtime.evaluate` whose expression matches. */
  onEvaluate(answer: (expression: string) => unknown): void;
  detached: boolean;
};

export function fakeCdp(options: { evaluate?: (expression: string) => unknown } = {}): FakeCdp {
  const listeners = new Set<CdpListener>();
  const sent: Array<{ method: string; params?: Record<string, unknown> }> = [];
  let evaluator = options.evaluate ?? (() => null);

  const session: FakeCdp = {
    tabId: 7,
    sent,
    detached: false,
    async send(method, params) {
      sent.push({ method, params });
      if (method === "Runtime.evaluate") {
        const expression = String((params as { expression?: string })?.expression ?? "");
        const value = evaluator(expression);
        if (value instanceof Error) {
          return { exceptionDetails: { text: value.message } };
        }
        return { result: { value } };
      }
      return {};
    },
    on(listener) {
      listeners.add(listener);
      return () => listeners.delete(listener);
    },
    emit(event) {
      for (const listener of [...listeners]) {
        listener(event);
      }
    },
    onEvaluate(answer) {
      evaluator = answer;
    },
    async detach() {
      session.detached = true;
      listeners.clear();
    },
  };
  return session;
}

/** The "signed in, nothing to see here" answer to `detectLogin`'s probe. */
export const NO_LOGIN = { password: false, otp: false, url: "https://portal.test/report", title: "Báo cáo" };

/** The "your session has expired" answer. */
export const LOGIN_WANTED = {
  password: true,
  otp: false,
  url: "https://hoadondientu.gdt.gov.vn/login",
  title: "Hoá đơn điện tử",
};

/** Answers the page probes a replay makes: the login check, then the element. */
export function page(options: {
  login?: typeof NO_LOGIN;
  box?: { x: number; y: number } | null;
  select?: boolean;
  text?: string | null;
  /** The actionability probe's answer for a found element that is not actionable. */
  blocked?: "hidden" | "disabled" | "unstable";
}) {
  return (expression: string): unknown => {
    if (expression.includes("innerText")) {
      return options.text === undefined ? "  Số hoá đơn:\n  0001234 " : options.text;
    }
    if (expression.includes('input[type="password"]')) {
      return options.login ?? NO_LOGIN;
    }
    if (expression.includes("getComputedStyle(node).visibility")) {
      // `waitActionable`'s probe: the box when actionable, else the failing check.
      if (options.box === null) {
        return null;
      }
      return options.blocked ? { blocked: options.blocked } : (options.box ?? { x: 10, y: 20 });
    }
    if (expression.includes("getBoundingClientRect")) {
      return options.box === undefined ? { x: 10, y: 20 } : options.box;
    }
    if (expression.includes('node.value = ')) {
      return options.select ?? true;
    }
    if (expression.includes("document.title")) {
      return { title: "Hoá đơn điện tử", url: "https://hoadondientu.gdt.gov.vn/" };
    }
    // `fireChange`
    return true;
  };
}
