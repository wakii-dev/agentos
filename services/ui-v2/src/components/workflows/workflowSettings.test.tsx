/**
 * Review UI-3: R-7 / R-15 sau kích hoạt — danh sách lặp và người nhận tin sửa được ở trang
 * cài đặt quy trình qua đúng client có sẵn (`teachParamSetApi`, `notifyRecipientsApi`).
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { ReactNode } from "react";
import { WorkflowNotifyRecipientsEditor } from "@/components/workflows/WorkflowNotifyRecipientsEditor";
import { WorkflowParamSetsEditor } from "@/components/workflows/WorkflowParamSetsEditor";
import { paramSetBody, paramSetColumns, paramSetDraft } from "@/components/workflows/workflowSettingsModel";
import { notifyRecipientsApi } from "@/lib/notifyRecipientsApi";
import { teachParamSetApi, type WorkflowParamSet } from "@/lib/teachParamSetApi";

vi.mock("@/lib/notifyRecipientsApi", async (orig) => {
  const actual = await orig<typeof import("@/lib/notifyRecipientsApi")>();
  return { ...actual, notifyRecipientsApi: { get: vi.fn(), put: vi.fn() } };
});
vi.mock("@/lib/teachParamSetApi", async (orig) => {
  const actual = await orig<typeof import("@/lib/teachParamSetApi")>();
  return { ...actual, teachParamSetApi: { get: vi.fn(), put: vi.fn() } };
});

function wrap(node: ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  return render(<QueryClientProvider client={client}>{node}</QueryClientProvider>);
}

const SET: WorkflowParamSet = {
  param_set_id: "wps_1", workflow_id: "wf_1", step_id: "map_0", login_policy: "fresh", status: "active",
  rows: [
    { row_key: "wpr_aaa", label: "Hà Nội", values: { mst: "0101", ky: 3 } },
    { row_key: "wpr_bbb", label: "Đà Nẵng", values: { mst: "0202", ky: 3 } },
  ],
};

beforeEach(() => vi.clearAllMocks());

describe("workflowSettingsModel", () => {
  it("giữ row_key của dòng cũ khi lưu, dòng mới để server cấp; kiểu theo giá trị", () => {
    const params = paramSetColumns(SET);
    expect(params.map((p) => [p.key, p.type])).toEqual([["mst", "text"], ["ky", "number"]]);
    const draft = paramSetDraft(SET);
    draft.rows.push({ label: "Cần Thơ", values: { mst: "0303", ky: "4" } });
    const body = paramSetBody(draft, params);
    expect(body.rows.map((r) => r.row_key ?? null)).toEqual(["wpr_aaa", "wpr_bbb", null]);
    expect(body.rows[2].values).toEqual({ mst: "0303", ky: 4 });
  });
});

describe("cột có kiểu của bản ghi (review UI-3)", () => {
  it("server trả iterate_params ⇒ cột theo đúng kiểu bản ghi, không đoán theo giá trị", () => {
    const typed: WorkflowParamSet = { ...SET, iterate_params: [
      { key: "mst", label: "Mã số thuế", type: "text", mode: "iterate", required: true },
      { key: "ky", label: "Kỳ", type: "date", format: "dd/MM/yyyy", mode: "iterate", required: true },
    ] };
    expect(paramSetColumns(typed).map((p) => [p.key, p.label, p.type])).toEqual([
      ["mst", "Mã số thuế", "text"], ["ky", "Kỳ", "date"]]);
  });
});

describe("WorkflowParamSetsEditor (R-7 sau kích hoạt)", () => {
  it("chỉ hiện bước có danh sách; sửa nhãn rồi lưu ⇒ PUT đúng bước, giữ row_key", async () => {
    vi.mocked(teachParamSetApi.get).mockImplementation(async (_wf, step) => (step === "map_0" ? SET : null));
    vi.mocked(teachParamSetApi.put).mockResolvedValue(SET);
    wrap(<WorkflowParamSetsEditor workflowId="wf_1" stepIds={["fetch_0", "map_0"]} />);
    const label = await screen.findByLabelText("Nhãn dòng 2");
    fireEvent.change(label, { target: { value: "Đà Nẵng 2" } });
    fireEvent.click(screen.getByRole("button", { name: "Lưu danh sách" }));
    await waitFor(() => expect(teachParamSetApi.put).toHaveBeenCalled());
    const [wf, step, body] = vi.mocked(teachParamSetApi.put).mock.calls[0];
    expect([wf, step]).toEqual(["wf_1", "map_0"]);
    expect(body.rows.map((r) => [r.row_key, r.label])).toEqual([["wpr_aaa", "Hà Nội"], ["wpr_bbb", "Đà Nẵng 2"]]);
  });
});

describe("WorkflowNotifyRecipientsEditor (R-15 sau kích hoạt)", () => {
  it("thêm người nhận rồi lưu ⇒ PUT danh sách đầy đủ của bước", async () => {
    vi.mocked(notifyRecipientsApi.get).mockResolvedValue({
      workflow_id: "wf_1", requires_activation_approval: true,
      items: [
        { step_id: "notify_1", email: "owner@congty.vn", role: "owner", status: "active" },
        { step_id: "notify_1", email: "a@congty.vn", role: "extra", status: "active" },
      ],
    });
    vi.mocked(notifyRecipientsApi.put).mockResolvedValue({ workflow_id: "wf_1", requires_activation_approval: true, items: [] });
    wrap(<WorkflowNotifyRecipientsEditor workflowId="wf_1" />);
    expect(await screen.findByText("a@congty.vn")).toBeTruthy();
    expect(screen.queryByText("owner@congty.vn")).toBeNull();
    fireEvent.change(screen.getByLabelText("Thêm người nhận (email công ty)"), { target: { value: "b@congty.vn" } });
    fireEvent.click(screen.getByRole("button", { name: "Thêm" }));
    fireEvent.click(screen.getByRole("button", { name: "Lưu người nhận" }));
    await waitFor(() => expect(notifyRecipientsApi.put).toHaveBeenCalledWith("wf_1", "notify_1", ["a@congty.vn", "b@congty.vn"]));
  });
});
