/**
 * work-intake T-16..T-18 — các view dựng thật trong RTL (cách xem từng view khi chưa nối route: T-22). Dữ liệu
 * EX[0] (`__fixtures__/ex0.json`, sinh từ phép chiếu BE thật `six_ro.project` + câu hỏi theo prototype).
 * Khoá: trạng thái Portal NGOÀI `.wi-root` (ADR-0114), tab tới được theo status (AD-12), lưu nháp debounce +
 * 409 ⇒ đọc lại rồi gửi lại, D4 đổi chế độ gửi kèm lời kể, thẻ trùng chặn nút xác nhận (R-15), phiếu 6 RÕ là
 * của server (D8), phương án mở (D9).
 */
import { readFileSync } from "node:fs";
import path from "node:path";
import { act, fireEvent, render, renderHook, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Route, Routes, useLocation, useParams } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "@/lib/http";
import type { WorkIntakeDetail, WorkIntakeSettings } from "@/lib/workIntakeTypes";
import FIXTURE from "./__fixtures__/ex0.json";

vi.mock("@/lib/api", () => ({ api: { me: vi.fn(async () => ({ username: "an", name: "Nguyễn Văn An" })), isAuthed: () => true } }));
vi.mock("@/components/workIntake/IntakeFlowDiagram", () => ({ IntakeFlowDiagram: () => <div data-testid="flow" /> }));
vi.mock("@/lib/workIntakeApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/workIntakeApi")>();
  const fns = ["settings", "examples", "createDraft", "get", "putStory", "uploadFiles", "removeFile", "ask", "putAnswers", "putSixRo", "duplicateAck", "submit"];
  return { ...actual, workIntakeApi: Object.fromEntries(fns.map((f) => [f, vi.fn()])) };
});

const { workIntakeApi } = await import("@/lib/workIntakeApi");
const { WorkIntakeShell } = await import("@/components/workIntake/WorkIntakeShell");
const { useWorkIntakeDraft } = await import("@/components/workIntake/useWorkIntakeDraft");
type View = import("@/components/workIntake/WorkIntakeShell").WorkIntakeView;
const api = vi.mocked(workIntakeApi);

const SETTINGS = FIXTURE.settings as unknown as WorkIntakeSettings;
const ID = FIXTURE.detail.intake.intake_id;
const detail = (over: (d: WorkIntakeDetail) => void = () => {}): WorkIntakeDetail => {
  const d = structuredClone(FIXTURE.detail) as unknown as WorkIntakeDetail;
  over(d);
  return d;
};

function Page({ view }: { view: View }) {
  const { id } = useParams();
  return <WorkIntakeShell view={view} intakeId={id ?? null} />;
}
function Where() {
  return <div data-testid="where">{useLocation().pathname}</div>;
}
function mount(path: string) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[path]}>
        <Routes>
          <Route path="/work-intake" element={<Page view="home" />} />
          <Route path="/work-intake/new" element={<Page view="story" />} />
          <Route path="/work-intake/:id/story" element={<Page view="story" />} />
          <Route path="/work-intake/:id/questions" element={<Page view="questions" />} />
          <Route path="/work-intake/:id/six-clear" element={<Page view="six-clear" />} />
          <Route path="/work-intake/:id" element={<div data-testid="detail-page" />} />
          <Route path="/workflows/:id" element={<div data-testid="workflow-page" />} />
        </Routes>
        <Where />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  vi.useRealTimers();
  for (const fn of Object.values(api)) fn.mockReset();
  api.settings.mockResolvedValue(SETTINGS);
  api.examples.mockResolvedValue(FIXTURE.examples as never);
  api.get.mockResolvedValue(detail());
  api.putStory.mockImplementation(async () => ({ ...detail().intake, revision: 6 }));
  api.putAnswers.mockImplementation(async () => ({ ...detail().intake, revision: 6 }));
});

describe("khung + trạng thái Portal (ADR-0114: ngoài .wi-root)", () => {
  it("Tổng quan nằm trong .wi-root; 4 tab, chưa có phiếu ⇒ bước 2/3 aria-disabled", () => {
    const { container } = mount("/work-intake");
    expect(container.querySelector(".wi-root")).not.toBeNull();
    const tabs = screen.getAllByRole("tab");
    expect(tabs.map((t) => t.textContent)).toEqual(["Tổng quan", "1. Kể việc", "2. Oshin số hỏi lại", "3. Phiếu 6 RÕ"]);
    expect(tabs.map((t) => t.getAttribute("aria-disabled"))).toEqual([null, null, "true", "true"]);
    expect(screen.getByText("15")).toBeTruthy();
    expect(screen.queryByText(/Agent OS/)).toBeNull(); // naming-ignore: asserts the prototype brand is absent (OQ-5 "AgentOS")
  });

  it("403 ⇒ NoPermission NGOÀI .wi-root, giữ padding Portal (px-6 py-16 không bị khối trả nền tắt)", async () => {
    api.get.mockRejectedValue(new ApiError(403, "Forbidden", "{}"));
    const { container } = mount(`/work-intake/${ID}/story`);
    const box = await screen.findByTestId("no-permission");
    expect(box.closest(".wi-root")).toBeNull();
    expect(container.querySelector(".wi-root")).toBeNull();
    expect(box.className).toContain("px-6");
    expect(box.className).toContain("py-16");
  });

  it("404 ⇒ trang Không tìm thấy, ngoài .wi-root", async () => {
    api.get.mockRejectedValue(new ApiError(404, "Not Found", "{}"));
    mount(`/work-intake/${ID}/questions`);
    expect(await screen.findByText("Không tìm thấy trang")).toBeTruthy();
    expect(screen.getByText("Không tìm thấy trang").closest(".wi-root")).toBeNull();
  });

  it("nháp (draft) mở thẳng bước 2 ⇒ về bước 1; phiếu đã gửi ⇒ sang trang chi tiết (OQ-15)", async () => {
    api.get.mockResolvedValue(detail((d) => { d.intake.status = "draft"; }));
    mount(`/work-intake/${ID}/questions`);
    await waitFor(() => expect(screen.getByTestId("where").textContent).toBe(`/work-intake/${ID}/story`));
    api.get.mockResolvedValue(detail((d) => { d.intake.status = "submitted"; }));
    mount(`/work-intake/${ID}/six-clear`);
    expect(await screen.findByTestId("detail-page")).toBeTruthy();
  });
});

describe("bước 1 — Kể việc", () => {
  it("vẽ lời kể của server: 3 bước, tệp theo bước, rail 9/9, nút gửi bật", async () => {
    mount(`/work-intake/${ID}/story`);
    expect(await screen.findByDisplayValue("Đối soát tiền mặt: Báo cáo quỹ trên Report với Bravo (TK 111)")).toBeTruthy();
    expect(document.querySelectorAll(".wi-wd")).toHaveLength(3);
    expect(screen.getByText("BaoCaoQuy_mau.csv, Bravo_TK111_mau.xlsx").closest("label")!.className).toContain("wi-has");
    expect(document.querySelector(".wi-vr-c")!.textContent).toBe("9/9");
    expect(screen.getByText("≈ 12 giờ mỗi tháng Oshin số có thể làm thay (tính 4 tuần).")).toBeTruthy();
    expect((screen.getByRole("button", { name: "Gửi cho Oshin số" }) as HTMLButtonElement).disabled).toBe(false);
  });

  it("gõ ⇒ 500 ms sau mới lưu, kèm expected_revision + title; 409 ⇒ đọc lại rồi gửi lại trên revision mới", async () => {
    mount(`/work-intake/${ID}/story`);
    const title = await screen.findByDisplayValue(/Đối soát tiền mặt/);
    api.putStory.mockRejectedValueOnce(new ApiError(409, "Conflict", JSON.stringify({ detail: { error: "WORK_INTAKE_STALE_REVISION" } })));
    api.get.mockResolvedValue(detail((d) => { d.intake.revision = 9; }));
    fireEvent.change(title, { target: { value: "Đối soát quỹ" } });
    expect(api.putStory).not.toHaveBeenCalled();
    await waitFor(() => expect(api.putStory).toHaveBeenCalledTimes(2), { timeout: 3000 });
    expect(api.putStory.mock.calls[0]![2]).toBe(5);
    expect(api.putStory.mock.calls[1]![2]).toBe(9);
    expect(api.putStory.mock.calls[1]![1]).toMatchObject({ title: "Đối soát quỹ" });
    expect(api.putStory.mock.calls[1]![1]).not.toHaveProperty("workplace_mode");
  });

  it("đổi chế độ khi đã có dữ liệu ⇒ hỏi xác nhận; đồng ý ⇒ form trống + PUT kèm workplace_mode (D4)", async () => {
    mount(`/work-intake/${ID}/story`);
    await screen.findByDisplayValue(/Đối soát tiền mặt/);
    fireEvent.click(screen.getByRole("button", { name: "Shop FPTShop" }));
    const dialog = await screen.findByRole("dialog");
    fireEvent.click(within(dialog).getByRole("button", { name: "Đổi và xoá" }));
    await waitFor(() => expect(document.querySelectorAll(".wi-wd")).toHaveLength(1));
    expect(screen.getByLabelText(/^Quản lý trực tiếp \* \(bắt buộc\)$/)).toBeTruthy(); // ô bắt buộc mang dấu *
    await waitFor(() => expect(api.putStory).toHaveBeenCalled(), { timeout: 3000 });
    expect(api.putStory.mock.calls.at(-1)![1]).toMatchObject({ workplace_mode: "fptshop" });
  });
  it("feedback BU 17/12: ô bắt buộc có *, ô khuyến khích ghi (Nên có), ô không bắt buộc không ghi gì; cách chạy là một câu hỏi", async () => {
    mount(`/work-intake/${ID}/story`);
    await screen.findByDisplayValue(/Đối soát tiền mặt/);
    const form = document.querySelector("#wi-v-form")!;
    expect([...form.querySelectorAll(".wi-opt")].map((e) => e.textContent)).toEqual([]); // hết "nếu có" / "không bắt buộc"
    for (const name of [/^Việc anh\/chị muốn giao là gì\? \* \(bắt buộc\)$/, /^Kết quả gửi cho ai\? \* \(bắt buộc\)$/]) {
      expect(screen.getByLabelText(name)).toBeTruthy();
    }
    expect(screen.getByLabelText(/^Bước nào hay sai hoặc mất thời gian nhất\? \(Nên có\)$/)).toBeTruthy();
    expect(screen.getByLabelText(/^Vì sao là mốc này$/)).toBeTruthy();
    const run = document.getElementById("wi-lab-run")!;
    expect(run.className).toBe("wi-lab");
    expect(run.parentElement!.className).toBe("wi-q");
    expect(screen.getByRole("group", { name: /^Muốn Oshin số chạy việc này thế nào\?\s+\(bắt buộc\)$/ })).toBeTruthy();
  });

  it("Enter trong ô thao tác chèn ô mới ngay sau và focus nó", async () => {
    mount(`/work-intake/${ID}/story`);
    const first = await screen.findByLabelText("Thao tác 1.1");
    fireEvent.keyDown(first, { key: "Enter" });
    const inserted = await screen.findByLabelText("Thao tác 1.2");
    expect((inserted as HTMLInputElement).value).toBe("");
    await waitFor(() => expect(document.activeElement).toBe(inserted));
    expect(screen.getAllByRole("button", { name: /^Bỏ thao tác 1\./ })).toHaveLength(5);
  });
});

describe("bước 2 — Oshin số hỏi lại", () => {
  it("thẻ trùng đứng đầu và tính vào pill; nhãn nguồn theo bảng; câu tệp có bản đồ file", async () => {
    mount(`/work-intake/${ID}/questions`);
    const cards = await waitFor(() => { const c = document.querySelectorAll(".wi-card"); expect(c).toHaveLength(7); return c; });
    expect(cards[0]!.getAttribute("data-testid")).toBe("wi-dup-card");
    expect(document.querySelector(".wi-pill")!.textContent).toBe("Đã trả lời 1/7");
    expect([...cards].slice(1).map((c) => c.querySelector(".wi-from")!.textContent)).toEqual([
      "Kiểm tra file đã gửi", "Từ lời kể", "Từ lời kể và cột trong file", "Chưa thấy trong lời kể", "Chưa thấy trong lời kể", "Chưa thấy trong lời kể",
    ]);
    expect(document.querySelector(".wi-fm-top")!.textContent).toContain("1/3 bước có file");
  });

  it("phương án CUỐI của câu allow_other mở ô chữ (D9); câu tệp mở bộ chọn bước thiếu file", async () => {
    mount(`/work-intake/${ID}/questions`);
    fireEvent.click(await screen.findByRole("button", { name: "Không phải" }));
    expect(await screen.findByLabelText(/Không phải$/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Đúng, theo số đơn RSA" }));
    expect(screen.queryByLabelText(/Không phải$/)).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Còn thiếu file" }));
    expect(await screen.findByText("Thiếu file ở bước nào?")).toBeTruthy();
    fireEvent.click(screen.getByRole("checkbox", { name: /Bước 2 · Bravo/ }));
    fireEvent.change(screen.getByLabelText("Tên file còn thiếu ở bước 2"), { target: { value: "Bravo tháng trước" } });
    await waitFor(() => expect(api.putAnswers).toHaveBeenCalled(), { timeout: 3000 });
    expect(api.putAnswers.mock.calls.at(-1)![1].missing_file_notes).toEqual({ s2: "Bravo tháng trước" });
  });
});

describe("bước 3 — Phiếu 6 RÕ (D8: phiếu của server)", () => {
  it("15 ô đúng chữ + tag + * của server; nút xác nhận tắt khi còn ô bắt buộc trống, bật khi đã điền", async () => {
    api.submit.mockResolvedValue({ ...detail().intake, status: "submitted", code: "OS-0001" });
    api.putSixRo.mockResolvedValue({ six_ro: detail().six_ro, revision: 7 });
    mount(`/work-intake/${ID}/six-clear`);
    const kpi = await screen.findByLabelText(/Hiệu quả kỳ vọng và cách đo/);
    expect(document.querySelectorAll(".wi-rof-f textarea")).toHaveLength(15);
    expect(screen.getByDisplayValue("3 file chênh lệch, gửi Nhóm kế toán đối soát")).toBeTruthy();
    expect(kpi.closest(".wi-rof-f")!.querySelector(".wi-tag")!.textContent).toBe("Cần anh/chị điền");
    const confirm = screen.getByRole("button", { name: "Tôi xác nhận phiếu 6 RÕ" }) as HTMLButtonElement;
    expect(confirm.disabled).toBe(true);
    expect(screen.getByRole("status").textContent).toBe("Còn thiếu: Hiệu quả kỳ vọng và cách đo");
    fireEvent.change(kpi, { target: { value: "Giảm 12 giờ mỗi tháng" } });
    expect(kpi.closest(".wi-rof-f")!.querySelector(".wi-tag")!.textContent).toBe("Anh/chị đã sửa");
    expect(confirm.disabled).toBe(false);
    // R-12 (F-1): bấm xác nhận KHÔNG tự đặt pii_attested — hiện hộp "đã che dữ liệu khách hàng" trước.
    await act(async () => { fireEvent.click(confirm); });
    const dialog = await screen.findByRole("dialog");
    expect(dialog.closest(".wi-root")).toBeNull();
    expect(within(dialog).getByText(/không che được trong file mẫu/)).toBeTruthy();
    expect(api.submit).not.toHaveBeenCalled();
    await act(async () => { fireEvent.click(within(dialog).getByRole("button", { name: "Tôi xác nhận đã che dữ liệu khách hàng" })); });
    await waitFor(() => expect(api.submit).toHaveBeenCalled());
    expect(api.putSixRo.mock.calls.at(-1)![1]).toEqual({ "problem.kpi": "Giảm 12 giờ mỗi tháng" });
    expect(api.putStory.mock.calls.at(-1)![1].story).toMatchObject({ pii_attested: true });
    expect(await screen.findByText("Đã gửi phiếu OS-0001 cho team AI.")).toBeTruthy();
  });

  it("huỷ hộp xác nhận che dữ liệu ⇒ không gửi, không đặt pii_attested (F-1)", async () => {
    api.get.mockResolvedValue(detail((d) => { d.six_ro.fields.find((f) => f.field_id === "problem.kpi")!.value = "x"; }));
    mount(`/work-intake/${ID}/six-clear`);
    await screen.findByLabelText(/Hiệu quả kỳ vọng/);
    await act(async () => { fireEvent.click(screen.getByRole("button", { name: "Tôi xác nhận phiếu 6 RÕ" })); });
    fireEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "Huỷ" }));
    await new Promise((r) => setTimeout(r, 700));
    expect(api.submit).not.toHaveBeenCalled();
    expect(api.putStory.mock.calls.some((c) => c[1].story.pii_attested === true)).toBe(false);
  });

  it("phiếu đã xác nhận che dữ liệu từ trước ⇒ gửi thẳng, không hỏi lại", async () => {
    api.get.mockResolvedValue(detail((d) => {
      d.story.pii_attested = true;
      d.six_ro.fields.find((f) => f.field_id === "problem.kpi")!.value = "x";
    }));
    api.submit.mockResolvedValue({ ...detail().intake, status: "submitted", code: "OS-0002" });
    mount(`/work-intake/${ID}/six-clear`);
    await screen.findByLabelText(/Hiệu quả kỳ vọng/);
    await act(async () => { fireEvent.click(screen.getByRole("button", { name: "Tôi xác nhận phiếu 6 RÕ" })); });
    await waitFor(() => expect(api.submit).toHaveBeenCalled());
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("thẻ trùng có ứng viên chưa trả lời ⇒ nút xác nhận tắt + 'Còn thiếu: Xác nhận việc trùng' (R-15)", async () => {
    api.get.mockResolvedValue(detail((d) => {
      d.duplicate_check = { ...d.duplicate_check!, level: "possible", candidates: [{ kind: "workflow", ref: "wf_1", name: "Đối soát quỹ", tenant_id: "t2", tenant_name: "Long Châu", status: "published", owner: null, similarity: 0.83, lexical: null, systems_overlap: null, output_match: null, same_submitter: null }] };
      d.six_ro.fields.find((f) => f.field_id === "problem.kpi")!.value = "x";
    }));
    mount(`/work-intake/${ID}/six-clear`);
    await screen.findByLabelText(/Hiệu quả kỳ vọng/);
    await waitFor(() => expect(screen.getByRole("status").textContent).toBe("Còn thiếu: Xác nhận việc trùng"));
    expect((screen.getByRole("button", { name: "Tôi xác nhận phiếu 6 RÕ" }) as HTMLButtonElement).disabled).toBe(true);
  });
});

describe("review-s2fe round 4", () => {
  const att = (id: string, step: string, role: "input" | "result", name: string) => ({
    attachment_id: id, intake_id: ID, event_id: null, step_key: step, role, file_name: name, content_type: "text/csv",
    size_bytes: 10, sha256: "h", source_link: null, created_at: "2026-12-15T00:00:00Z",
  });

  it("F-2: chọn lại tệp ở ô của bước ⇒ tải tệp mới RỒI gỡ tệp cũ cùng bước + vai trò (prototype P:460)", async () => {
    api.uploadFiles.mockResolvedValue({ attachments: [att("wia_new", "s3", "input", "moi.csv")], revision: 6 });
    api.removeFile.mockResolvedValue({ revision: 6 });
    mount(`/work-intake/${ID}/story`);
    const input = await screen.findByLabelText("File mẫu của bước 3");
    await act(async () => { fireEvent.change(input, { target: { files: [new File(["a"], "moi.csv", { type: "text/csv" })] } }); });
    await waitFor(() => expect(api.removeFile).toHaveBeenCalledTimes(2));
    expect(api.removeFile.mock.calls.map((c) => c[1])).toEqual(["wia_0000000000000001", "wia_0000000000000002"]);
    expect(api.uploadFiles.mock.invocationCallOrder[0]!).toBeLessThan(api.removeFile.mock.invocationCallOrder[0]!);
    expect(await screen.findByText("moi.csv")).toBeTruthy();
    expect(screen.getByText("CL_Thu_ky_truoc.xlsx")).toBeTruthy(); // tệp kết quả (vai trò khác) giữ nguyên
  });

  it("F-2: bỏ bước ⇒ gỡ luôn mọi tệp của bước đó trên server", async () => {
    api.removeFile.mockResolvedValue({ revision: 6 });
    mount(`/work-intake/${ID}/story`);
    await screen.findByDisplayValue(/Đối soát tiền mặt/);
    const third = document.querySelectorAll(".wi-wd")[2]!;
    await act(async () => { fireEvent.click(within(third as HTMLElement).getByRole("button", { name: "Bỏ bước này" })); });
    await waitFor(() => expect(api.removeFile).toHaveBeenCalledTimes(3));
    expect(document.querySelectorAll(".wi-wd")).toHaveLength(2);
  });

  it("F-2: bộ chọn bước thiếu file liệt kê tệp đã gửi của bước, nút × gỡ đúng tệp", async () => {
    api.removeFile.mockResolvedValue({ revision: 6 });
    mount(`/work-intake/${ID}/questions`);
    fireEvent.click(await screen.findByRole("button", { name: "Còn thiếu file" }));
    fireEvent.click(await screen.findByRole("checkbox", { name: /Bước 3/ }));
    const list = screen.getByRole("list", { name: "File đã gửi của bước 3" });
    expect(within(list).getAllByRole("listitem")).toHaveLength(3);
    await act(async () => { fireEvent.click(screen.getByRole("button", { name: "Gỡ file Bravo_TK111_mau.xlsx" })); });
    await waitFor(() => expect(api.removeFile).toHaveBeenCalledWith(ID, "wia_0000000000000002"));
    await waitFor(() => expect(within(screen.getByRole("list", { name: "File đã gửi của bước 3" })).getAllByRole("listitem")).toHaveLength(2));
  });

  it("#3237: phiếu mới ⇒ lần lưu đầu tạo phiếu, sang /:id/story mà KHÔNG mất lời kể; draft không gửi câu trả lời", async () => {
    const created = { ...detail().intake, intake_id: "wi_new", status: "draft" as const, revision: 1 };
    api.createDraft.mockResolvedValue(created);
    api.putStory.mockImplementation(async () => ({ ...created, revision: 2 }));
    // Bản đọc của phiếu vừa tạo (rev 1) chưa có lời kể: dựng lại form từ nó là mất chữ người dùng đã gõ.
    api.get.mockResolvedValue(detail((d) => {
      d.intake = created; d.story = { ...d.story, steps: [] }; d.askback = { ...d.askback, questions: [], answers: [] };
    }));
    mount("/work-intake/new");
    fireEvent.change(await screen.findByLabelText(/Việc anh\/chị muốn giao là gì/), { target: { value: "Đối soát quỹ" } });
    fireEvent.change(screen.getByLabelText("Số lần"), { target: { value: "5" } });
    await waitFor(() => expect(screen.getByTestId("where").textContent).toBe("/work-intake/wi_new/story"), { timeout: 3000 });
    await waitFor(() => expect(api.putStory).toHaveBeenCalled(), { timeout: 3000 });
    expect(api.createDraft).toHaveBeenCalledTimes(1);
    expect((screen.getByLabelText("Số lần") as HTMLInputElement).value).toBe("5");
    expect(screen.getByDisplayValue("Đối soát quỹ")).toBeTruthy();
    expect(api.putAnswers).not.toHaveBeenCalled();
  });

  it("#3237: phiếu mới chọn ví dụ (luồng E2E thật) ⇒ tạo + lưu lời kể, không PUT /answers khi phiếu draft", async () => {
    const created = { ...detail().intake, intake_id: "wi_ex", status: "draft" as const, revision: 1 };
    api.createDraft.mockResolvedValue(created);
    api.putStory.mockImplementation(async () => ({ ...created, revision: 2 }));
    api.get.mockResolvedValue(detail((d) => { d.intake = created; d.askback = { ...d.askback, questions: [], answers: [] }; }));
    mount("/work-intake/new");
    const group = (await screen.findAllByRole("group")).find((g) => g.getAttribute("aria-labelledby") === "wi-exlab")!;
    fireEvent.click((await within(group).findAllByRole("button"))[0]!);
    await waitFor(() => expect(api.putStory).toHaveBeenCalled(), { timeout: 3000 });
    await waitFor(() => expect(screen.getByTestId("where").textContent).toBe("/work-intake/wi_ex/story"));
    await new Promise((r) => setTimeout(r, 800));
    expect(api.putAnswers).not.toHaveBeenCalled();
    expect(api.putSixRo).not.toHaveBeenCalled();
  });

  it("F-4: phiếu mới chỉ điền số lần ⇒ đổi chế độ vẫn hỏi xác nhận (dữ liệu tính trên cả lời kể)", async () => {
    mount("/work-intake/new");
    const count = await screen.findByLabelText("Số lần");
    fireEvent.change(count, { target: { value: "5" } });
    fireEvent.click(screen.getByRole("button", { name: "Shop FPTShop" }));
    expect(await screen.findByRole("dialog")).toBeTruthy();
  });

  it("F-6: 'Dùng quy trình có sẵn' hỏi xác nhận; huỷ ⇒ không gửi; đồng ý ⇒ ack rồi sang quy trình", async () => {
    const cand = { kind: "workflow" as const, ref: "workflow:t2/wf_77", name: "Đối soát quỹ", tenant_id: "t2", tenant_name: "Long Châu", status: "published", owner: null, similarity: 0.83, lexical: null, systems_overlap: null, output_match: null, same_submitter: null };
    api.get.mockResolvedValue(detail((d) => { d.duplicate_check = { ...d.duplicate_check!, level: "possible", candidates: [cand] }; }));
    api.duplicateAck.mockResolvedValue({ ...detail().intake, status: "withdrawn", revision: 7 });
    mount(`/work-intake/${ID}/questions`);
    const choice = await screen.findByRole("button", { name: "Dùng quy trình có sẵn: Đối soát quỹ" });
    expect(screen.getByTestId("wi-dup-card").textContent).not.toContain("published");
    fireEvent.click(choice);
    fireEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "Huỷ" }));
    expect(api.duplicateAck).not.toHaveBeenCalled();
    fireEvent.click(choice);
    await act(async () => { fireEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "Rút phiếu, dùng quy trình" })); });
    expect(api.duplicateAck).toHaveBeenCalledWith(ID, { check_id: "wdc_1", choice: "use_existing", target_ref: "workflow:t2/wf_77" });
    expect(await screen.findByTestId("workflow-page")).toBeTruthy();
    expect(screen.getByTestId("where").textContent).toBe("/workflows/wf_77");
  });

  it("F-9: 'Khác, vẫn gửi' bắt buộc ghi khác ở điểm nào; có chữ ⇒ gửi note (AD-24)", async () => {
    const cand = { kind: "intake" as const, ref: "intake:wi_9", name: "Phiếu khác", tenant_id: "t1", tenant_name: null, status: "triaging", owner: null, similarity: null, lexical: null, systems_overlap: null, output_match: null, same_submitter: null };
    api.get.mockResolvedValue(detail((d) => { d.duplicate_check = { ...d.duplicate_check!, level: "possible", candidates: [cand] }; }));
    api.duplicateAck.mockResolvedValue({ ...detail().intake, revision: 7 });
    mount(`/work-intake/${ID}/questions`);
    expect((await screen.findByTestId("wi-dup-card")).textContent).toContain("Đang xem xét");
    fireEvent.click(screen.getByRole("button", { name: "Khác, vẫn gửi" }));
    const send = screen.getByRole("button", { name: "Xác nhận khác" }) as HTMLButtonElement;
    expect(send.disabled).toBe(true);
    fireEvent.change(screen.getByLabelText("Khác ở điểm nào?"), { target: { value: "   " } });
    expect(send.disabled).toBe(true);
    fireEvent.change(screen.getByLabelText("Khác ở điểm nào?"), { target: { value: " khác đơn vị " } });
    await act(async () => { fireEvent.click(send); });
    expect(api.duplicateAck).toHaveBeenCalledWith(ID, { check_id: "wdc_1", choice: "proceed_different", note: "khác đơn vị" });
  });

  it("F-10: đọc lại phiếu ở bước 3 lỗi ⇒ câu nhìn thấy (không im lặng hiện phiếu cũ)", async () => {
    let n = 0;
    api.get.mockImplementation(async () => { n += 1; if (n > 1) throw new ApiError(500, "Server Error", "{}"); return detail(); });
    mount(`/work-intake/${ID}/six-clear`);
    await waitFor(() => expect(screen.getByRole("status").textContent).toContain("Chưa tải lại được phiếu"));
  });

  it("F-10: ví dụ mẫu tải lỗi ⇒ câu nhìn thấy trong khối ví dụ", async () => {
    api.examples.mockRejectedValue(new ApiError(500, "Server Error", "{}"));
    mount(`/work-intake/${ID}/story`);
    expect((await screen.findByText("Chưa tải được ví dụ mẫu.")).closest(".wi-exbox")).not.toBeNull();
  });

  it("F-7: ≤900px bước 2 cũng về một cột (luật .wi-ask .wi-main nằm trong @container 900)", () => {
    const css = readFileSync(path.resolve(process.cwd(), "src/styles/work-intake.css"), "utf8");
    const block = /@container wi \(max-width: 900px\) \{([\s\S]*?)\n\}/.exec(css)?.[1] ?? "";
    expect(block).toMatch(/^ {2}[^\n/]*\.wi-ask \.wi-main \{ grid-template-columns: minmax\(0, 1fr\)/m);
  });

  it("F-1: hook không bao giờ tự đặt pii_attested — submit khi chưa xác nhận ⇒ câu lỗi, không gọi API", async () => {
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const { result } = renderHook(() => useWorkIntakeDraft({ intakeId: ID }), {
      wrapper: ({ children }) => <QueryClientProvider client={client}><MemoryRouter>{children}</MemoryRouter></QueryClientProvider>,
    });
    await waitFor(() => expect(result.current.state.intakeId).toBe(ID));
    let out: unknown = "unset";
    await act(async () => { out = await result.current.submit(); });
    expect(out).toBe("attest");
    expect(api.submit).not.toHaveBeenCalled();
    expect(result.current.state.story.pii_attested).toBe(false);
    expect(result.current.actionError).toContain("che dữ liệu khách hàng");
  });
});

describe("round 6 — D30 (need_info: không đổi chế độ, không gộp) + D31 (hỏi lại xác nhận che dữ liệu)", () => {
  const intakeCand = { kind: "intake" as const, ref: "intake:wi_9", name: "Phiếu khác", tenant_id: "t1", tenant_name: null, status: "triaging", owner: null, similarity: 0.8, lexical: null, systems_overlap: null, output_match: null, same_submitter: null };
  const wfCand = { kind: "workflow" as const, ref: "workflow:t2/wf_77", name: "Đối soát quỹ", tenant_id: "t2", tenant_name: "Long Châu", status: "published", owner: null, similarity: 0.83, lexical: null, systems_overlap: null, output_match: null, same_submitter: null };
  const withCands = (status: "asking" | "need_info") => detail((d) => {
    d.intake.status = status;
    d.duplicate_check = { ...d.duplicate_check!, level: "possible", candidates: [intakeCand, wfCand] };
  });

  it("D30: need_info ⇒ chip chế độ tắt, bấm không hỏi/không xoá; asking ⇒ chip bật", async () => {
    api.get.mockResolvedValue(detail((d) => { d.intake.status = "need_info"; }));
    mount(`/work-intake/${ID}/story`);
    await screen.findByDisplayValue(/Đối soát tiền mặt/);
    const chip = screen.getByRole("button", { name: "Shop FPTShop" }) as HTMLButtonElement;
    expect(chip.disabled).toBe(true);
    fireEvent.click(chip);
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(document.querySelectorAll(".wi-wd")).toHaveLength(3);
  });

  it("D30: need_info ⇒ thẻ trùng không có 'Gộp vào phiếu này', vẫn có 'Dùng quy trình có sẵn'; asking ⇒ có cả hai", async () => {
    api.get.mockResolvedValue(withCands("need_info"));
    const first = mount(`/work-intake/${ID}/questions`);
    expect(await screen.findByRole("button", { name: "Dùng quy trình có sẵn: Đối soát quỹ" })).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Gộp vào phiếu này: Phiếu khác" })).toBeNull();
    first.unmount();
    api.get.mockResolvedValue(withCands("asking"));
    mount(`/work-intake/${ID}/questions`);
    expect(await screen.findByRole("button", { name: "Gộp vào phiếu này: Phiếu khác" })).toBeTruthy();
  });

  it("D31: đã xác nhận rồi thêm tệp ⇒ lần lưu sau gửi pii_attested=false (không gửi lại xác nhận cũ)", async () => {
    api.get.mockResolvedValue(detail((d) => { d.story.pii_attested = true; }));
    api.uploadFiles.mockResolvedValue({ attachments: [{ attachment_id: "wia_new", intake_id: ID, event_id: null, step_key: "s1", role: "other", file_name: "them.csv", content_type: "text/csv", size_bytes: 10, sha256: "h", source_link: null, created_at: "" }], revision: 6 });
    api.removeFile.mockResolvedValue({ revision: 6 });
    mount(`/work-intake/${ID}/story`);
    const title = await screen.findByDisplayValue(/Đối soát tiền mặt/);
    await act(async () => { fireEvent.change(screen.getByLabelText("File mẫu của bước 1"), { target: { files: [new File(["a"], "them.csv", { type: "text/csv" })] } }); });
    await waitFor(() => expect(api.uploadFiles).toHaveBeenCalled());
    fireEvent.change(title, { target: { value: "Đối soát quỹ" } });
    await waitFor(() => expect(api.putStory).toHaveBeenCalled(), { timeout: 3000 });
    expect(api.putStory.mock.calls.at(-1)![1].story).toMatchObject({ pii_attested: false });
  });

  it("D31: submit bị 422 và server nói chưa xác nhận ⇒ hộp xác nhận che dữ liệu hiện lại; đồng ý ⇒ gửi lại", async () => {
    let attested = true;
    api.get.mockImplementation(async () => detail((d) => {
      d.story.pii_attested = attested;
      d.six_ro.fields.find((f) => f.field_id === "problem.kpi")!.value = "x";
    }));
    api.submit.mockImplementationOnce(async () => {
      attested = false; // tệp thêm ở tab khác ⇒ server đã xoá xác nhận
      throw new ApiError(422, "Unprocessable", JSON.stringify({ detail: { error: "WORK_INTAKE_INCOMPLETE", detail: "phiếu còn thiếu thông tin" } }));
    });
    api.submit.mockResolvedValue({ ...detail().intake, status: "submitted", code: "OS-0003" });
    mount(`/work-intake/${ID}/six-clear`);
    await screen.findByLabelText(/Hiệu quả kỳ vọng/);
    await act(async () => { fireEvent.click(screen.getByRole("button", { name: "Tôi xác nhận phiếu 6 RÕ" })); });
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByText(/không che được trong file mẫu/)).toBeTruthy();
    expect(api.submit).toHaveBeenCalledTimes(1);
    await act(async () => { fireEvent.click(within(dialog).getByRole("button", { name: "Tôi xác nhận đã che dữ liệu khách hàng" })); });
    await waitFor(() => expect(api.submit).toHaveBeenCalledTimes(2));
    expect(api.putStory.mock.calls.at(-1)![1].story).toMatchObject({ pii_attested: true });
    expect(await screen.findByText("Đã gửi phiếu OS-0003 cho team AI.")).toBeTruthy();
  });
});

describe("round 7 — D34 (tệp tăng revision) + D36 (kiểm lại xác nhận sau khi lưu)", () => {
  const att = (id: string) => ({
    attachment_id: id, intake_id: ID, event_id: null, step_key: "s3", role: "input" as const, file_name: `${id}.csv`,
    content_type: "text/csv", size_bytes: 10, sha256: "h", source_link: null, created_at: "2026-12-15T00:00:00Z",
  });

  it("D34: tải tệp (bước trống) ⇒ lần lưu sau gửi revision của lần tải; tải + gỡ tệp cũ ⇒ revision của lần gỡ cuối", async () => {
    api.uploadFiles.mockResolvedValueOnce({ attachments: [{ ...att("wia_s1"), step_key: "s1" }], revision: 7 });
    api.uploadFiles.mockResolvedValueOnce({ attachments: [att("wia_new")], revision: 8 });
    api.removeFile.mockResolvedValueOnce({ revision: 9 }).mockResolvedValueOnce({ revision: 10 });
    mount(`/work-intake/${ID}/story`);
    const title = await screen.findByDisplayValue(/Đối soát tiền mặt/);
    const reads = api.get.mock.calls.length;
    await act(async () => { fireEvent.change(screen.getByLabelText("File mẫu của bước 1"), { target: { files: [new File(["a"], "s1.csv", { type: "text/csv" })] } }); });
    await waitFor(() => expect(api.uploadFiles).toHaveBeenCalledTimes(1));
    expect(api.removeFile).not.toHaveBeenCalled();
    fireEvent.change(title, { target: { value: "Đối soát quỹ" } });
    await waitFor(() => expect(api.putStory).toHaveBeenCalledTimes(1), { timeout: 3000 });
    expect(api.putStory.mock.calls[0]![2]).toBe(7);
    await act(async () => { fireEvent.change(screen.getByLabelText("File mẫu của bước 3"), { target: { files: [new File(["a"], "moi.csv", { type: "text/csv" })] } }); });
    await waitFor(() => expect(api.removeFile).toHaveBeenCalledTimes(2));
    fireEvent.change(title, { target: { value: "Đối soát quỹ tháng" } });
    await waitFor(() => expect(api.putStory).toHaveBeenCalledTimes(2), { timeout: 3000 });
    expect(api.putStory.mock.calls.map((c) => c[2])).toEqual([7, 10]);
    expect(api.get.mock.calls.length).toBe(reads);
  });

  it("D36 (N-6): lưu trước khi gửi bị 409 và server nói chưa xác nhận ⇒ 'attest', không gọi POST /submit", async () => {
    api.get.mockResolvedValueOnce(detail((d) => { d.story.pii_attested = true; }));
    api.get.mockResolvedValue(detail((d) => { d.story.pii_attested = false; d.intake.revision = 9; }));
    api.putStory.mockRejectedValueOnce(new ApiError(409, "Conflict", JSON.stringify({ detail: { error: "WORK_INTAKE_STALE_REVISION" } })));
    api.submit.mockResolvedValue({ ...detail().intake, status: "submitted", code: "OS-0004" });
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const { result } = renderHook(() => useWorkIntakeDraft({ intakeId: ID }), {
      wrapper: ({ children }) => <QueryClientProvider client={client}><MemoryRouter>{children}</MemoryRouter></QueryClientProvider>,
    });
    await waitFor(() => expect(result.current.state.story.pii_attested).toBe(true));
    act(() => { result.current.dispatch({ type: "SET_TITLE", title: "Đối soát quỹ" }); });
    let out: unknown = "unset";
    await act(async () => { out = await result.current.submit(); });
    expect(api.putStory.mock.calls.map((c) => c[2])).toEqual([5, 9]);
    expect(out).toBe("attest");
    expect(api.submit).not.toHaveBeenCalled();
    expect(result.current.actionError).toContain("che dữ liệu khách hàng");
  });
});
