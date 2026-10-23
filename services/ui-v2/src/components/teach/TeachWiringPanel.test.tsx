/**
 * teach-compose-v2 T-23 — bước nối dây (R-22 · R-31; D-26 · D-35). Đỏ khi gỡ: xác nhận được khi
 * một kiểm trượt; đề xuất tự áp khi chưa bấm; nút xác nhận không nói bước sẽ mở khoá.
 */
import { describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { TeachWiringPanel } from "@/components/teach/TeachWiringPanel";
import type { TeachLoopView, TeachSkillView, TeachWiringProposal } from "@/lib/teachLessonApi";

function skill(letter: string, state: TeachSkillView["state"], inputs: string[] = []): TeachSkillView {
  return {
    element_id: `el_${letter}`, letter, name: `Bước ${letter}`, kind: "clean", state, corrections: 0,
    explanation: { inputs: inputs.map((l) => ({ letter: l, name: l, columns: [] })), rule_text: "", output: [] },
    element_digest: "d", open_questions: [],
  };
}

function view(wiring?: TeachWiringProposal): TeachLoopView {
  return {
    phase: "wiring", cursor: null, ir_digest: "ir", draft_version: 4,
    skills: [skill("A", "locked"), skill("B", "locked"), skill("C", "locked", ["A"])], wiring,
    resume: { updated_at: "2026-10-23T08:00:00Z", updated_by: null, draft_version: 4 },
    pending_route: null, pending_unlock: null,
  };
}

const PROPOSAL: TeachWiringProposal = {
  proposal_digest: "pd_1", edges: [["A", "C"], ["B", "C"]], source: "llm", confirmed: false,
  readback: "Em hiểu: A → C, B → C.",
  checks: [{ code: "no_cycle", ok: true, letters: [], text: "Không có vòng." }, { code: "reaches_output", ok: true, letters: [], text: "Mọi bước tới kết quả." }],
};

describe("TeachWiringPanel", () => {
  it("gửi câu nối dây bằng lời / nhờ Tím đề xuất — không tự áp", async () => {
    const onPropose = vi.fn();
    const onConfirm = vi.fn();
    render(<TeachWiringPanel view={view()} busy={false} onPropose={onPropose} onConfirm={onConfirm} />);
    await userEvent.type(screen.getByLabelText(/Nói thứ tự bằng chữ cái/), "A rồi C; khi có A và B thì C");
    await userEvent.click(screen.getByRole("button", { name: "Đọc cách nối" }));
    expect(onPropose).toHaveBeenCalledWith("A rồi C; khi có A và B thì C");
    await userEvent.click(screen.getByRole("button", { name: "Nhờ Tím đề xuất" }));
    expect(onPropose).toHaveBeenLastCalledWith(null);
    expect(onConfirm).not.toHaveBeenCalled();
  });

  it("đề xuất LLM: đọc lại + đồ thị + kiểm; xác nhận nêu bước sẽ mở khoá", async () => {
    const onConfirm = vi.fn();
    render(<TeachWiringPanel view={view(PROPOSAL)} busy={false} onPropose={vi.fn()} onConfirm={onConfirm} />);
    expect(screen.getByTestId("wiring-readback").textContent).toBe("Em hiểu: A → C, B → C.");
    expect(screen.getByText(/cần anh\/chị xác nhận/)).toBeTruthy();
    await userEvent.click(screen.getByRole("button", { name: "Xác nhận — sẽ mở khoá C" }));
    expect(onConfirm).toHaveBeenCalledWith("pd_1");
  });

  it("một kiểm trượt ⇒ không xác nhận được", () => {
    const failing = { ...PROPOSAL, checks: [{ code: "no_cycle" as const, ok: false, letters: ["A", "C"], text: "A và C tạo vòng." }] };
    render(<TeachWiringPanel view={view(failing)} busy={false} onPropose={vi.fn()} onConfirm={vi.fn()} />);
    expect((screen.getByRole("button", { name: /Xác nhận/ }) as HTMLButtonElement).disabled).toBe(true);
    expect(screen.getByText(/A và C tạo vòng/)).toBeTruthy();
  });
});
