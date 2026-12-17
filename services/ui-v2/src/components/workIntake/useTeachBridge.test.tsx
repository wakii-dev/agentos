/**
 * work-intake T-19 / P4 / R-16 — cầu nối "Bắt đầu dạy việc": 4 bước đúng thứ tự + đúng tham số; đã biết thiếu
 * `uploads.create` ⇒ nút tắt kèm lý do, KHÔNG gọi from-requirement (OQ-29); chưa biết quyền + 403 ở bước 3 ⇒ câu lỗi
 * nhìn thấy + link mở phiên; 409 khác tenant ⇒ câu server + gợi ý (OQ-9); nút ẩn khi không approved/teach hoặc người
 * xem không được luật cầu nối cho phép; bấm hai lần khi đang chạy ⇒ chỉ một lượt.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { ApiError } from "@/lib/http";
import type { TeachBrief, WorkIntake } from "@/lib/workIntakeTypes";

const h = vi.hoisted(() => ({ caps: [] as string[], username: "teacher1" as string | null, bridgeOn: true }));

vi.mock("@/lib/useCapability", () => ({
  useCapabilitySet: () => {
    const known = h.caps.length > 0;
    return { can: (p: string) => (known ? h.caps.includes(p) : true), resolved: known, loading: false, username: h.username };
  },
}));
vi.mock("@/lib/teachApi", () => ({ teachApi: { createSession: vi.fn(), uploadSample: vi.fn() } }));
vi.mock("@/lib/workIntakeApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/workIntakeApi")>();
  return {
    ...actual,
    workIntakeApi: { ...actual.workIntakeApi, teachBrief: vi.fn(), attachmentFile: vi.fn(), teachLink: vi.fn() },
  };
});

const { teachApi } = await import("@/lib/teachApi");
const { workIntakeApi, WORK_INTAKE_KEYS } = await import("@/lib/workIntakeApi");
const { useTeachBridge, bridgeVisible } = await import("@/components/workIntake/useTeachBridge");
const { TeachBridgeButton } = await import("@/components/workIntake/workIntakePortal");

function makeIntake(over: Partial<WorkIntake> = {}): WorkIntake {
  return {
    intake_id: "wi-1", code: "OS-0001", tenant_id: "t1", submitter_sub: "sub1", workplace_mode: "office", workplace_chain: "t1", workplace_chain_name: null,
    title: "Đối soát", status: "approved", lane: "teach", assignee_sub: null, teacher_sub: "teacher1", pic_sub: "pic1",
    duplicate_of: null, teach_session_id: null, workflow_id: null, revision: 3, submitted_at: "2026-12-01T00:00:00Z",
    created_at: "2026-12-01T00:00:00Z", updated_at: "2026-12-01T00:00:00Z", ...over,
  };
}

const BRIEF: TeachBrief = {
  name: "OS-0001 · Đối soát", description: "Mô tả việc",
  samples: [
    { attachment_id: "a1", file_name: "in.xlsx", input_name: "bang_1", step_key: "step-1" },
    { attachment_id: "a2", file_name: "out.csv", input_name: "bang_2", step_key: null },
  ],
};

function Harness({ intake }: { intake: WorkIntake }) {
  return <TeachBridgeButton bridge={useTeachBridge(intake)} />;
}

function renderBridge(intake: WorkIntake) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  // Cờ D43 đi qua cùng truy vấn settings của màn (không có đường fetch thứ hai); gieo sẵn để render đồng bộ.
  client.setQueryData(WORK_INTAKE_KEYS.settings, { teach_bridge_enabled: h.bridgeOn });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={["/work-intake/wi-1"]}>
        <Routes>
          <Route path="/work-intake/:id" element={<Harness intake={intake} />} />
          <Route path="/workflows/new/:sessionId" element={<p>SESSION_PAGE</p>} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

const button = () => screen.getByRole("button", { name: "Bắt đầu dạy việc" }) as HTMLButtonElement;

beforeEach(() => {
  vi.clearAllMocks();
  h.caps = ["uploads.create", "work_intake.submit"];
  h.username = "teacher1";
  h.bridgeOn = true;
  vi.mocked(workIntakeApi.teachBrief).mockResolvedValue(BRIEF);
  vi.mocked(teachApi.createSession).mockResolvedValue("sess-9");
  vi.mocked(workIntakeApi.attachmentFile).mockImplementation(async (_id, att, name) => new File([att], name));
  vi.mocked(teachApi.uploadSample).mockResolvedValue({ slot: "", filename: "", columns: [], rows: [] });
  vi.mocked(workIntakeApi.teachLink).mockResolvedValue(makeIntake({ status: "in_build" }));
});

describe("useTeachBridge", () => {
  it("chạy 4 bước đúng thứ tự, đúng tham số, rồi mở phiên ở Dạy việc", async () => {
    renderBridge(makeIntake());
    fireEvent.click(button());
    expect(await screen.findByText("SESSION_PAGE")).toBeTruthy();
    expect(workIntakeApi.teachBrief).toHaveBeenCalledWith("wi-1");
    expect(teachApi.createSession).toHaveBeenCalledWith({ name: BRIEF.name, description: BRIEF.description });
    expect(workIntakeApi.attachmentFile).toHaveBeenNthCalledWith(1, "wi-1", "a1", "in.xlsx");
    expect(workIntakeApi.attachmentFile).toHaveBeenNthCalledWith(2, "wi-1", "a2", "out.csv");
    const uploads = vi.mocked(teachApi.uploadSample).mock.calls;
    expect(uploads.map(([sid, file, slot]) => [sid, file.name, slot])).toEqual([["sess-9", "in.xlsx", "bang_1"], ["sess-9", "out.csv", "bang_2"]]);
    expect(workIntakeApi.teachLink).toHaveBeenCalledWith("wi-1", "sess-9");
    const order = [
      vi.mocked(workIntakeApi.teachBrief).mock.invocationCallOrder[0],
      vi.mocked(teachApi.createSession).mock.invocationCallOrder[0],
      vi.mocked(teachApi.uploadSample).mock.invocationCallOrder[1],
      vi.mocked(workIntakeApi.teachLink).mock.invocationCallOrder[0],
    ];
    expect([...order].sort((a, b) => a - b)).toEqual(order);
  });

  it("bấm lần hai khi đang chạy bị bỏ qua", async () => {
    let release: (b: TeachBrief) => void = () => {};
    vi.mocked(workIntakeApi.teachBrief).mockReturnValue(new Promise((r) => { release = r; }));
    renderBridge(makeIntake());
    const btn = button();
    fireEvent.click(btn);
    fireEvent.click(btn);
    release(BRIEF);
    expect(await screen.findByText("SESSION_PAGE")).toBeTruthy();
    expect(workIntakeApi.teachBrief).toHaveBeenCalledTimes(1);
    expect(teachApi.createSession).toHaveBeenCalledTimes(1);
  });

  it("đã biết thiếu uploads.create ⇒ nút tắt kèm lý do, không gọi from-requirement", () => {
    h.caps = ["work_intake.submit"];
    renderBridge(makeIntake());
    expect(button().disabled).toBe(true);
    expect(screen.getByText(/uploads\.create/)).toBeTruthy();
    fireEvent.click(button());
    expect(teachApi.createSession).not.toHaveBeenCalled();
    expect(workIntakeApi.teachBrief).not.toHaveBeenCalled();
  });

  it("chưa biết quyền ⇒ nút bật; 403 ở bước 3 ⇒ câu lỗi nhìn thấy + link mở phiên đã tạo", async () => {
    h.caps = [];
    vi.mocked(teachApi.uploadSample).mockRejectedValue(new ApiError(403, "Forbidden", "{}"));
    renderBridge(makeIntake());
    expect(button().disabled).toBe(false);
    fireEvent.click(button());
    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toContain("Phiên dạy việc đã được tạo");
    expect(alert.textContent).toContain("chưa được cấp quyền");
    const link = screen.getByRole("link", { name: "Mở phiên ở Dạy việc" });
    expect(link.getAttribute("href")).toBe("/workflows/new/sess-9");
    expect(workIntakeApi.teachLink).not.toHaveBeenCalled();
  });

  it("thử lại sau lỗi bước 3 DÙNG LẠI phiên đã tạo (không phiên mồ côi) và chỉ tải lại tệp mẫu chưa gắn (F-12)", async () => {
    vi.mocked(teachApi.uploadSample)
      .mockResolvedValueOnce({ slot: "", filename: "", columns: [], rows: [] })
      .mockRejectedValueOnce(new ApiError(500, "Server Error", "{}"));
    renderBridge(makeIntake());
    fireEvent.click(button());
    expect((await screen.findByRole("alert")).textContent).toContain("Phiên dạy việc đã được tạo");
    fireEvent.click(button());
    expect(await screen.findByText("SESSION_PAGE")).toBeTruthy();
    expect(teachApi.createSession).toHaveBeenCalledTimes(1);
    const uploads = vi.mocked(teachApi.uploadSample).mock.calls.map(([sid, file]) => [sid, file.name]);
    expect(uploads).toEqual([["sess-9", "in.xlsx"], ["sess-9", "out.csv"], ["sess-9", "out.csv"]]);
    expect(workIntakeApi.teachLink).toHaveBeenCalledWith("wi-1", "sess-9");
  });

  it("tệp mẫu không đọc được nguyên byte ⇒ câu lỗi nêu tên tệp, không gửi bản chép lại (F-13)", async () => {
    const { WorkIntakeSampleBytesError } = await import("@/lib/workIntakeApi");
    vi.mocked(workIntakeApi.attachmentFile).mockRejectedValueOnce(new WorkIntakeSampleBytesError("in.xlsx"));
    renderBridge(makeIntake());
    fireEvent.click(button());
    expect((await screen.findByRole("alert")).textContent).toContain("Chưa đọc được nguyên văn file mẫu in.xlsx");
    expect(teachApi.uploadSample).not.toHaveBeenCalled();
  });

  it("409 khác tenant ⇒ câu của server + gợi ý giao người dạy", async () => {
    vi.mocked(workIntakeApi.teachBrief).mockRejectedValue(new ApiError(409, "Conflict", JSON.stringify({
      detail: { error: "WORK_INTAKE_TENANT_MISMATCH", detail: "Phiếu thuộc đơn vị khác." },
    })));
    renderBridge(makeIntake());
    fireEvent.click(button());
    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toContain("Phiếu thuộc đơn vị khác.");
    expect(alert.textContent).toContain("người dạy cùng đơn vị");
    expect(teachApi.createSession).not.toHaveBeenCalled();
  });

  it("ẩn khi phiếu chưa approved / không phải làn teach / người xem không được phép", () => {
    const { unmount } = renderBridge(makeIntake({ status: "triaging" }));
    expect(screen.queryByRole("button", { name: "Bắt đầu dạy việc" })).toBeNull();
    unmount();
    const second = renderBridge(makeIntake({ lane: "factory" }));
    expect(screen.queryByRole("button", { name: "Bắt đầu dạy việc" })).toBeNull();
    second.unmount();
    h.username = "pic1"; // PIC chỉ xem (OQ-30)
    renderBridge(makeIntake());
    expect(screen.queryByRole("button", { name: "Bắt đầu dạy việc" })).toBeNull();
  });

  it("luật hiện nút: manage, người dạy, người gửi", () => {
    const intake = makeIntake();
    const known = (list: string[]) => (p: string) => list.includes(p);
    expect(bridgeVisible(intake, known(["work_intake.manage"]), "x", true)).toBe(true);
    expect(bridgeVisible(intake, known([]), "teacher1", true)).toBe(true);
    expect(bridgeVisible(intake, known([]), "sub1", true)).toBe(true);
    expect(bridgeVisible(intake, known([]), "pic1", true)).toBe(false);
    expect(bridgeVisible(intake, known([]), null, true)).toBe(false);
  });

  it("cờ cầu nối tắt (D43, mặc định) ⇒ ẩn dù phiếu approved + teach và người xem là manage / người dạy", () => {
    const intake = makeIntake();
    const manage = (p: string) => p === "work_intake.manage";
    expect(bridgeVisible(intake, manage, "teacher1", false)).toBe(false);
    expect(bridgeVisible(intake, manage, "teacher1", undefined)).toBe(false); // chưa tải settings ⇒ ẩn
    expect(bridgeVisible(intake, manage, "teacher1", true)).toBe(true);
  });

  it("nút Bắt đầu dạy việc ẩn khi settings.teach_bridge_enabled = false, hiện khi true", () => {
    h.bridgeOn = false;
    const off = renderBridge(makeIntake());
    expect(screen.queryByRole("button", { name: "Bắt đầu dạy việc" })).toBeNull();
    off.unmount();
    h.bridgeOn = true;
    renderBridge(makeIntake());
    expect(button()).toBeTruthy();
  });
});
