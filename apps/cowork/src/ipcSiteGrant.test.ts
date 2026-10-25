/**
 * The site-grant door (spec cowork-sheet-row-enrich Q1): what the chat window
 * sends, what it hears, and that both commands are on the host's list.
 */
import { afterEach, describe, expect, it, vi } from "vitest";

const listeners = vi.hoisted(() => new Map<string, ((event: { payload: unknown }) => void)[]>());
const invoke = vi.hoisted(() => vi.fn());
vi.mock("@tauri-apps/api/event", () => ({
  listen: (name: string, handler: (event: { payload: unknown }) => void) => {
    listeners.set(name, [...(listeners.get(name) ?? []), handler]);
    return Promise.resolve(() => {});
  },
}));
vi.mock("@tauri-apps/api/core", () => ({ invoke }));

import { IPC_COMMANDS } from "./ipc";
import {
  SITE_GRANT_DECIDED_EVENT, SITE_GRANT_REVIEW_EVENT, SiteGrantError, grantedDate, onSiteGrantDecided,
  onSiteGrantReviewPayload, siteGrantDecisionFromHostWindow, siteGrantReview, siteGrantRevoke, siteGrantsList,
  siteHost,
} from "./ipcSiteGrant";

const emit = (name: string, payload: unknown) => listeners.get(name)?.forEach((h) => h({ payload }));

afterEach(() => {
  listeners.clear();
  invoke.mockReset();
});

describe("site grant door", () => {
  it("asks the host with the request id and origin only", async () => {
    invoke.mockResolvedValue(null);
    await siteGrantReview({ requestId: "prq_1", origin: "https://www.page-site.vn" });
    expect(invoke).toHaveBeenCalledWith("site_grant_review", { requestId: "prq_1", origin: "https://www.page-site.vn" });
  });

  it("hears the answer, and drops anything that is not one", async () => {
    const cb = vi.fn();
    await onSiteGrantDecided(cb);
    emit(SITE_GRANT_DECIDED_EVENT, { requestId: "prq_1", origin: "https://a.vn", granted: true });
    emit(SITE_GRANT_DECIDED_EVENT, { requestId: "prq_2", origin: "https://a.vn" });
    emit(SITE_GRANT_DECIDED_EVENT, { requestId: "prq_3", origin: "https://a.vn/path", granted: true });
    emit(SITE_GRANT_DECIDED_EVENT, "granted");
    expect(cb).toHaveBeenCalledTimes(1);
    expect(cb).toHaveBeenCalledWith({ requestId: "prq_1", origin: "https://a.vn", granted: true });
  });

  it("gives the decision window the host's question and sends its answer", async () => {
    const handler = vi.fn();
    await onSiteGrantReviewPayload(handler);
    emit(SITE_GRANT_REVIEW_EVENT, { requestId: "prq_1", origin: "https://a.vn" });
    emit(SITE_GRANT_REVIEW_EVENT, { origin: "https://a.vn" });
    expect(handler.mock.calls).toEqual([[{ requestId: "prq_1", origin: "https://a.vn" }], [null]]);

    invoke.mockResolvedValue({ requestId: "prq_1", origin: "https://a.vn", granted: false });
    await siteGrantDecisionFromHostWindow({ requestId: "prq_1", origin: "https://a.vn" }, false);
    expect(invoke).toHaveBeenCalledWith("site_grant_decide_native", { requestId: "prq_1", origin: "https://a.vn", allow: false });
  });

  it("both commands are on the host door list", () => {
    expect(IPC_COMMANDS).toContain("site_grant_review");
    expect(IPC_COMMANDS).toContain("site_grant_decide_native");
  });

  it("lists and revokes through the host, with plain-Vietnamese errors", async () => {
    const rows = [{ grantId: "dsg_0123456789abcdef", origin: "https://www.facebook.com", grantedAt: "2026-10-20T08:00:00Z" }];
    invoke.mockResolvedValueOnce(rows);
    expect(await siteGrantsList()).toEqual(rows);
    expect(invoke).toHaveBeenCalledWith("site_grants_list");

    invoke.mockResolvedValueOnce(null);
    await siteGrantRevoke("dsg_0123456789abcdef");
    expect(invoke).toHaveBeenCalledWith("site_grant_revoke", { grantId: "dsg_0123456789abcdef" });

    invoke.mockRejectedValueOnce("status_404:{\"detail\":\"x\"}");
    const gone = await siteGrantRevoke("dsg_0123456789abcdef").catch((e: unknown) => e);
    expect(gone).toBeInstanceOf(SiteGrantError);
    expect(gone).toMatchObject({ code: "status_404", message: "Quyền này đã được thu hồi trước đó." });

    invoke.mockRejectedValueOnce("not_authenticated");
    await expect(siteGrantsList()).rejects.toMatchObject({ code: "not_authenticated" });
    invoke.mockRejectedValueOnce("transport:dns");
    await expect(siteGrantsList()).rejects.toMatchObject({ code: "transport" });
    // The raw host string never reaches the person.
    invoke.mockRejectedValueOnce("status_500:boom");
    const other = await siteGrantsList().catch((e: unknown) => e as Error);
    expect((other as Error).message).not.toContain("boom");
  });

  it("shows a plain host and a Vietnamese date", () => {
    expect(siteHost("https://www.facebook.com")).toBe("www.facebook.com");
    expect(siteHost("http://intranet.vn:8080")).toBe("intranet.vn:8080");
    expect(grantedDate("2026-10-20T08:00:00Z")).toBe("20/10/2026");
    expect(grantedDate(null)).toBe("");
    expect(grantedDate("not a date")).toBe("");
  });

  it("the list and revoke commands are on the host door list", () => {
    expect(IPC_COMMANDS).toContain("site_grants_list");
    expect(IPC_COMMANDS).toContain("site_grant_revoke");
  });
});
