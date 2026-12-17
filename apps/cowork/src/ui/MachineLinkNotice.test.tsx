/** A machine that is not linked is said in front of the person, then on top of the window (#3327, #3303). */
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const ipc = vi.hoisted(() => ({
  deviceStatus: vi.fn(), deviceLink: vi.fn(), deviceUnlink: vi.fn(), onDeviceEvent: vi.fn(),
}));
vi.mock("../ipc", () => ipc);

import { LINK_POLL_MS, MachineLinkNotice, REFUSED_FOR_MS } from "./MachineLinkNotice";

const LINKED = { linked: true, local_runtime: true, status: "active", online: true, last_error: null, name: "LAPTOP-01" };
const UNLINKED = { ...LINKED, linked: false, status: null, online: false };
const settle = (ms = 0) => act(async () => { await vi.advanceTimersByTimeAsync(ms); });
const prompt = () => screen.queryByTestId("machine-link-prompt");
const band = () => screen.queryByTestId("machine-link-band");
const shown = async (status: unknown) => {
  ipc.deviceStatus.mockResolvedValue(status);
  render(<MachineLinkNotice />);
  await settle();
};

beforeEach(() => {
  vi.useFakeTimers();
  vi.clearAllMocks();
  ipc.onDeviceEvent.mockResolvedValue(() => {});
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

describe("MachineLinkNotice", () => {
  it("warns once in a dialog, then stays on top of the window until the machine is linked", async () => {
    await shown(UNLINKED);
    expect(screen.getByRole("dialog").textContent).toContain("Máy này chưa được liên kết");
    expect(prompt()?.textContent).toContain("LAPTOP-01");
    fireEvent.click(screen.getByTestId("machine-link-later"));
    expect(prompt()).toBeNull();
    await settle(LINK_POLL_MS * 3);
    expect(prompt()).toBeNull();
    expect(band()).not.toBeNull();

    ipc.deviceStatus.mockResolvedValue(LINKED);  // linked from "Máy này"
    await settle(LINK_POLL_MS);
    expect(band()).toBeNull();
  });

  it("tells the others when its dialog is open, so that two never are", async () => {
    ipc.deviceStatus.mockResolvedValue(UNLINKED);
    const asking = vi.fn();
    render(<MachineLinkNotice onAsking={asking} />);
    await settle();
    expect(asking).toHaveBeenLastCalledWith(true);
    fireEvent.click(screen.getByTestId("machine-link-later"));
    expect(asking).toHaveBeenLastCalledWith(false);
  });

  it("keeps the focus when it takes the place of another dialog", async () => {
    const { PromptDialog } = await import("./PromptDialog");
    const Two = ({ first }: { first: boolean }) => (
      <><button type="button">sau</button>
        {first && <PromptDialog testid="a" icon={null} title="A">a</PromptDialog>}
        {!first && <PromptDialog testid="b" icon={null} title="B">b</PromptDialog>}</>
    );
    const view = render(<Two first />);
    expect(document.activeElement?.textContent).toContain("A");
    view.rerender(<Two first={false} />);
    expect(document.activeElement?.textContent).toContain("B");
  });

  it("says the machine is somebody else's, and links it without unlinking theirs (#3346)", async () => {
    await shown({ ...LINKED, online: false, of_another: true });
    expect(prompt()?.textContent).toContain("đang liên kết với tài khoản khác");
    ipc.deviceLink.mockRejectedValueOnce("invalid_request:profile_in_use").mockResolvedValue(LINKED);
    await act(async () => { fireEvent.click(screen.getByTestId("machine-link-now")); });
    expect(prompt()?.textContent).toContain("Đóng các cửa sổ Chrome");
    await act(async () => { fireEvent.click(screen.getByTestId("machine-link-now")); });
    expect(ipc.deviceUnlink).not.toHaveBeenCalled();
    expect(prompt()).toBeNull();
  });

  it("links from the dialog and goes away", async () => {
    await shown(UNLINKED);
    ipc.deviceLink.mockResolvedValue(LINKED);
    fireEvent.click(screen.getByTestId("machine-link-now"));
    await settle();
    expect(ipc.deviceUnlink).not.toHaveBeenCalled();
    expect(prompt()).toBeNull();
    expect(band()).toBeNull();
  });

  it("says why linking failed and lets the person try again", async () => {
    await shown(UNLINKED);
    ipc.deviceLink.mockRejectedValue("status_500:x");
    fireEvent.click(screen.getByTestId("machine-link-now"));
    await settle();
    expect(prompt()?.textContent).toContain("status_500");
    expect((screen.getByTestId("machine-link-now") as HTMLButtonElement).disabled).toBe(false);
  });

  it("replaces a revoked link: drops it first, then links", async () => {
    await shown({ ...LINKED, status: "revoked", online: false });
    expect(prompt()?.textContent).toContain("Cần liên kết lại máy này");
    const order: string[] = [];
    ipc.deviceUnlink.mockImplementation(async () => { order.push("unlink"); });
    ipc.deviceLink.mockImplementation(async () => { order.push("link"); return LINKED; });
    fireEvent.click(screen.getByTestId("machine-link-now"));
    await settle();
    expect(order).toEqual(["unlink", "link"]);
    expect(prompt()).toBeNull();
  });

  it("asks to link again when the server keeps refusing the link, not at the first refusal", async () => {
    await shown({ ...LINKED, online: false, last_error: "edge_rejected" });
    await settle(LINK_POLL_MS);
    expect(prompt()).toBeNull();
    await settle(REFUSED_FOR_MS);
    expect(prompt()?.dataset.problem).toBe("relink");
  });

  it.each([
    ["linked", LINKED],
    ["offline", { ...LINKED, online: false, last_error: "edge_transport" }],
    ["waiting for approval", { ...LINKED, status: "pending", online: false }],
    ["a phone or the web", { ...UNLINKED, local_runtime: false }],
  ])("says nothing when %s", async (_name, status) => {
    await shown(status);
    await settle(REFUSED_FOR_MS * 2);
    expect(prompt()).toBeNull();
    expect(band()).toBeNull();
  });
});
