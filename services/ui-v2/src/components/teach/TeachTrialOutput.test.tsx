/**
 * TeachTrialOutput (teach-unpivot-honest-build R-4): câu so cột đầu ra + bảng xem trước.
 */
import { render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { TeachTrialOutput } from "@/components/teach/TeachTrialOutput";
import { trialView } from "@/components/teach/teachDraftModel";

describe("TeachTrialOutput", () => {
  it("mismatch: nêu cột thiếu + bảng xem trước có caption và tiêu đề cột", () => {
    const output = trialView({
      overall_status: "fail",
      output_check: { status: "mismatch", expected_columns: ["Mã nhân viên", "Mã ca"],
        actual_columns: ["STT", "Mã nhân viên"], missing: ["Mã ca"] },
      output_preview: { columns: ["STT", "Mã nhân viên"], rows: [["1", "NV01"], ["2", "NV02"]] },
    })?.output;
    expect(output).toBeTruthy();
    render(<TeachTrialOutput output={output!} />);
    expect(screen.getByTestId("teach-trial-output-check").textContent).toContain("Đầu ra thiếu cột: Mã ca.");
    const table = screen.getByTestId("teach-trial-output-preview");
    expect(within(table).getAllByRole("columnheader").map((th) => th.textContent)).toEqual(["STT", "Mã nhân viên"]);
    expect(within(table).getAllByRole("row")).toHaveLength(3);
    expect(table.querySelector("caption")?.textContent).toContain("2 dòng đầu");
  });
});
