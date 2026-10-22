/**
 * TeachDraftCard (spec cowork-teach-draft-samples R-3/R-4): ba khối hiểu việc /
 * các bước / file mẫu, nút gỡ file mẫu (có aria-label), nút mở portal, và trạng
 * thái rỗng không bịa.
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
    ],
  },
});

describe("TeachDraftCard", () => {
  it("hiện cả ba khối: hiểu việc, các bước, file mẫu", () => {
    render(
      <TeachDraftCard draft={DRAFT} busy={false} onRemoveSample={vi.fn()} onOpenPortal={vi.fn()} />,
    );
    expect(screen.getByTestId("teach-understanding").textContent).toContain("đối soát sổ phụ MB");
    expect(screen.getByTestId("teach-steps").textContent).toContain("Lấy sổ phụ");
    expect(screen.getByTestId("teach-samples").textContent).toContain("sao-ke.xlsx");
  });

  it("nút gỡ file mẫu có aria-label và gọi callback đúng slot + filename", () => {
    const onRemoveSample = vi.fn();
    render(
      <TeachDraftCard draft={DRAFT} busy={false} onRemoveSample={onRemoveSample} onOpenPortal={vi.fn()} />,
    );
    const remove = screen.getByRole("button", { name: "Gỡ file mẫu sao-ke.xlsx" });
    fireEvent.click(remove);
    expect(onRemoveSample).toHaveBeenCalledWith("input", "sao-ke.xlsx");
  });

  it("nút gỡ bị vô hiệu khi busy", () => {
    render(
      <TeachDraftCard draft={DRAFT} busy onRemoveSample={vi.fn()} onOpenPortal={vi.fn()} />,
    );
    expect((screen.getByTestId("teach-sample-remove") as HTMLButtonElement).disabled).toBe(true);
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
});
