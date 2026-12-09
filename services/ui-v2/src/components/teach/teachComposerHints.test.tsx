/**
 * Đề xuất của composer (S2-H) hiện ở trang Dạy việc — vẫn là dữ liệu/quyết định của người dạy:
 *   • "Loại thao tác": bản ghi chưa phân loại + `proposed_effect` ⇒ gợi ý + nút "Dùng gợi ý"
 *     (bấm mới lưu); bản ghi đã phân loại ⇒ không gợi ý.
 *   • Bước ② "Các bước" (trước đây thẻ "Quy tắc xử lý file" riêng): `rule_gaps[]` hiện với nhãn
 *     "chưa biểu diễn được" (`TeachRulesPanel` đã gộp vào `TeachStepsStep`, spec ui-ux-polish-wave-2 R-A2).
 *   • "Các bước sẽ làm": thân bước lặp hiện BÊN TRONG node map.
 */
import type { ComponentProps } from "react";
import { describe, expect, it, vi } from "vitest";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { TeachDeviceEffectField } from "@/components/teach/TeachDeviceEffectField";
import { TeachStepsStep } from "@/components/teach/TeachStepsStep";
import { deviceSteps } from "@/components/teach/teachDeviceModel";
import { initialTeachState } from "@/components/teach/teachReducer";
import type { TeachDraft } from "@/lib/teachApi";

// Bài dạy từng bước có test riêng (TeachLessonPanel.test.tsx) và gọi API — ở đây chỉ cần bước ②.
vi.mock("@/components/teach/TeachLessonPanel", () => ({ TeachLessonPanel: () => null }));

function renderSteps(draft: TeachDraft) {
  const props: ComponentProps<typeof TeachStepsStep> = {
    state: { ...initialTeachState, draft },
    dispatch: vi.fn(), onSay: vi.fn(), deviceActions: {} as never, onOpenForm: vi.fn(), sessionId: null,
  };
  return render(<TeachStepsStep {...props} />);
}

const REC = { step_key: "a", recording_id: "rec_1", recorded_here: true, step_count: 3 };

describe("TeachDeviceEffectField — gợi ý loại thao tác", () => {
  it("chưa phân loại + gợi ý ⇒ nút Dùng gợi ý gọi onChange (người dạy bấm mới lưu)", async () => {
    const onChange = vi.fn();
    render(<TeachDeviceEffectField idBase="t" recording={REC} proposed="read" saving={false} error={null} onChange={onChange} />);
    expect(screen.getByTestId("device-effect-proposal").textContent).toContain("Chỉ đọc");
    expect(onChange).not.toHaveBeenCalled();
    await userEvent.click(screen.getByRole("button", { name: "Dùng gợi ý" }));
    expect(onChange).toHaveBeenCalledWith("read");
  });

  it("đã phân loại ⇒ không gợi ý", () => {
    render(<TeachDeviceEffectField idBase="t" recording={{ ...REC, effect: "write" }} proposed="read" saving={false} error={null} onChange={vi.fn()} />);
    expect(screen.queryByTestId("device-effect-proposal")).toBeNull();
  });

  it("chưa phân loại, không có gợi ý ⇒ nút Xác nhận là Ghi; bấm mới gọi onChange('write')", async () => {
    const onChange = vi.fn();
    render(<TeachDeviceEffectField idBase="t" recording={REC} saving={false} error={null} onChange={onChange} />);
    const btn = screen.getByRole("button", { name: "Xác nhận là Ghi" });
    expect(onChange).not.toHaveBeenCalled();
    await userEvent.click(btn);
    expect(onChange).toHaveBeenCalledTimes(1);
    expect(onChange).toHaveBeenCalledWith("write");
  });

  it("chưa phân loại + gợi ý Chỉ đọc ⇒ có cả Dùng gợi ý và Xác nhận là Ghi", () => {
    render(<TeachDeviceEffectField idBase="t" recording={REC} proposed="read" saving={false} error={null} onChange={vi.fn()} />);
    expect(screen.getByRole("button", { name: "Dùng gợi ý" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Xác nhận là Ghi" })).toBeTruthy();
  });

  it("chưa phân loại + gợi ý Ghi ⇒ không có Xác nhận là Ghi", () => {
    render(<TeachDeviceEffectField idBase="t" recording={REC} proposed="write" saving={false} error={null} onChange={vi.fn()} />);
    expect(screen.queryByRole("button", { name: "Xác nhận là Ghi" })).toBeNull();
  });

  it.each(["write", "read"] as const)("đã phân loại %s ⇒ không có Xác nhận là Ghi", (effect) => {
    render(<TeachDeviceEffectField idBase="t" recording={{ ...REC, effect }} saving={false} error={null} onChange={vi.fn()} />);
    expect(screen.queryByRole("button", { name: "Xác nhận là Ghi" })).toBeNull();
  });

  it("đề xuất đọc từ config_draft.proposed_effect của thẻ bước máy", () => {
    const [step] = deviceSteps({
      session_id: "s",
      team_proposal: { skills: [{
        id: "a", name: "Tải", skill_type: "fetch", config_draft: { proposed_effect: "read" },
        skill_spec: { operations: [{ id: "op", kind: "fetch", params: { source: "recording", access_method: "device_recording" } }] },
      }] },
    }, []);
    expect(step.proposedEffect).toBe("read");
  });
});

describe("TeachStepsStep — quy tắc chưa biểu diễn được", () => {
  it("hiện nguyên câu + nhãn, kể cả khi chưa có quy tắc nào biểu diễn được", () => {
    renderSteps({
      session_id: "s", rule_gaps: [{ key: "g1", skill_id: "x", sentence: "bỏ dòng khách VIP" }],
    });
    const box = screen.getByTestId("teach-rule-gaps");
    expect(box.textContent).toContain("“bỏ dòng khách VIP”");
    expect(box.textContent).toContain("chưa biểu diễn được");
  });
});

describe("TeachStepsStep — bước lặp", () => {
  it("thân bước nằm trong thẻ bước lặp; đếm bước cấp trên", () => {
    renderSteps({
      session_id: "s",
      team_proposal: { skills: [{ id: "fetch_0", name: "Tải bảng kê", skill_type: "fetch" }] },
      current_graph: { nodes: [{ id: "fetch_0_map", type: "map", data: { body: "fetch_0" } }, { id: "fetch_0" }] },
    });
    expect(screen.getByText("1 bước")).toBeTruthy();
    const inner = screen.getByRole("list", { name: "Bước bên trong “Lặp theo danh sách”" });
    expect(within(inner).getByTestId("map-body-step").textContent).toContain("Tải bảng kê");
  });
});
