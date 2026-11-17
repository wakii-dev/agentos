/**
 * Chuông + toast của shell (spec portal-notifications R-3, R-4, R-6, R-7, R-9).
 * Chỉ chặn phần mạng (`notificationsApi`); "lần poll sau" = refetch của đúng query key.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter, useLocation } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { NotificationCenter } from "@/components/notifications/NotificationCenter";
import { NOTIFICATIONS_QUERY_KEY } from "@/components/notifications/notificationConstants";
import { notificationsApi, type NotificationFeed, type NotificationItem } from "@/lib/notificationsApi";

vi.mock("@/lib/notificationsApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/notificationsApi")>();
  return { ...actual, notificationsApi: { list: vi.fn(), markRead: vi.fn(), markAllRead: vi.fn() } };
});

function item(key: string, patch: Partial<NotificationItem> = {}): NotificationItem {
  return {
    key,
    kind: "approval_new",
    severity: "warn",
    toast: true,
    title_key: "notifications.approval_new",
    params: { workflow_name: "Đối soát ví điện tử", step: "Duyệt chênh lệch" },
    href: `/approvals?id=${key}`,
    created_at: "2026-11-17T08:00:00Z",
    read: false,
    ...patch,
  };
}

function feed(items: NotificationItem[], patch: Partial<NotificationFeed> = {}): NotificationFeed {
  return { items, unread: items.filter((i) => !i.read).length, cursor: "c1", in_app: true, ...patch };
}

function Where() {
  const loc = useLocation();
  return <p data-testid="where">{loc.pathname + loc.search}</p>;
}

let client: QueryClient;

function renderCenter() {
  client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={["/overview"]}>
        <NotificationCenter />
        <Where />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

/** Lần poll kế tiếp trả `next`. */
async function poll(next: NotificationFeed) {
  vi.mocked(notificationsApi.list).mockResolvedValue(next);
  await act(async () => {
    await client.refetchQueries({ queryKey: NOTIFICATIONS_QUERY_KEY });
  });
}

const OLD = item("approval:old");

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(notificationsApi.list).mockResolvedValue(feed([OLD]));
  vi.mocked(notificationsApi.markRead).mockResolvedValue(undefined);
  vi.mocked(notificationsApi.markAllRead).mockResolvedValue(undefined);
});

describe("NotificationCenter — toast", () => {
  it("lần nạp đầu KHÔNG bật toast, chuông vẫn đếm chưa đọc (R-7)", async () => {
    renderCenter();
    expect(await screen.findByRole("button", { name: "Thông báo, 1 chưa đọc" })).toBeTruthy();
    expect(screen.queryAllByTestId("notification-toast")).toHaveLength(0);
    expect(notificationsApi.list).toHaveBeenCalledWith({ limit: 30 });
  });

  it("poll sau có phiếu mới ⇒ toast + làm mới badge phiếu chờ duyệt", async () => {
    renderCenter();
    await screen.findByRole("button", { name: "Thông báo, 1 chưa đọc" });
    const invalidate = vi.spyOn(client, "invalidateQueries");
    await poll(feed([item("approval:new"), OLD]));
    const toast = await screen.findByTestId("notification-toast");
    expect(within(toast).getByText("Phiếu duyệt mới")).toBeTruthy();
    expect(within(toast).getByText("Đối soát ví điện tử — bước Duyệt chênh lệch")).toBeTruthy();
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ["approvals", "pending"] });
  });

  it("ca bắt đầu / hoàn thành (toast:false) ⇒ không toast nhưng vẫn vào chuông", async () => {
    renderCenter();
    await screen.findByRole("button", { name: "Thông báo, 1 chưa đọc" });
    await poll(feed([
      item("run:r1:created", { kind: "run_started", severity: "info", toast: false, href: "/runs/r1" }),
      item("run:r1:succeeded", { kind: "run_succeeded", severity: "info", toast: false, href: "/runs/r1" }),
      OLD,
    ]));
    expect(await screen.findByRole("button", { name: "Thông báo, 3 chưa đọc" })).toBeTruthy();
    expect(screen.queryAllByTestId("notification-toast")).toHaveLength(0);
  });

  it("mục CŨ chỉ trượt vào danh sách (mục mới hơn biến mất) hoặc đã đọc ⇒ không toast (R-7)", async () => {
    vi.mocked(notificationsApi.list).mockResolvedValue(feed([item("approval:new", { created_at: "2026-11-17T08:00:00Z" })]));
    renderCenter();
    await screen.findByRole("button", { name: "Thông báo, 1 chưa đọc" });
    await poll(feed([
      item("run:r9:failed", { kind: "run_failed", severity: "error", href: "/runs/r9", created_at: "2026-11-15T08:00:00Z" }),
      item("approval:read", { read: true }),
    ]));
    await screen.findByRole("button", { name: "Thông báo, 1 chưa đọc" });
    expect(screen.queryAllByTestId("notification-toast")).toHaveLength(0);
  });

  it("gỡ rồi gắn lại chuông (cache còn) ⇒ không bật toast cho mục đã có (R-7)", async () => {
    renderCenter();
    await screen.findByRole("button", { name: "Thông báo, 1 chưa đọc" });
    render(
      <QueryClientProvider client={client}>
        <MemoryRouter><NotificationCenter /></MemoryRouter>
      </QueryClientProvider>,
    );
    await waitFor(() => expect(screen.getAllByRole("button", { name: "Thông báo, 1 chưa đọc" })).toHaveLength(2));
    expect(screen.queryAllByTestId("notification-toast")).toHaveLength(0);
  });

  it("in_app=false ⇒ không toast (R-6)", async () => {
    renderCenter();
    await screen.findByRole("button", { name: "Thông báo, 1 chưa đọc" });
    await poll(feed([item("approval:new"), OLD], { in_app: false }));
    await screen.findByRole("button", { name: "Thông báo, 2 chưa đọc" });
    expect(screen.queryAllByTestId("notification-toast")).toHaveLength(0);
  });

  it("tối đa 3 toast + viên '+N thông báo khác' mở panel và ẩn toast", async () => {
    renderCenter();
    await screen.findByRole("button", { name: "Thông báo, 1 chưa đọc" });
    const fresh = ["a", "b", "c", "d", "e"].map((k) => item(`approval:${k}`));
    await poll(feed([...fresh, OLD]));
    await waitFor(() => expect(screen.getAllByTestId("notification-toast")).toHaveLength(3));
    fireEvent.click(screen.getByRole("button", { name: "+2 thông báo khác" }));
    expect(await screen.findByRole("dialog", { name: /Thông báo/ })).toBeTruthy();
    expect(screen.queryAllByTestId("notification-toast")).toHaveLength(0);
  });

  it("toast lỗi nằm trong vùng aria-live assertive, toast khác trong polite (R-9)", async () => {
    renderCenter();
    await screen.findByRole("button", { name: "Thông báo, 1 chưa đọc" });
    await poll(feed([
      item("run:r2:failed", { kind: "run_failed", severity: "error", href: "/runs/r2" }),
      item("approval:new"),
      OLD,
    ]));
    const failed = (await screen.findByText("Ca làm lỗi")).closest("[aria-live]");
    expect(failed?.getAttribute("aria-live")).toBe("assertive");
    expect(screen.getByText("Phiếu duyệt mới").closest("[aria-live]")?.getAttribute("aria-live")).toBe("polite");
  });

  it("bấm link trên toast ⇒ đánh dấu đã đọc + điều hướng qua router", async () => {
    renderCenter();
    await screen.findByRole("button", { name: "Thông báo, 1 chưa đọc" });
    await poll(feed([item("run:r3:failed", { kind: "run_failed", severity: "error", href: "/runs/r3" }), OLD]));
    fireEvent.click(await screen.findByRole("button", { name: "Xem ca làm" }));
    expect(screen.getByTestId("where").textContent).toBe("/runs/r3");
    await waitFor(() => expect(notificationsApi.markRead).toHaveBeenCalledWith(["run:r3:failed"]));
    expect(screen.queryAllByTestId("notification-toast")).toHaveLength(0);
  });
});

describe("NotificationCenter — chuông + panel", () => {
  it("badge hiện 99+ khi vượt 99", async () => {
    vi.mocked(notificationsApi.list).mockResolvedValue(feed([OLD], { unread: 150 }));
    renderCenter();
    await screen.findByRole("button", { name: "Thông báo, 150 chưa đọc" });
    expect(screen.getByTestId("notification-badge").textContent).toBe("99+");
  });

  it("không có mục chưa đọc ⇒ nhãn 'Thông báo', không badge; panel trống nói rõ", async () => {
    vi.mocked(notificationsApi.list).mockResolvedValue(feed([]));
    renderCenter();
    fireEvent.click(await screen.findByRole("button", { name: "Thông báo" }));
    expect(screen.queryByTestId("notification-badge")).toBeNull();
    expect(await screen.findByText("Không có thông báo mới")).toBeTruthy();
    expect(screen.getByText("Hiển thị thông báo trong 7 ngày gần nhất")).toBeTruthy();
  });

  it("đánh dấu một dòng đã đọc ⇒ gọi API với đúng khoá, số chưa đọc giảm ngay", async () => {
    vi.mocked(notificationsApi.list).mockResolvedValue(feed([OLD, item("approval:two")]));
    renderCenter();
    const bell = await screen.findByRole("button", { name: "Thông báo, 2 chưa đọc" });
    fireEvent.click(bell);
    expect(bell.getAttribute("aria-expanded")).toBe("true");
    const panel = await screen.findByRole("dialog", { name: /Thông báo/ });
    // Server sau khi ghi: lần đọc lại (onSettled) trả đúng trạng thái đã đọc.
    vi.mocked(notificationsApi.list).mockResolvedValue(feed([{ ...OLD, read: true }, item("approval:two")]));
    fireEvent.click(within(panel).getAllByRole("button", { name: "Đánh dấu đã đọc" })[0]);
    await waitFor(() => expect(notificationsApi.markRead).toHaveBeenCalledWith(["approval:old"]));
    expect(await screen.findByRole("button", { name: "Thông báo, 1 chưa đọc" })).toBeTruthy();
  });

  it("'Đánh dấu tất cả đã đọc' ⇒ gọi API all, badge biến mất", async () => {
    vi.mocked(notificationsApi.list).mockResolvedValue(feed([OLD, item("approval:two")]));
    renderCenter();
    fireEvent.click(await screen.findByRole("button", { name: "Thông báo, 2 chưa đọc" }));
    vi.mocked(notificationsApi.list).mockResolvedValue(feed([{ ...OLD, read: true }]));
    fireEvent.click(await screen.findByRole("button", { name: "Đánh dấu tất cả đã đọc" }));
    await waitFor(() => expect(notificationsApi.markAllRead).toHaveBeenCalledTimes(1));
    await waitFor(() => expect(screen.queryByTestId("notification-badge")).toBeNull());
  });

  it("bấm một dòng ⇒ đóng panel, điều hướng tới href", async () => {
    renderCenter();
    fireEvent.click(await screen.findByRole("button", { name: "Thông báo, 1 chưa đọc" }));
    const panel = await screen.findByRole("dialog", { name: /Thông báo/ });
    fireEvent.click(within(panel).getByRole("button", { name: /Phiếu duyệt mới/ }));
    expect(screen.getByTestId("where").textContent).toBe("/approvals?id=approval:old");
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("Esc đóng panel và trả focus về chuông; panel nhận focus khi mở (R-9)", async () => {
    renderCenter();
    const bell = await screen.findByRole("button", { name: "Thông báo, 1 chưa đọc" });
    fireEvent.click(bell);
    const panel = await screen.findByRole("dialog", { name: /Thông báo/ });
    expect(panel.contains(document.activeElement)).toBe(true);
    fireEvent.keyDown(document.activeElement as Element, { key: "Escape" });
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(document.activeElement).toBe(bell);
    expect(bell.getAttribute("aria-expanded")).toBe("false");
  });

  it("Tab / Shift+Tab xoay vòng trong panel (focus trap, R-9)", async () => {
    vi.mocked(notificationsApi.list).mockResolvedValue(feed([OLD, item("approval:two")]));
    renderCenter();
    fireEvent.click(await screen.findByRole("button", { name: "Thông báo, 2 chưa đọc" }));
    const panel = await screen.findByRole("dialog", { name: /Thông báo/ });
    const nodes = within(panel).getAllByRole("button");
    const last = nodes[nodes.length - 1];
    last.focus();
    fireEvent.keyDown(last, { key: "Tab" });
    expect(document.activeElement).toBe(nodes[0]);
    fireEvent.keyDown(nodes[0], { key: "Tab", shiftKey: true });
    expect(document.activeElement).toBe(last);
  });

  it("bấm ra ngoài panel ⇒ đóng", async () => {
    renderCenter();
    fireEvent.click(await screen.findByRole("button", { name: "Thông báo, 1 chưa đọc" }));
    await screen.findByRole("dialog", { name: /Thông báo/ });
    fireEvent.mouseDown(screen.getByTestId("where"));
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("không có QueryClient (shell dựng trần trong test) ⇒ không render gì", () => {
    const { container } = render(<MemoryRouter><NotificationCenter /></MemoryRouter>);
    expect(container.innerHTML).toBe("");
  });
});
