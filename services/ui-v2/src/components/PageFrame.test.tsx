/**
 * Khung trang "đầu cố định + vùng cuộn" và nút ⓘ của PageHeader (spec approval-ux-wave-3 B-1 · B-2).
 */
import { describe, expect, it } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import { PageFrame } from "@/components/PageFrame";
import { FAB_CLEARANCE_LG_CLASS } from "@/components/feedback/FeedbackButton";
import { ShellPageProvider, useShellFramedValue } from "@/components/shell/ShellPageContext";
import { PageHeader } from "@/components/ui";
import { SHELL_PAGE_HEIGHT_CLASS } from "@/lib/shellLayout";

describe("PageFrame — đầu cố định, thân cuộn riêng", () => {
  it("đầu shrink-0, thân min-h-0 flex-1 cuộn; cao theo SHELL_PAGE_HEIGHT_CLASS, không cuộn đôi", () => {
    render(<PageFrame head={<h1>Đầu</h1>} className="ao-rise"><p>Danh sách</p></PageFrame>);
    const frame = screen.getByTestId("page-frame");
    const head = screen.getByTestId("page-frame-head");
    const body = screen.getByTestId("page-frame-body");
    expect(frame.className).toContain(SHELL_PAGE_HEIGHT_CLASS);
    expect(frame.className).toContain("lg:overflow-hidden");
    expect(frame.className).toContain("ao-rise");
    expect(head.className).toContain("shrink-0");
    expect(head.textContent).toBe("Đầu");
    for (const cls of ["min-h-0", "flex-1", "lg:overflow-y-auto"]) expect(body.className).toContain(cls);
    expect(body.textContent).toBe("Danh sách");
    // Đầu không nằm trong vùng cuộn.
    expect(body.contains(head)).toBe(false);
  });
});

describe("PageFrame — báo khung cho AppShell (một thanh cuộn)", () => {
  function Probe() {
    return <span data-testid="framed">{String(useShellFramedValue())}</span>;
  }
  it("mount ⇒ framed = true; unmount ⇒ về false", () => {
    const { rerender } = render(<ShellPageProvider><Probe /><PageFrame head={<div>d</div>}><p>x</p></PageFrame></ShellPageProvider>);
    expect(screen.getByTestId("framed").textContent).toBe("true");
    rerender(<ShellPageProvider><Probe /></ShellPageProvider>);
    expect(screen.getByTestId("framed").textContent).toBe("false");
  });
  it("thân khung chừa chỗ nút Báo lỗi từ lg", () => {
    render(<PageFrame head={<div>d</div>}><p>x</p></PageFrame>);
    expect(screen.getByTestId("page-frame-body").className).toContain(FAB_CLEARANCE_LG_CLASS);
  });
});

describe("PageHeader — mô tả trang trong nút ⓘ", () => {
  it("mô tả ẩn tới khi bấm ⓘ; aria-expanded + aria-controls; bấm lại đóng", () => {
    render(<PageHeader title="Phiếu duyệt" desc="Mô tả trang." />);
    expect(screen.queryByText("Mô tả trang.")).toBeNull();
    const btn = screen.getByRole("button", { name: "Giới thiệu trang: Phiếu duyệt" });
    expect(btn.getAttribute("aria-expanded")).toBe("false");
    fireEvent.click(btn);
    expect(btn.getAttribute("aria-expanded")).toBe("true");
    const panel = screen.getByText("Mô tả trang.").closest("div");
    expect(panel?.id).toBeTruthy();
    expect(btn.getAttribute("aria-controls")).toBe(panel?.id);
    fireEvent.click(btn);
    expect(screen.queryByText("Mô tả trang.")).toBeNull();
    expect(btn.getAttribute("aria-expanded")).toBe("false");
  });

  it("Esc đóng và trả focus về nút", () => {
    render(<PageHeader title="Phiếu duyệt" desc="Mô tả trang." />);
    const btn = screen.getByRole("button", { name: "Giới thiệu trang: Phiếu duyệt" });
    fireEvent.click(btn);
    (document.body as HTMLElement).focus();
    fireEvent.keyDown(document, { key: "Escape" });
    expect(screen.queryByText("Mô tả trang.")).toBeNull();
    expect(document.activeElement).toBe(btn);
  });

  it("không có desc ⇒ không có nút ⓘ; descInline ⇒ dòng dữ liệu hiện sẵn, không nút", () => {
    const { rerender } = render(<PageHeader title="Trang" />);
    expect(screen.queryByRole("button")).toBeNull();
    rerender(<PageHeader title="Ca làm" desc="Bắt đầu lúc 10:00" descInline />);
    expect(screen.getByText("Bắt đầu lúc 10:00")).toBeTruthy();
    expect(screen.queryByRole("button")).toBeNull();
  });

  it("descIsUserContent gắn data-i18n trên đoạn trong ⓘ", () => {
    render(<PageHeader title="Quy trình" desc="Do người dùng viết" descIsUserContent />);
    fireEvent.click(screen.getByRole("button", { name: "Giới thiệu trang: Quy trình" }));
    expect(screen.getByText("Do người dùng viết").getAttribute("data-i18n")).toBe("user-content");
  });
});
