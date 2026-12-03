/**
 * teach-compose-v2 T-23 — khung "Dạy từng bước" (R-26 · R-28; D-29 · D-32), qua reducer thật.
 *
 * Đỏ khi gỡ: bỏ effect hydrate ⇒ không hiện gì; bỏ `setQueryData` ⇒ kết quả khoá không về; bỏ
 * nhánh `LESSON_STALE` ⇒ 409 không nạp lại; thêm ô sửa thao tác/tham số ⇒ test INV-2 đỏ.
 * "Dạy tiếp ở thiết bị khác" = mount mới (QueryClient + reducer mới, không Web Storage) ⇒ cùng
 * con trỏ, câu hỏi treo, kỹ năng khoá — chỉ từ `GET /teach/{id}/lesson`.
 */
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { useReducer } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { ApiError } from "@/lib/http";
import type { TeachLoopView, TeachSkillView } from "@/lib/teachLessonApi";

const apiMock = {
  get: vi.fn(), next: vi.fn(), test: vi.fn(), lock: vi.fn(), unlock: vi.fn(),
  proposeWiring: vi.fn(), confirmWiring: vi.fn(), exam: vi.fn(),
};
vi.mock("@/lib/teachLessonApi", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/teachLessonApi")>()),
  teachLessonApi: apiMock,
}));

const { TeachLessonPanel } = await import("@/components/teach/TeachLessonPanel");
const { initialTeachState, teachReducer } = await import("@/components/teach/teachReducer");

const PASS = {
  result: "pass" as const, test_digest: "td_c", rows_before: 5, rows_after: 3, truncated: false,
  table: { columns: ["Trạng thái"], rows: [{ row: 2, outcome: "dropped" as const, cells: ["Huỷ"], reasons: [{ code: "cmp_false", text: "dòng 2 bị loại vì Trạng thái = Huỷ", values: {} }] }] },
};

function skill(letter: string, extra: Partial<TeachSkillView> = {}): TeachSkillView {
  return {
    element_id: `el_${letter}`, letter, name: `Bước ${letter}`, kind: "clean", state: "proposed", corrections: 0,
    explanation: { inputs: [], rule_text: `Quy tắc ${letter}`, output: [] }, element_digest: `d_${letter}`,
    open_questions: [], ...extra,
  };
}

function lessonView(version: number, extra: Partial<TeachLoopView> = {}): TeachLoopView {
  return {
    phase: "skills", cursor: "el_C", ir_digest: "ir", draft_version: version,
    skills: [
      skill("A", { state: "locked" }), skill("B", { state: "locked" }),
      skill("C", {
        state: "testing", test: PASS,
        open_questions: [],
        question: undefined,
      }),
    ],
    resume: { updated_at: "2026-10-23T08:00:00Z", updated_by: "teacher.one", draft_version: version },
    pending_route: null, pending_unlock: null, ...extra,
  };
}

function Harness({ onSay }: { onSay: (text: string) => void }) {
  const [state, dispatch] = useReducer(teachReducer, initialTeachState);
  return <TeachLessonPanel sessionId="ts_1" lesson={state.lesson} dispatch={dispatch} onSay={onSay} chatBusy={false} />;
}

function mount(onSay = vi.fn()) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={client}><Harness onSay={onSay} /></QueryClientProvider>);
}

beforeEach(() => {
  Object.values(apiMock).forEach((fn) => fn.mockReset());
});

describe("TeachLessonPanel", () => {
  it("phiên không dạy theo vòng (404 ⇒ null) ⇒ không hiện gì", async () => {
    apiMock.get.mockResolvedValue(null);
    const { container } = mount();
    await waitFor(() => expect(apiMock.get).toHaveBeenCalledWith("ts_1"));
    expect(container.querySelector("[data-testid=lesson-panel]")).toBeNull();
  });

  it("dạy tiếp ở thiết bị khác: mount mới ⇒ đúng con trỏ, câu hỏi treo, kỹ năng khoá", async () => {
    const question = { id: "q1", element_id: "el_C", reason: "ir_field_ungrounded", text: "Dung sai 5.000 — giữ hay sửa?" };
    apiMock.get.mockResolvedValue(lessonView(9, {
      skills: [skill("A", { state: "locked" }), skill("B", { state: "locked" }), skill("C", { state: "testing", open_questions: [question] })],
    }));
    const first = mount();
    expect((await screen.findByTestId("route-chip")).textContent).toContain("Đang nói về C · Bước C");
    first.unmount();

    mount();
    expect((await screen.findByTestId("route-chip")).getAttribute("data-cursor-letter")).toBe("C");
    expect((screen.getByTestId("skill-questions")).textContent).toContain("Dung sai 5.000 — giữ hay sửa?");
    const graph = screen.getByTestId("process-graph");
    expect(within(graph).getByRole("button", { name: "A · Bước A · Đã khoá" })).toBeTruthy();
    expect(apiMock.get).toHaveBeenCalledTimes(2);
  });

  it("“Đúng rồi” khoá với test_digest + draft_version đang thấy; kết quả về qua reducer", async () => {
    apiMock.get.mockResolvedValue(lessonView(3));
    apiMock.lock.mockResolvedValue(lessonView(4, {
      skills: [skill("A", { state: "locked" }), skill("B", { state: "locked" }), skill("C", { state: "locked", test: PASS })],
    }));
    mount();
    await userEvent.click(await screen.findByRole("button", { name: /Đúng rồi — khoá bước này/ }));
    expect(apiMock.lock).toHaveBeenCalledWith("ts_1", "el_C", "td_c", 3);
    await waitFor(() => expect((screen.getByTestId("skill-card")).getAttribute("data-skill-state")).toBe("locked"));
    expect(screen.getByRole("button", { name: /Sang bước kế tiếp/ })).toBeTruthy();
  });

  it("409 DRAFT_VERSION_STALE (thiết bị kia ghi trước) ⇒ nói rõ + nạp lại, không ghi đè", async () => {
    apiMock.get.mockResolvedValueOnce(lessonView(3)).mockResolvedValue(lessonView(5, { cursor: "el_A" }));
    apiMock.lock.mockRejectedValue(new ApiError(409, "Conflict", JSON.stringify({ errors: [{ code: "DRAFT_VERSION_STALE" }] })));
    mount();
    await userEvent.click(await screen.findByRole("button", { name: /Đúng rồi — khoá bước này/ }));
    expect(await screen.findByText(/vừa được cập nhật ở nơi khác/)).toBeTruthy();
    await waitFor(() => expect(apiMock.get).toHaveBeenCalledTimes(2));
    await waitFor(() => expect((screen.getByTestId("route-chip")).getAttribute("data-cursor-letter")).toBe("A"));
    // The reload has landed: the notice that explains it is still there (the reload must not erase it).
    expect(screen.getByText(/vừa được cập nhật ở nơi khác/)).toBeTruthy();
  });

  it("pha plan ⇒ “Bắt đầu dạy từng bước” gọi next với expect_version", async () => {
    apiMock.get.mockResolvedValue(lessonView(2, { phase: "plan", cursor: null }));
    apiMock.next.mockResolvedValue(lessonView(3));
    mount();
    await userEvent.click(await screen.findByRole("button", { name: /Bắt đầu dạy từng bước/ }));
    expect(apiMock.next).toHaveBeenCalledWith("ts_1", 2);
  });

  it("lỗi có tên của cửa ⇒ câu cho người dạy, không chuỗi máy", async () => {
    apiMock.get.mockResolvedValue(lessonView(3));
    apiMock.lock.mockRejectedValue(new ApiError(409, "Conflict", JSON.stringify({ errors: [{ code: "SKILL_TEST_STALE" }] })));
    mount();
    await userEvent.click(await screen.findByRole("button", { name: /Đúng rồi — khoá bước này/ }));
    expect(await screen.findByText(/vừa đổi sau lần kiểm tra/)).toBeTruthy();
    await waitFor(() => expect(apiMock.get).toHaveBeenCalledTimes(2));
  });
});

describe("INV-2 — không có ô sửa thao tác/tham số trong khung bài dạy", () => {
  /** file → số ô nhập được phép (chỉ câu nối dây bằng lời + file/cột khoá của bài thi). */
  const ALLOWED_FIELDS: Record<string, number> = {
    "TeachLessonPanel.tsx": 0, "TeachSkillCard.tsx": 0, "TeachSkillTestTable.tsx": 0,
    "TeachProcessGraph.tsx": 0, "TeachRouteConfirm.tsx": 0, "TeachWiringPanel.tsx": 1, "TeachExamPanel.tsx": 2,
  };
  it.each(Object.entries(ALLOWED_FIELDS))("%s", (file, allowed) => {
    const text = readFileSync(join(process.cwd(), "src", "components", "teach", file), "utf8");
    expect((text.match(/<(input|textarea|select)\b/g) ?? []).length).toBe(allowed);
    expect(text).not.toMatch(/\b(operations|params)\b/);
  });
});
