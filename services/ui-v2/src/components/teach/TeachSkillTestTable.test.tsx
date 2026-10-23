/**
 * teach-compose-v2 T-23 — bảng trước/sau + lý do từng dòng (R-18 · R-19). Đỏ khi gỡ: lý do vẫn
 * hiện khi `explain_mismatch`; mất số dòng mẫu / kết quả từng dòng; cắt bảng mà không nói.
 */
import { describe, expect, it } from "vitest";
import { render, screen, within } from "@testing-library/react";
import { TeachSkillTestTable } from "@/components/teach/TeachSkillTestTable";
import type { TeachSkillTest } from "@/lib/teachLessonApi";

const TEST: TeachSkillTest = {
  result: "pass", test_digest: "t", rows_before: 5, rows_after: 4, truncated: false,
  table: {
    columns: ["Mã đơn", "Chênh lệch"],
    rows: [
      { row: 1, outcome: "kept", cells: ["D1", 200], reasons: [{ code: "cmp_true", text: "dòng 1 giữ vì Chênh lệch = 200 ≤ 1.000", values: { left: 200 } }] },
      { row: 3, outcome: "dropped", cells: ["D3", 1500], reasons: [{ code: "cmp_false", text: "dòng 3 bị loại vì Chênh lệch = 1.500 > 1.000", values: { left: 1500 } }] },
    ],
  },
};

describe("TeachSkillTestTable", () => {
  it("mỗi dòng: số dòng mẫu, kết quả, ô (vi-VN), lý do", () => {
    render(<TeachSkillTestTable test={TEST} letter="B" />);
    const table = screen.getByRole("table", { name: "Bài kiểm tra bước B trên dòng mẫu" });
    const rows = within(table).getAllByRole("row");
    expect(rows).toHaveLength(3);
    expect(rows[2]!.textContent).toContain("Loại");
    expect(rows[2]!.textContent).toContain("1.500");
    expect(rows[2]!.textContent).toContain("dòng 3 bị loại vì Chênh lệch = 1.500 > 1.000");
    expect(screen.getByText(/5 → 4 dòng/)).toBeTruthy();
  });

  it("explain_mismatch ⇒ không hiện lý do nào (fail-loud)", () => {
    render(<TeachSkillTestTable test={{ ...TEST, result: "explain_mismatch" }} letter="B" />);
    expect(screen.queryByText(/bị loại vì/)).toBeNull();
    expect(screen.getByRole("status").textContent).toContain("chưa khoá được");
  });

  it("bảng bị cắt ⇒ nói rõ", () => {
    render(<TeachSkillTestTable test={{ ...TEST, truncated: true }} letter="B" />);
    expect(screen.getByText(/đã cắt bớt/)).toBeTruthy();
  });
});
