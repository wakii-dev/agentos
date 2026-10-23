/**
 * teach-compose-v2 T-23 — thẻ kỹ năng (R-17 · R-20 · R-21). Đỏ khi gỡ: nút khoá hiện khi chưa
 * pass; khoá không gửi test_digest; thẻ mất lý do quay về đề xuất; có ô sửa thao tác (INV-2).
 */
import { describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { TeachSkillCard } from "@/components/teach/TeachSkillCard";
import type { TeachSkillTest, TeachSkillView } from "@/lib/teachLessonApi";

const TEST: TeachSkillTest = {
  result: "pass", test_digest: "td_1", rows_before: 5, rows_after: 4, truncated: false,
  table: { columns: ["Mã đơn"], rows: [{ row: 1, outcome: "kept", cells: ["D1"], reasons: [{ code: "r", text: "giữ vì …", values: {} }] }] },
};

function skill(extra: Partial<TeachSkillView> = {}): TeachSkillView {
  return {
    element_id: "el_B", letter: "B", name: "Lọc đơn lỗi", kind: "clean", state: "testing", corrections: 1,
    explanation: { inputs: [{ letter: "A", name: "Nhận đơn", columns: ["Trạng thái"] }], rule_text: "Giữ dòng Trạng thái = Lỗi", output: ["Mã đơn"] },
    element_digest: "e", open_questions: [], ...extra,
  };
}

function renderCard(s: TeachSkillView, handlers = { onTest: vi.fn(), onLock: vi.fn(), onUnlock: vi.fn() }) {
  render(<TeachSkillCard skill={s} isCursor busy={false} {...handlers} />);
  return handlers;
}

describe("TeachSkillCard", () => {
  it("lời giải thích tất định: đầu vào (chữ cái + cột), cách làm, đầu ra", () => {
    renderCard(skill({ test: TEST }));
    expect(screen.getByText(/A · Nhận đơn \(Trạng thái\)/)).toBeTruthy();
    expect(screen.getByTestId("skill-rule").textContent).toBe("Giữ dòng Trạng thái = Lỗi");
  });

  it("pass ⇒ “Đúng rồi” khoá với đúng test_digest", async () => {
    const handlers = renderCard(skill({ test: TEST }));
    await userEvent.click(screen.getByRole("button", { name: /Đúng rồi — khoá bước này/ }));
    expect(handlers.onLock).toHaveBeenCalledWith("td_1");
  });

  it("fail ⇒ không có nút khoá, chỉ chạy lại + sửa bằng lời", () => {
    renderCard(skill({ test: { ...TEST, result: "fail" } }));
    expect(screen.queryByRole("button", { name: /khoá bước này/ })).toBeNull();
    expect(screen.getByRole("button", { name: /Chạy kiểm tra lại/ })).toBeTruthy();
    expect(screen.getByRole("button", { name: /Sửa bằng lời/ })).toBeTruthy();
  });

  it("đã khoá ⇒ chỉ Mở khoá; lý do quay về đề xuất được nói rõ", async () => {
    const handlers = renderCard(skill({ state: "locked", test: TEST }));
    await userEvent.click(screen.getByRole("button", { name: /Mở khoá để sửa/ }));
    expect(handlers.onUnlock).toHaveBeenCalled();
    expect(screen.queryByRole("button", { name: /Chạy kiểm tra/ })).toBeNull();
    renderCard(skill({ state: "proposed", stale_reason: "upstream_changed" }));
    expect(screen.getByTestId("skill-stale").textContent).toContain("Bước phía trước vừa đổi");
  });

  it("không có ô nhập nào (sửa = lời trong hội thoại, INV-2)", () => {
    const { container } = render(<TeachSkillCard skill={skill({ test: TEST })} isCursor busy={false} onTest={vi.fn()} onLock={vi.fn()} onUnlock={vi.fn()} />);
    expect(container.querySelectorAll("input, textarea, select")).toHaveLength(0);
  });
});
