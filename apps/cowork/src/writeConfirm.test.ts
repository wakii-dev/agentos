/**
 * Write confirmations (spec mcp-enablement R-13): narrowing fails closed, a
 * sensitive value never survives the boundary, and both transports address the
 * contract's routes with the contract's body.
 */
import { afterEach, describe, expect, it, vi } from "vitest";

const invoke = vi.hoisted(() => vi.fn());
vi.mock("@tauri-apps/api/core", () => ({ invoke }));

import { ApiError, desktopTransport, devLogin, webSignOut, webTransport } from "./api";
import { IPC_COMMANDS } from "./ipc";
import {
  HIDDEN_VALUE,
  describeWriteDecisionError,
  expiryLabel,
  fieldDisplayValue,
  standingFor,
  toWriteConfirmationRow,
  toWriteConfirmationRows,
} from "./writeConfirm";
import { apiRow } from "./test/writeConfirmSample";

afterEach(() => {
  vi.unstubAllGlobals();
  invoke.mockReset();
  webSignOut();
});

describe("toWriteConfirmationRows", () => {
  it("reads the {items} body and keeps every field in order", () => {
    const rows = toWriteConfirmationRows({ items: [apiRow()] });
    expect(rows).toHaveLength(1);
    expect(rows[0]!.summary.fields.map((f) => f.label)).toEqual(["Mã số thuế", "Mật khẩu", "Ghi chú"]);
    expect(rows[0]!.standing_allowed).toBe(true);
  });

  it("drops rows it cannot show whole: no id, no summary, no fields, one bad field", () => {
    const summary = apiRow().summary as Record<string, unknown>;
    const items = [
      apiRow({ confirmation_id: undefined }),
      apiRow({ summary: undefined }),
      apiRow({ summary: { ...summary, fields: undefined } }),
      apiRow({ summary: { ...summary, fields: [{ seq: 1, label: "x", value: "y", sensitive: false }, { label: "no seq" }] } }),
      apiRow({ expires_at: undefined }),
      "not a row",
    ];
    expect(toWriteConfirmationRows({ items })).toEqual([]);
    expect(toWriteConfirmationRows([apiRow()])).toEqual([]);
    expect(toWriteConfirmationRows(null)).toEqual([]);
  });

  it("never keeps a sensitive value, even when a producer sent one", () => {
    const summary = apiRow().summary as Record<string, unknown>;
    const leaked = apiRow({
      summary: { ...summary, fields: [{ seq: 1, label: "Mật khẩu", value: "hunter2", sensitive: true }] },
    });
    const row = toWriteConfirmationRow(leaked)!;
    expect(row.summary.fields[0]!.value).toBeNull();
    expect(fieldDisplayValue(row.summary.fields[0]!)).toBe(HIDDEN_VALUE);
    expect(JSON.stringify(row)).not.toContain("hunter2");
  });

  it("treats a field without a clear sensitive=false as sensitive", () => {
    const summary = apiRow().summary as Record<string, unknown>;
    const row = toWriteConfirmationRow(apiRow({
      summary: { ...summary, fields: [{ seq: 1, label: "Số tài khoản", value: "123" }] },
    }))!;
    expect(row.summary.fields[0]!.sensitive).toBe(true);
    expect(fieldDisplayValue(row.summary.fields[0]!)).toBe(HIDDEN_VALUE);
  });

  it("only offers a standing approval when the server says standing_allowed=true", () => {
    expect(toWriteConfirmationRow(apiRow({ standing_allowed: "yes" }))!.standing_allowed).toBe(false);
    expect(toWriteConfirmationRow(apiRow({ standing_allowed: undefined }))!.standing_allowed).toBe(false);
  });
});

describe("display helpers", () => {
  it("hides sensitive or missing values and names an empty one", () => {
    expect(fieldDisplayValue({ seq: 1, label: "a", value: "x", sensitive: false })).toBe("x");
    expect(fieldDisplayValue({ seq: 1, label: "a", value: null, sensitive: false })).toBe(HIDDEN_VALUE);
    expect(fieldDisplayValue({ seq: 1, label: "a", value: "", sensitive: false })).toBe("(để trống)");
  });

  it("labels the expiry in local HH:mm and says when it cannot", () => {
    const at = new Date(2026, 9, 21, 7, 5);
    expect(expiryLabel(at.toISOString())).toBe("Hết giờ chờ lúc 07:05");
    expect(expiryLabel("not a date")).toBe("Không rõ giờ hết hạn");
  });

  it("sends standing only with confirm, only when offered and ticked", () => {
    const row = toWriteConfirmationRow(apiRow())!;
    const closed = toWriteConfirmationRow(apiRow({ standing_allowed: false }))!;
    expect(standingFor(row, "confirm", true)).toBe(true);
    expect(standingFor(row, "confirm", false)).toBe(false);
    expect(standingFor(row, "cancel", true)).toBe(false);
    expect(standingFor(closed, "confirm", true)).toBe(false);
  });

  it("explains a refused or stale answer by status code", () => {
    expect(describeWriteDecisionError("status_403:Forbidden")).toMatch(/chủ máy/);
    expect(describeWriteDecisionError("status_409")).toMatch(/không còn chờ/);
    expect(describeWriteDecisionError("not_authenticated")).toMatch(/đăng nhập lại/);
  });
});

describe("IPC surface", () => {
  it("lists the three write-confirmation commands right after approvals_decide_native", () => {
    const at = IPC_COMMANDS.indexOf("approvals_decide_native");
    expect(IPC_COMMANDS.slice(at + 1, at + 4)).toEqual([
      "write_confirms_list", "write_confirm_review", "write_confirm_decide_native",
    ]);
  });
});

describe("desktop transport", () => {
  it("lists and opens through the host and refuses to decide here", async () => {
    invoke.mockResolvedValueOnce({ items: [] }).mockResolvedValueOnce(null);
    const t = desktopTransport();
    await expect(t.writeConfirmations("pending")).resolves.toEqual({ items: [] });
    await t.reviewWriteConfirmation("dwc_0a1b2c3d");
    expect(invoke.mock.calls).toEqual([
      ["write_confirms_list", { status: "pending" }],
      ["write_confirm_review", { confirmationId: "dwc_0a1b2c3d" }],
    ]);
    const refused = await t.decideWriteConfirmation("dwc_0a1b2c3d", "confirm", false).catch((e: unknown) => e);
    expect(refused).toBeInstanceOf(ApiError);
    expect((refused as ApiError).status).toBe(403);
    expect(invoke).toHaveBeenCalledTimes(2);
  });
});

describe("web transport", () => {
  it("reads the pending list and posts {decision, standing, reason} with the bearer", async () => {
    const fetchMock = vi.fn()
      .mockResolvedValueOnce(new Response(JSON.stringify({ access_token: "tok" }), { status: 200 }))
      .mockResolvedValueOnce(new Response(JSON.stringify({ items: [] }), { status: 200 }))
      .mockResolvedValueOnce(new Response(JSON.stringify(apiRow({ status: "confirmed" })), { status: 200 }))
      .mockResolvedValueOnce(new Response(JSON.stringify(apiRow({ status: "cancelled" })), { status: 200 }));
    vi.stubGlobal("fetch", fetchMock);
    await devLogin("finance.lead", "demo");
    const t = webTransport();

    await t.writeConfirmations("pending");
    await t.decideWriteConfirmation("dwc_0a1b2c3d", "confirm", true);
    await t.decideWriteConfirmation("dwc_0a1b2c3d", "cancel", true);

    const [, list, confirm, cancel] = fetchMock.mock.calls as Array<[string, RequestInit]>;
    expect(list[0]).toBe("/api/devices/write-confirmations?status=pending");
    expect((list[1].headers as Record<string, string>).Authorization).toBe("Bearer tok");
    expect(confirm[0]).toBe("/api/devices/write-confirmations/dwc_0a1b2c3d/decide");
    expect(confirm[1].method).toBe("POST");
    expect(JSON.parse(confirm[1].body as string)).toEqual({ decision: "confirm", standing: true, reason: null });
    // A cancel never carries a standing approval, whatever the caller passed.
    expect(JSON.parse(cancel[1].body as string)).toEqual({ decision: "cancel", standing: false, reason: null });
  });

  it("surfaces a refused answer as an ApiError with its status", async () => {
    vi.stubGlobal("fetch", vi.fn()
      .mockResolvedValueOnce(new Response(JSON.stringify({ access_token: "tok" }), { status: 200 }))
      .mockResolvedValueOnce(new Response("{}", { status: 409 })));
    await devLogin("finance.lead", "demo");
    const error = await webTransport().decideWriteConfirmation("dwc_0a1b2c3d", "confirm", false).catch((e: unknown) => e);
    expect((error as ApiError).status).toBe(409);
  });
});
