/**
 * TeachDraftCard (cowork-teach-ux-3 A2/B1/B2): khối các bước + dữ liệu mẫu
 * (hỏi–đáp đã chuyển sang khung chat), nút gỡ file mẫu (aria-label), nút "Sửa
 * chi tiết trên Portal" ở header, ẩn khối rỗng, trạng thái rỗng không bịa.
 */
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";

import { teachDraftView } from "../teachDraftModel";
import { TeachDraftCard } from "./TeachDraftCard";

afterEach(cleanup);

const DRAFT = teachDraftView({
  ok: true,
  data: {
    analysis: {
      summary: "Mỗi sáng đối soát sổ phụ MB",
      data_sources: [{ name: "Sổ phụ MB", description: "tải từ ngân hàng" }],
      business_rules: [{ condition: "lệch > 0", action: "gắn cờ" }],
      clarification_needed: ["Ngân hàng nào?"],
    },
    team_proposal: {
      skills: [{ id: "s1", name: "Lấy sổ phụ", skill_type: "fetch", mission: "tải MB" }],
    },
    uploaded_samples: [
      { slot: "input", filename: "sao-ke.xlsx", columns: ["Ngày", "Số tiền"] },
      { slot: "output", filename: "ket-qua.xlsx", columns: ["Khớp"] },
    ],
  },
});

describe("TeachDraftCard", () => {
  it("hiện khối các bước + dữ liệu mẫu (tách đầu vào & đầu ra); hỏi–đáp đã về chat nên KHÔNG còn khối hiểu việc", () => {
    render(
      <TeachDraftCard draft={DRAFT} busy={false} onRemoveSample={vi.fn()} onOpenPortal={vi.fn()} />,
    );
    expect(screen.queryByTestId("teach-understanding")).toBeNull();
    expect(screen.getByTestId("teach-steps").textContent).toContain("Lấy sổ phụ");
    expect(screen.getByTestId("teach-samples-input").textContent).toContain("sao-ke.xlsx");
    expect(screen.getByTestId("teach-samples-output").textContent).toContain("ket-qua.xlsx");
  });

  it("nút gỡ dữ liệu mẫu có aria-label và gọi callback đúng slot + filename", () => {
    const onRemoveSample = vi.fn();
    render(
      <TeachDraftCard draft={DRAFT} busy={false} onRemoveSample={onRemoveSample} onOpenPortal={vi.fn()} />,
    );
    const remove = screen.getByRole("button", { name: "Gỡ dữ liệu mẫu sao-ke.xlsx" });
    fireEvent.click(remove);
    expect(onRemoveSample).toHaveBeenCalledWith("input", "sao-ke.xlsx");
  });

  it("nút gỡ bị vô hiệu khi busy", () => {
    render(
      <TeachDraftCard draft={DRAFT} busy onRemoveSample={vi.fn()} onOpenPortal={vi.fn()} />,
    );
    expect((screen.getByTestId("teach-sample-remove-input") as HTMLButtonElement).disabled).toBe(true);
  });

  it("nút Mở trên portal gọi callback", () => {
    const onOpenPortal = vi.fn();
    render(
      <TeachDraftCard draft={DRAFT} busy={false} onRemoveSample={vi.fn()} onOpenPortal={onOpenPortal} />,
    );
    fireEvent.click(screen.getByTestId("teach-open-portal"));
    expect(onOpenPortal).toHaveBeenCalledTimes(1);
  });

  it("bản nháp rỗng → trạng thái rỗng + vẫn có nút mở portal, không có khối dữ liệu", () => {
    const empty = teachDraftView({ ok: true, data: {} });
    render(
      <TeachDraftCard draft={empty} busy={false} onRemoveSample={vi.fn()} onOpenPortal={vi.fn()} />,
    );
    expect(screen.queryByTestId("teach-draft")).toBeNull();
    expect(screen.getByTestId("teach-open-portal")).toBeTruthy();
  });

  it("0 bước → ẩn hẳn khối 'Các bước' (R-4)", () => {
    // Có hiểu việc để không rơi vào trạng thái rỗng, nhưng chưa dựng bước nào.
    const noSteps = teachDraftView({
      ok: true,
      data: { analysis: { summary: "Mỗi sáng đối soát" } },
    });
    render(
      <TeachDraftCard draft={noSteps} busy={false} onRemoveSample={vi.fn()} onOpenPortal={vi.fn()} />,
    );
    expect(screen.queryByTestId("teach-steps")).toBeNull();
    expect(screen.queryByText("Các bước sẽ làm")).toBeNull();
  });

  it("khối đầu ra rỗng bị ẩn hẳn (B2), khối đầu vào vẫn hiện", () => {
    const inputOnly = teachDraftView({
      ok: true,
      data: {
        analysis: { summary: "x" },
        uploaded_samples: [{ slot: "input", filename: "a.xlsx", columns: [] }],
      },
    });
    render(
      <TeachDraftCard draft={inputOnly} busy={false} onRemoveSample={vi.fn()} onOpenPortal={vi.fn()} />,
    );
    expect(screen.getByTestId("teach-samples-input").textContent).toContain("a.xlsx");
    expect(screen.queryByTestId("teach-samples-output")).toBeNull();
  });
});
