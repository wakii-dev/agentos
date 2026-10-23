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
