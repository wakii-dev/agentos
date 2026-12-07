import { describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { WarningsList } from "@/components/kb/WarningsList";
import type { KbWarningItem } from "@/lib/kbLifecycleTypes";

const ITEM: KbWarningItem = {
  kind: "audience_unmatched", document_id: 7, display_code: "VB-2026-00007", title: "Quy chế ECOM",
  uploader_username: "hr1", category_id: null, department_slug: null, since: null,
  unmatched: [{ kind: "group", value: "ECOM" }, { kind: "role", value: "x" }],
};

const renderList = (items: KbWarningItem[], unavailable?: Parameters<typeof WarningsList>[0]["unavailable"]) =>
  render(<MemoryRouter><WarningsList items={items} unavailable={unavailable} /></MemoryRouter>);

describe("WarningsList — audience_unmatched (#2737 R-7)", () => {
  it("hiện nhãn, giải thích, mốc '—' và các giá trị không khớp", () => {
    renderList([ITEM]);
    expect(screen.getByText("Quyền xem không khớp danh bạ")).toBeTruthy();
    expect(screen.getByText(/Mở văn bản › Thông tin để sửa Quyền xem/)).toBeTruthy();
    expect(screen.getByText(/Kiểm lúc: —/)).toBeTruthy();
    expect(screen.getByText("Nhóm «ECOM» · Vai trò «x»")).toBeTruthy();
  });

  it("danh bạ không phản hồi ⇒ ghi chú trên danh sách", () => {
    renderList([ITEM], ["audience_unmatched"]);
    expect(screen.getByText("Chưa kiểm được quyền xem của văn bản (danh bạ không phản hồi).")).toBeTruthy();
    expect(screen.getByText("Quyền xem không khớp danh bạ")).toBeTruthy();
  });

  it("danh sách rỗng + không kiểm được ⇒ có ghi chú, KHÔNG nói 'đang ổn'", () => {
    renderList([], ["audience_unmatched"]);
    expect(screen.getByText(/Chưa kiểm được quyền xem/)).toBeTruthy();
    expect(screen.queryByText(/đang ổn/)).toBeNull();
  });

  it("danh sách rỗng + kiểm được ⇒ vẫn nói 'đang ổn'", () => {
    renderList([]);
    expect(screen.getByText(/đang ổn/)).toBeTruthy();
    expect(screen.queryByText(/Chưa kiểm được/)).toBeNull();
  });
});
