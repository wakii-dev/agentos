/**
 * File mẫu (spec ui-ux-polish-wave-2 R-A5): chip tên · số cột trên ô nhập; bấm chip mở bảng xem trước ngay dưới
 * hàng chip (một chip mở một lúc); "+ Thêm file" mở hộp chọn; kéo thả vào bất kỳ đâu trong cột trái do vỏ cột lo.
 */
import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import { TeachDropShell } from "@/components/teach/TeachDropShell";
import { TeachFileDrop } from "@/components/teach/TeachFileDrop";
import type { TeachSamplePreview } from "@/lib/teachApi";
const A: TeachSamplePreview = { slot: "a", filename: "sao-ke.csv", columns: ["ref", "so_tien"], rows: [{ ref: "TX-1001", so_tien: 10 }] };
const B: TeachSamplePreview = { slot: "b", filename: "so-ke-toan.csv", columns: ["ma", "tien", "ngay", "a", "b", "c", "d"], rows: [] };
function mount(samples: TeachSamplePreview[], onFiles = vi.fn(), busy = false) {
  render(<TeachFileDrop samples={samples} busy={busy} onFiles={onFiles} />);
  return onFiles;
}
describe("TeachFileDrop — chip file mẫu (R-A5)", () => {
  it("mỗi file một chip: tên · số cột, nằm trong article của vùng File mẫu; chưa mở thì chưa có bảng", () => {
    mount([A, B]);
    const section = screen.getByRole("region", { name: "File mẫu" });
    const articles = section.querySelectorAll("article");
    expect(articles).toHaveLength(2);
    expect(articles[0].textContent).toContain("sao-ke.csv");
    expect(articles[0].textContent).toContain("2 cột");
    expect(articles[1].textContent).toContain("7 cột");
    expect(screen.queryByRole("table")).toBeNull();
  });
  it("bấm chip mở bảng (aria-expanded), bấm chip khác đóng cái trước, bấm lại đóng", () => {
    mount([A, B]);
    const chipA = screen.getByRole("button", { name: /sao-ke\.csv/ });
    const chipB = screen.getByRole("button", { name: /so-ke-toan\.csv/ });
    expect(chipA.getAttribute("aria-expanded")).toBe("false");
    fireEvent.click(chipA);
    expect(chipA.getAttribute("aria-expanded")).toBe("true");
    expect(screen.getByRole("columnheader", { name: "ref" })).toBeTruthy();
    expect(screen.getByRole("cell", { name: "TX-1001" })).toBeTruthy();
    fireEvent.click(chipB);
    expect(chipA.getAttribute("aria-expanded")).toBe("false");
    expect(chipB.getAttribute("aria-expanded")).toBe("true");
    expect(screen.queryByRole("columnheader", { name: "ref" })).toBeNull();
    // file B: chỉ còn tên cột (không dòng) + ghi chú, và "… và 1 cột nữa".
    expect(screen.getByText(/Các cột trên đọc từ file bạn đã nạp/)).toBeTruthy();
    expect(screen.getByText(/và 1 cột nữa/)).toBeTruthy();
    fireEvent.click(chipB);
    expect(screen.queryByRole("table")).toBeNull();
  });
  it('"Thêm file" kích ô chọn file #teach-sample-files; chọn file ⇒ onFiles', () => {
    const onFiles = mount([A]);
    const input = document.querySelector<HTMLInputElement>("input#teach-sample-files")!;
    expect(input.multiple).toBe(true);
    expect(input.accept).toContain(".csv");
    const click = vi.spyOn(input, "click");
    fireEvent.click(screen.getByRole("button", { name: "Thêm file" }));
    expect(click).toHaveBeenCalledTimes(1);
    const file = new File(["a"], "x.csv");
    fireEvent.change(input, { target: { files: [file] } });
    expect(onFiles).toHaveBeenCalledWith([file]);
  });
  it("đang đọc file ⇒ có spinner; bảng xem trước chỉ cuộn ngang, không overflow-y", () => {
    const { container } = render(<TeachFileDrop samples={[A]} busy onFiles={vi.fn()} />);
    expect(screen.getByText("Đang đọc file mẫu…")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: /sao-ke\.csv/ }));
    expect(container.innerHTML).not.toContain("overflow-y");
    expect(container.querySelector(".overflow-x-auto")).not.toBeNull();
  });
});
describe("TeachDropShell — kéo thả vào cột trái (R-A5)", () => {
  it("thả file vào bất kỳ đâu trong vỏ ⇒ onFiles; kéo ngang ⇒ báo, rời ⇒ hết báo", () => {
    const onFiles = vi.fn();
    render(<TeachDropShell onFiles={onFiles}><p>nội dung</p></TeachDropShell>);
    const shell = screen.getByText("nội dung").parentElement as HTMLElement;
    fireEvent.dragOver(shell);
    expect(shell.dataset.dragging).toBe("true");
    fireEvent.dragLeave(shell);
    expect(shell.dataset.dragging).toBe("false");
    const file = new File(["a"], "x.csv");
    fireEvent.drop(screen.getByText("nội dung"), { dataTransfer: { files: [file] } });
    expect(onFiles).toHaveBeenCalledWith([file]);
  });
});
