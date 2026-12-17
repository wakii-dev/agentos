/**
 * work-intake D19 (review-s3 F-4) — ghi chú dưới bản đồ file và cuối bộ chọn bước thiếu file chép NGUYÊN VĂN nhãn
 * lựa chọn của câu `bank.files` do server trả: `{missing}` = lựa chọn cuối (`options.at(-1)`, D9), `{done}` = lựa
 * chọn đầu (`options[0]`, D10). Nhãn server ở đây cố ý KHÁC chữ mặc định ("Còn thiếu file" / "Đủ file rồi") nên test
 * đỏ khi một trong hai ghi chú bỏ nhãn server hoặc QuestionsView truyền nhầm lựa chọn.
 */
import { describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import type { WorkIntakeDraft } from "@/components/workIntake/useWorkIntakeDraft";
import { initialWorkIntakeState } from "@/components/workIntake/workIntakeReducer";
import type { AskBackQuestion, DuplicateCheck } from "@/lib/workIntakeTypes";

vi.mock("@/components/workIntake/QuestionsRail", () => ({ QuestionsRail: () => null }));

const { QuestionsView } = await import("@/components/workIntake/QuestionsView");

const DONE = "Đã có đủ hết file";
const MISSING = "Vẫn còn file chưa gửi";

const FILES_Q: AskBackQuestion = {
  question_id: "q-files", origin: "bank", field: "output.result", from: "file", file_ref: null, evidence: null,
  text: "File của các bước đã đủ chưa?", options: [DONE, MISSING], allow_other: true, group: null, node_label: "", kind: "files",
};

function draft(): WorkIntakeDraft {
  const base = initialWorkIntakeState("office");
  const step = { ...base.story.steps[0]!, where: "email" as const, actions: ["Mở hộp thư"] };
  return {
    state: {
      ...base, intakeId: "wi-1", revision: 1, status: "asking", story: { ...base.story, steps: [step] },
      questions: [FILES_Q], answers: { [FILES_Q.question_id]: { question_id: FILES_Q.question_id, choice: MISSING, other_text: null } },
      missingFiles: { [step.key]: "" },
    },
    dispatch: vi.fn(), settings: undefined, loading: false, loadError: null, actionError: null, busy: false,
    flush: vi.fn(async () => true), refresh: vi.fn(async () => {}), ask: vi.fn(async () => null), submit: vi.fn(async () => null),
    uploadFiles: vi.fn(async () => true), removeFile: vi.fn(async () => {}), removeStep: vi.fn(async () => {}),
    ackDuplicate: vi.fn(async () => true),
  } as WorkIntakeDraft;
}

describe("QuestionsView — nhãn lựa chọn của server trong hai ghi chú (D19)", () => {
  it("FileMap ghi chú nêu lựa chọn cuối; MissingFilePicker ghi chú nêu lựa chọn đầu", () => {
    const { container } = render(<MemoryRouter><QuestionsView draft={draft()} /></MemoryRouter>);
    const notes = [...container.querySelectorAll(".wi-fmap > .wi-note, .wi-ms > .wi-note")].map((n) => n.textContent ?? "");
    expect(notes).toHaveLength(2);
    const [mapNote, pickerNote] = notes;
    expect(mapNote).toContain(`"${MISSING}"`);
    expect(mapNote).not.toContain("Còn thiếu file");
    expect(pickerNote).toContain(`"${DONE}"`);
    expect(pickerNote).not.toContain("Đủ file rồi");
    expect(screen.getByRole("group", { name: /Thiếu file ở bước nào\?/ })).toBeTruthy();
  });
});

function check(over: Partial<DuplicateCheck>): DuplicateCheck {
  return {
    check_id: "wdc_1", checked_at: "2026-12-17T00:00:00Z", input_hash: "h", level: "possible", status: "ok", note: null,
    candidates: [{
      kind: "workflow", ref: "workflow:t2/wf_1", name: "Đối soát quỹ", tenant_id: "t2", tenant_name: "FPTShop", status: "published",
      owner: null, similarity: 0.8, lexical: null, systems_overlap: null, output_match: null, same_submitter: null,
    } as DuplicateCheck["candidates"][number]],
    ...over,
  };
}
function renderWith(dup: DuplicateCheck | null) {
  const d = draft();
  const { container } = render(<MemoryRouter><QuestionsView draft={{ ...d, state: { ...d.state, duplicateCheck: dup, duplicateAck: null } }} /></MemoryRouter>);
  return container;
}
describe("QuestionsView — dấu * chỉ ở thẻ cảnh báo trùng (#3332, luật BE submit)", () => {
  it.each([
    ["có ứng viên", check({}), true],
    ["chưa kiểm được", check({ status: "unavailable", level: "none", candidates: [] }), true],
    ["không thấy", check({ level: "none", candidates: [] }), false],
    ["chưa kiểm trùng", null, false],
  ])("%s", (_name, dup, starred) => {
    const c = renderWith(dup);
    const stars = c.querySelectorAll(".wi-req");
    expect(stars).toHaveLength(starred ? 1 : 0);
    if (starred) expect(stars[0]!.closest("[data-testid=wi-dup-card]")).not.toBeNull();
    expect(c.querySelector(".wi-mark-legend") !== null).toBe(starred);
  });
});
