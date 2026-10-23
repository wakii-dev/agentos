/**
 * teach-compose-v2 T-23 — đồ thị SVG dựng từ cạnh IR (R-22 · R-26). Đỏ khi gỡ: cạnh không theo
 * dữ liệu; node không bấm được; vẽ cạnh trỏ tới chữ cái không tồn tại.
 */
import { describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { TeachProcessGraph } from "@/components/teach/TeachProcessGraph";
import type { TeachSkillView } from "@/lib/teachLessonApi";

function skill(letter: string, state: TeachSkillView["state"] = "proposed"): TeachSkillView {
  return {
    element_id: `el_${letter}`, letter, name: `Bước ${letter}`, kind: "clean", state, corrections: 0,
    explanation: { inputs: [], rule_text: "", output: [] }, element_digest: "d", open_questions: [],
  };
}

describe("TeachProcessGraph", () => {
  it("vẽ đúng cạnh của dữ liệu, bỏ cạnh tới chữ cái lạ; bấm node ⇒ chọn kỹ năng", async () => {
    const onSelect = vi.fn();
    const { container } = render(
      <TeachProcessGraph skills={[skill("A", "locked"), skill("B"), skill("C")]} edges={[["A", "C"], ["B", "C"], ["C", "Z"]]} label="Đồ thị" onSelect={onSelect} />,
    );
    const edges = [...container.querySelectorAll("[data-edge]")].map((el) => el.getAttribute("data-edge"));
    expect(edges).toEqual(["A->C", "B->C"]);
    expect(container.querySelector("[data-node=C]")!.getAttribute("transform")).not.toBe(container.querySelector("[data-node=A]")!.getAttribute("transform"));
    await userEvent.click(screen.getByRole("button", { name: "A · Bước A · Đã khoá" }));
    expect(onSelect).toHaveBeenCalledWith("el_A");
  });

  it("không kỹ năng ⇒ không vẽ", () => {
    const { container } = render(<TeachProcessGraph skills={[]} edges={[]} label="Đồ thị" />);
    expect(container.querySelector("svg")).toBeNull();
  });
});
