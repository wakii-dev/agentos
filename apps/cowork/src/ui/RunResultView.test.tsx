/**
 * RunResultView (cowork-teach-trial-preview E1): khi có onDownload, mỗi artifact
 * là nút "Tải {name}" gọi callback theo artifact_id; không có onDownload → text.
 */
import { cleanup, fireEvent, render, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { RunResultCard } from "../cards";
import { RunResultView } from "./RunResultView";

afterEach(cleanup);

const card: RunResultCard = {
  card: "run_result",
  run_id: "run_1",
  numbers: { counts: { rows: 104 } },
  narrative: null,
  narrative_status: "held",
  artifacts: [{ artifact_id: 74, name: "ket-qua.xlsx" }],
};

describe("RunResultView download", () => {
  it("có onDownload → nút 'Tải' gọi callback đúng artifact_id", () => {
    const onDownload = vi.fn();
    const { container } = render(<RunResultView card={card} onDownload={onDownload} />);
    const btn = within(container).getByTestId("run-result-download");
    expect(btn.textContent).toContain("ket-qua.xlsx");
    fireEvent.click(btn);
    expect(onDownload).toHaveBeenCalledWith(74);
  });

  it("không có onDownload → chỉ hiện tên file (không nút)", () => {
    const { container } = render(<RunResultView card={card} />);
    expect(within(container).queryByTestId("run-result-download")).toBeNull();
    expect(within(container).getByTestId("run-result-artifacts").textContent).toContain("ket-qua.xlsx");
  });
});

describe("RunResultView results (chat-run-result-tables R-4/R-9)", () => {
  const table = {
    step_id: "s1", title: "Kết luận", status: "succeeded", columns: ["reason"],
    rows: [["Đã thu đủ."]], row_count: 1, truncated: false, headline_column: "reason",
  };

  it("thẻ không có results ⇒ vẽ như cũ (không có vùng bảng)", () => {
    const { container } = render(<RunResultView card={card} />);
    expect(within(container).queryByTestId("run-results")).toBeNull();
    expect(within(container).getByTestId("run-result-counts").textContent).toContain("104");
  });

  it("có results ⇒ bảng hiện ở cả bản đầy đủ lẫn bản tóm tắt của chat", () => {
    for (const variant of ["full", "summary"] as const) {
      const { container, unmount } = render(<RunResultView card={{ ...card, results: [table] }} variant={variant} />);
      expect(within(container).getByTestId("run-results-conclusion").textContent).toBe("Kết luận: Đã thu đủ.");
      unmount();
    }
  });
});
