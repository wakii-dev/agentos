/**
 * Toast tự tắt sau 6 giây, dừng đếm khi di chuột/focus vào (spec portal-notifications R-3).
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, fireEvent, render, screen } from "@testing-library/react";
import { ToastStack } from "@/components/notifications/ToastStack";
import type { NotificationItem } from "@/lib/notificationsApi";

const ITEM: NotificationItem = {
  key: "run:r1:failed",
  kind: "run_failed",
  severity: "error",
  toast: true,
  title_key: "notifications.run_failed",
  params: {},
  href: "/runs/r1",
  created_at: "2026-11-17T08:00:00Z",
  read: false,
};

function Harness({ onDismiss }: { onDismiss: (key: string) => void }) {
  return <ToastStack toasts={[ITEM]} hidden={false} onDismiss={onDismiss} onOpen={vi.fn()} onOverflow={vi.fn()} />;
}

beforeEach(() => vi.useFakeTimers());
afterEach(() => vi.useRealTimers());

describe("ToastStack", () => {
  it("tự tắt sau 6 giây", () => {
    const onDismiss = vi.fn();
    render(<Harness onDismiss={onDismiss} />);
    act(() => { vi.advanceTimersByTime(5_999); });
    expect(onDismiss).not.toHaveBeenCalled();
    act(() => { vi.advanceTimersByTime(1); });
    expect(onDismiss).toHaveBeenCalledWith("run:r1:failed");
  });

  it("di chuột vào thì dừng đếm, rời ra thì đếm lại", () => {
    const onDismiss = vi.fn();
    render(<Harness onDismiss={onDismiss} />);
    const toast = screen.getByTestId("notification-toast");
    fireEvent.mouseEnter(toast);
    act(() => { vi.advanceTimersByTime(20_000); });
    expect(onDismiss).not.toHaveBeenCalled();
    fireEvent.mouseLeave(toast);
    act(() => { vi.advanceTimersByTime(6_000); });
    expect(onDismiss).toHaveBeenCalledTimes(1);
  });

  it("nút X đóng ngay; không có tên quy trình ⇒ câu dự phòng", () => {
    const onDismiss = vi.fn();
    render(<Harness onDismiss={onDismiss} />);
    expect(screen.getByText("Quy trình không rõ tên")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Đóng thông báo" }));
    expect(onDismiss).toHaveBeenCalledWith("run:r1:failed");
  });

  it("panel đang mở ⇒ không hiện toast, vùng aria-live vẫn còn", () => {
    render(<ToastStack toasts={[ITEM]} hidden onDismiss={vi.fn()} onOpen={vi.fn()} onOverflow={vi.fn()} />);
    expect(screen.queryByTestId("notification-toast")).toBeNull();
    expect(document.querySelectorAll("[aria-live]")).toHaveLength(2);
  });
});
