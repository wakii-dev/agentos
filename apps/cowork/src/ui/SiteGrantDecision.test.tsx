/**
 * "Cho phép Cowork đọc <trang>?" in the host decision window (spec
 * cowork-sheet-row-enrich Q1): what the person reads, what each button sends,
 * and that the decision window routes the host's question to it.
 */
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

const handlers: { site?: (prompt: unknown) => void; review?: (row: unknown) => void } = {};
const decideSite = vi.hoisted(() => vi.fn());
const close = vi.hoisted(() => vi.fn());

vi.mock("../ipc", () => ({
  decisionFromHostWindow: vi.fn(),
  writeConfirmDecisionFromHostWindow: vi.fn(),
  onReviewPayload: (handler: (row: unknown) => void) => {
    handlers.review = handler;
    return Promise.resolve(() => {});
  },
  onWriteReviewPayload: () => Promise.resolve(() => {}),
}));
vi.mock("../ipcSiteGrant", () => ({
  siteGrantDecisionFromHostWindow: decideSite,
  onSiteGrantReviewPayload: (handler: (prompt: unknown) => void) => {
    handlers.site = handler;
    return Promise.resolve(() => {});
  },
}));
vi.mock("@tauri-apps/api/window", () => ({ getCurrentWindow: () => ({ close }) }));

import { DecisionView } from "./DecisionView";
import { SiteGrantDecision, describeSiteGrantError } from "./SiteGrantDecision";

const PROMPT = { requestId: "prq_1", origin: "https://www.page-site.vn" };

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

describe("SiteGrantDecision", () => {
  it("says what Cowork will and will not do on that site", () => {
    render(<SiteGrantDecision prompt={PROMPT} />);
    const row = screen.getByTestId("site-grant-row");
    expect(row.textContent).toContain("Cho phép Cowork đọc https://www.page-site.vn trên Chrome của anh chị?");
    expect(row.textContent).toContain("chỉ mở và đọc trang, không bấm thích, bình luận hay đăng gì");
    expect(screen.getByRole("button", { name: "Cho phép trang này" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Không" })).toBeTruthy();
  });

  it("allow sends allow=true for exactly the shown question, then closes", async () => {
    decideSite.mockResolvedValue({ ...PROMPT, granted: true });
    render(<SiteGrantDecision prompt={PROMPT} />);
    fireEvent.click(screen.getByTestId("site-grant-allow"));
    await waitFor(() => expect(close).toHaveBeenCalled());
    expect(decideSite).toHaveBeenCalledWith(PROMPT, true);
  });

  it("Không sends allow=false", async () => {
    decideSite.mockResolvedValue({ ...PROMPT, granted: false });
    render(<SiteGrantDecision prompt={PROMPT} />);
    fireEvent.click(screen.getByTestId("site-grant-deny"));
    await waitFor(() => expect(close).toHaveBeenCalled());
    expect(decideSite).toHaveBeenCalledWith(PROMPT, false);
  });

  it("a failed grant stays open with a plain reason, so the person can retry", async () => {
    decideSite.mockRejectedValue("status_409");
    render(<SiteGrantDecision prompt={PROMPT} />);
    fireEvent.click(screen.getByTestId("site-grant-allow"));
    expect((await screen.findByRole("alert")).textContent).toContain("quá nhiều trang");
    expect(close).not.toHaveBeenCalled();
    expect((screen.getByTestId("site-grant-allow") as HTMLButtonElement).disabled).toBe(false);
    expect(describeSiteGrantError("invalid_request:site_grant_not_pending:prq_1")).toContain("không còn chờ");
  });

  it("an unreadable question offers no button to press", () => {
    render(<SiteGrantDecision prompt={null} />);
    expect(screen.getByRole("alert").textContent).toContain("Không đọc được");
    expect((screen.getByTestId("site-grant-allow") as HTMLButtonElement).disabled).toBe(true);
  });

  it("the decision window shows the site question the host emitted last", async () => {
    render(<DecisionView />);
    await waitFor(() => expect(handlers.site).toBeDefined());
    act(() => handlers.site?.(PROMPT));
    expect(screen.getByTestId("site-grant-origin").textContent).toBe(PROMPT.origin);
    // A later approval replaces it.
    act(() => handlers.review?.({}));
    expect(screen.queryByTestId("site-grant-row")).toBeNull();
  });
});
