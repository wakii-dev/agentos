/**
 * TrialOutputView (teach-unpivot-honest-build R-4): câu so cột đầu ra + bảng xem trước.
 */
import { cleanup, render, within } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";

import { TrialOutputView } from "./TrialOutputView";

afterEach(cleanup);

describe("TrialOutputView", () => {
  it("mismatch: nêu cột thiếu, cột mong muốn/thật, và bảng xem trước có caption", () => {
    const { container } = render(
      <TrialOutputView
        check={{ status: "mismatch", expected: ["Mã nhân viên", "Mã ca"], actual: ["STT", "Mã nhân viên"],
          missing: ["Mã ca"], extra: ["STT"] }}
        preview={{ columns: ["STT", "Mã nhân viên"], rows: [["1", "NV01"], ["2", "NV02"]] }}
      />,
    );
    const check = within(container).getByTestId("teach-trial-output-check");
    expect(check.textContent).toContain("Đầu ra thiếu cột: Mã ca.");
    expect(check.textContent).toContain("Đầu ra mong muốn: Mã nhân viên, Mã ca");
    const table = within(container).getByTestId("teach-trial-output-preview");
    expect(within(table).getAllByRole("columnheader").map((th) => th.textContent)).toEqual(["STT", "Mã nhân viên"]);
    expect(within(table).getAllByRole("row")).toHaveLength(3);
    expect(table.querySelector("caption")?.textContent).toContain("2 dòng đầu");
  });

  it("không có gì để hiện → không render", () => {
    const { container } = render(<TrialOutputView check={null} preview={null} />);
    expect(container.firstChild).toBeNull();
  });
});
