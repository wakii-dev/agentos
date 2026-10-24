/**
 * teach-compose-v2 T-23 — chip "đang nói về C" + xác nhận định tuyến (R-33 · R-31; D-35 · D-36).
 * Đỏ khi gỡ: chip không theo con trỏ; nút chọn bước không gửi tham chiếu chữ cái; mở khoá
 * không phải cú bấm của người dạy.
 */
import { describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { TeachRouteConfirm } from "@/components/teach/TeachRouteConfirm";
import type { TeachLoopView, TeachSkillView } from "@/lib/teachLessonApi";

function skill(letter: string, state: TeachSkillView["state"] = "proposed"): TeachSkillView {
  return {
    element_id: `el_${letter}`, letter, name: `Bước ${letter}`, kind: "clean", state, corrections: 0,
    explanation: { inputs: [], rule_text: "", output: [] }, element_digest: "d", open_questions: [],
  };
}

function view(extra: Partial<TeachLoopView> = {}): TeachLoopView {
  return {
    phase: "skills", cursor: "el_C", ir_digest: "ir", draft_version: 2,
    skills: [skill("A", "locked"), skill("B"), skill("C")],
    resume: { updated_at: "2026-10-23T08:00:00Z", updated_by: null, draft_version: 2 },
    pending_route: null, pending_unlock: null, ...extra,
  };
}

describe("TeachRouteConfirm", () => {
  it("chip nói kỹ năng ở con trỏ", () => {
    render(<TeachRouteConfirm view={view()} busy={false} onSay={vi.fn()} onUnlock={vi.fn()} />);
    expect(screen.getByTestId("route-chip").textContent).toContain("Đang nói về C · Bước C");
  });

  it("đề xuất định tuyến ⇒ hỏi, chọn bước gửi “Bước B” vào hội thoại", async () => {
    const onSay = vi.fn();
    render(<TeachRouteConfirm view={view({ pending_route: { turn: 7, proposed: "el_B", candidates: ["el_B", "el_C"] } })} busy={false} onSay={onSay} onUnlock={vi.fn()} />);
    expect(screen.getByTestId("pending-route").textContent).toContain("bước B · Bước B — đúng không?");
    await userEvent.click(screen.getByRole("button", { name: "B · Bước B" }));
    expect(onSay).toHaveBeenCalledWith("Bước B");
  });

  it("lời sửa nhắm bước đã khoá ⇒ chỉ cú bấm Mở khoá mới mở", async () => {
    const onUnlock = vi.fn();
    render(<TeachRouteConfirm view={view({ pending_unlock: { element_id: "el_A", turn: 8 } })} busy={false} onSay={vi.fn()} onUnlock={onUnlock} />);
    expect(onUnlock).not.toHaveBeenCalled();
    await userEvent.click(screen.getByRole("button", { name: "Mở khoá A" }));
    expect(onUnlock).toHaveBeenCalledWith("el_A");
  });
});
