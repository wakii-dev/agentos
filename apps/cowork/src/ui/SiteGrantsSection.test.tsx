/**
 * "Trang web Cowork được phép đọc" (spec cowork-sheet-row-enrich R-5): the
 * person sees each site they let Cowork read and can take it back, after one
 * confirm step. The host is mocked at its door (`../ipcSiteGrant`).
 */
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const door = vi.hoisted(() => ({
  siteGrantsList: vi.fn(),
  siteGrantRevoke: vi.fn(),
  inDesktopHost: vi.fn(() => true),
}));
vi.mock("../ipcSiteGrant", async (importOriginal) => ({
  ...(await importOriginal<typeof import("../ipcSiteGrant")>()),
  ...door,
}));

import { SiteGrantError } from "../ipcSiteGrant";
import { SiteGrantsSection } from "./SiteGrantsSection";

const FB = { grantId: "dsg_0123456789abcdef", origin: "https://www.facebook.com", grantedAt: "2026-10-20T08:00:00Z" };
const SHOP = { grantId: "dsg_1111111111111111", origin: "https://shop.vn", grantedAt: null };

beforeEach(() => door.inDesktopHost.mockReturnValue(true));
afterEach(() => {
  cleanup();
  door.siteGrantsList.mockReset();
  door.siteGrantRevoke.mockReset();
});

describe("Trang web Cowork được phép đọc", () => {
  it("lists each site as a plain host with its Vietnamese date", async () => {
    door.siteGrantsList.mockResolvedValue([FB, SHOP]);
    render(<SiteGrantsSection />);
    expect(screen.getByRole("status").textContent).toContain("Đang tải");
    const list = await screen.findByRole("list", { name: "Các trang web Cowork được phép đọc" });
    const rows = within(list).getAllByRole("listitem");
    expect(rows).toHaveLength(2);
    expect(rows[0]!.textContent).toContain("www.facebook.com");
    expect(rows[0]!.textContent).toContain("20/10/2026");
    expect(rows[0]!.textContent).not.toContain("https://");
    expect(screen.getByRole("region", { name: "Trang web Cowork được phép đọc" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Thu hồi quyền đọc shop.vn" })).toBeTruthy();
  });

  it("says what happens when nothing is granted yet", async () => {
    door.siteGrantsList.mockResolvedValue([]);
    render(<SiteGrantsSection />);
    expect((await screen.findByTestId("site-grants-empty")).textContent).toBe(
      "Chưa cho phép trang nào. Khi một việc cần đọc trang web, Cowork sẽ hỏi anh chị.",
    );
  });

  it("asks once, then revokes through the host and refreshes the list", async () => {
    door.siteGrantsList.mockResolvedValueOnce([FB, SHOP]).mockResolvedValueOnce([SHOP]);
    door.siteGrantRevoke.mockResolvedValue(undefined);
    render(<SiteGrantsSection />);
    fireEvent.click(await screen.findByRole("button", { name: "Thu hồi quyền đọc www.facebook.com" }));
    const confirm = screen.getByRole("group", { name: "Xác nhận thu hồi quyền đọc www.facebook.com" });
    expect(confirm.textContent).toContain(
      "Thu hồi quyền đọc www.facebook.com? Lần sau Cowork sẽ hỏi lại trước khi mở trang này.",
    );
    // Nothing is revoked by the first press.
    expect(door.siteGrantRevoke).not.toHaveBeenCalled();
    const yes = within(confirm).getByRole("button", { name: "Thu hồi" });
    expect(document.activeElement).toBe(yes);
    fireEvent.click(yes);
    await waitFor(() => expect(door.siteGrantRevoke).toHaveBeenCalledWith("dsg_0123456789abcdef"));
    await waitFor(() => expect(screen.queryByTestId("site-grant-dsg_0123456789abcdef")).toBeNull());
    expect(door.siteGrantsList).toHaveBeenCalledTimes(2);
    expect(screen.getByTestId("site-grants-note").textContent).toBe("Đã thu hồi quyền đọc www.facebook.com.");
  });

  it("Huỷ closes the question without revoking and gives focus back", async () => {
    door.siteGrantsList.mockResolvedValue([FB]);
    render(<SiteGrantsSection />);
    fireEvent.click(await screen.findByRole("button", { name: "Thu hồi quyền đọc www.facebook.com" }));
    fireEvent.click(screen.getByRole("button", { name: "Huỷ" }));
    expect(screen.queryByRole("group")).toBeNull();
    expect(door.siteGrantRevoke).not.toHaveBeenCalled();
    expect(document.activeElement).toBe(screen.getByRole("button", { name: "Thu hồi quyền đọc www.facebook.com" }));
  });

  it("shows a plain error when the list cannot be read, and can try again", async () => {
    door.siteGrantsList
      .mockRejectedValueOnce(new SiteGrantError("transport", "Không kết nối được tới hệ thống. Anh chị thử lại sau ít phút."))
      .mockResolvedValueOnce([FB]);
    render(<SiteGrantsSection />);
    expect((await screen.findByRole("alert")).textContent).toBe(
      "Không kết nối được tới hệ thống. Anh chị thử lại sau ít phút.",
    );
    fireEvent.click(screen.getByRole("button", { name: "Thử lại" }));
    expect(await screen.findByText("www.facebook.com")).toBeTruthy();
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("shows a failed revoke and keeps the row", async () => {
    door.siteGrantsList.mockResolvedValue([FB]);
    door.siteGrantRevoke.mockRejectedValue(new SiteGrantError("status_500", "Chưa thu hồi được. Anh chị thử lại sau."));
    render(<SiteGrantsSection />);
    fireEvent.click(await screen.findByRole("button", { name: "Thu hồi quyền đọc www.facebook.com" }));
    fireEvent.click(within(screen.getByRole("group")).getByRole("button", { name: "Thu hồi" }));
    expect((await screen.findByRole("alert")).textContent).toBe("Chưa thu hồi được. Anh chị thử lại sau.");
    expect(screen.getByTestId("site-grant-dsg_0123456789abcdef")).toBeTruthy();
  });

  it("renders nothing outside the desktop host", () => {
    door.inDesktopHost.mockReturnValue(false);
    const view = render(<SiteGrantsSection />);
    expect(view.container.innerHTML).toBe("");
    expect(door.siteGrantsList).not.toHaveBeenCalled();
  });
});
