/**
 * Stored conversations + "Việc của tôi" (spec cowork-chat-sessions R-5 – R-7):
 * both transports address the contract's routes with the contract's
 * parameters, and every host command is on the one door.
 */
import { afterEach, describe, expect, it, vi } from "vitest";

const invoke = vi.hoisted(() => vi.fn());
vi.mock("@tauri-apps/api/core", () => ({ invoke }));

import { ApiError, desktopTransport, devLogin, webSignOut, webTransport } from "./api";
import { IPC_COMMANDS } from "./ipc";
import { CONVERSATION_COMMANDS } from "./ipcConversations";

const CID = "conv_0123456789ab";

afterEach(() => {
  vi.unstubAllGlobals();
  invoke.mockReset();
  webSignOut();
});

describe("conversation commands", () => {
  it("are all on the host door", () => {
    for (const name of CONVERSATION_COMMANDS) {
      expect(IPC_COMMANDS as readonly string[]).toContain(name);
    }
  });
});

describe("desktop transport", () => {
  it("names each host command with camelCase args and nulls for unset values", async () => {
    invoke.mockResolvedValue({});
    const t = desktopTransport();
    await t.conversations();
    await t.conversations({ limit: 20, cursor: "abc", q: "tiktok" });
    await t.conversation(CID, { before: 3 });
    await t.renameConversation(CID, "Việc TikTok");
    await t.hideConversation(CID);
    await t.myWork({ filter: "needs_me" });
    expect(invoke.mock.calls).toEqual([
      ["cowork_conversations_list", { limit: null, cursor: null, q: null }],
      ["cowork_conversations_list", { limit: 20, cursor: "abc", q: "tiktok" }],
      ["cowork_conversation_get", { conversationId: CID, limit: null, before: 3 }],
      ["cowork_conversation_rename", { conversationId: CID, title: "Việc TikTok" }],
      ["cowork_conversation_hide", { conversationId: CID }],
      ["cowork_my_work_list", { filter: "needs_me", limit: null, cursor: null }],
    ]);
  });
});

describe("web transport", () => {
  it("calls the H1 routes with the bearer, query and body", async () => {
    const ok = (body: unknown) => new Response(JSON.stringify(body), { status: 200 });
    const fetchMock = vi.fn()
      .mockResolvedValueOnce(ok({ access_token: "tok" }))
      .mockResolvedValueOnce(ok({ conversations: [], next_cursor: null, has_more: false }))
      .mockResolvedValueOnce(ok({ conversation: {}, turns: [], has_more: false }))
      .mockResolvedValueOnce(ok({ conversation: {} }))
      .mockResolvedValueOnce(ok({ conversation_id: CID, status: "hidden", changed: true }))
      .mockResolvedValueOnce(ok({ items: [], next_cursor: null, has_more: false }));
    vi.stubGlobal("fetch", fetchMock);
    await devLogin("finance.lead", "demo");
    const t = webTransport();

    await expect(t.conversations({ limit: 20, q: " tiktok " })).resolves.toEqual({
      conversations: [], next_cursor: null, has_more: false,
    });
    await t.conversation(CID, { limit: 50, before: 3 });
    await t.renameConversation(CID, "Việc TikTok");
    await t.hideConversation(CID);
    await t.myWork({ filter: "done", cursor: "c1" });

    const [, list, get, rename, hide, work] = fetchMock.mock.calls as Array<[string, RequestInit]>;
    expect(list[0]).toBe("/api/cowork/conversations?limit=20&q=tiktok");
    expect((list[1].headers as Record<string, string>).Authorization).toBe("Bearer tok");
    expect(get[0]).toBe(`/api/cowork/conversations/${CID}?limit=50&before=3`);
    expect(rename[0]).toBe(`/api/cowork/conversations/${CID}`);
    expect(rename[1].method).toBe("PATCH");
    expect(JSON.parse(rename[1].body as string)).toEqual({ title: "Việc TikTok" });
    expect((rename[1].headers as Record<string, string>)["Content-Type"]).toBe("application/json");
    expect(hide[0]).toBe(`/api/cowork/conversations/${CID}/hide`);
    expect(hide[1].method).toBe("POST");
    expect(work[0]).toBe("/api/cowork/my-work?filter=done&cursor=c1");
  });

  it("surfaces a 404 (foreign, hidden or unknown thread) as an ApiError", async () => {
    vi.stubGlobal("fetch", vi.fn()
      .mockResolvedValueOnce(new Response(JSON.stringify({ access_token: "tok" }), { status: 200 }))
      .mockResolvedValueOnce(new Response("{}", { status: 404 })));
    await devLogin("finance.lead", "demo");
    const error = await webTransport().conversation(CID).catch((e: unknown) => e);
    expect(error).toBeInstanceOf(ApiError);
    expect((error as ApiError).status).toBe(404);
  });
});
