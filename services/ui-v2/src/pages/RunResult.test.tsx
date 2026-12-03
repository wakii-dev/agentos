/**
 * AD-S5-4 (OQ-G3): một ca làm bị từ chối ở bước duyệt kết thúc `succeeded` với
 * `outcome = "rejected"`. Trang kết quả phải nói rõ "Bị từ chối duyệt" (ai, bước nào,
 * lý do) — không hiện "Hoàn thành" như một ca làm chạy hết.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

vi.mock("@/components/trust/TrustReconciliation", () => ({ TrustReconciliation: () => null }));
vi.mock("@/components/trust/TrustQuestions", () => ({ TrustQuestions: () => null }));
vi.mock("@/components/audit/AuditTimeline", () => ({ AuditTimeline: () => null }));
vi.mock("@/components/runs/RunSummaryCard", () => ({ RunSummaryCard: () => null }));
vi.mock("@/components/runs/RunResultTables", () => ({ RunResultTables: () => null }));
vi.mock("@/components/runs/RunLiveView", () => ({ RunLiveView: () => null }));
vi.mock("@/components/runs/useRunLive", () => ({
  useRunLive: () => ({ live: { result: null }, connection: "idle" }),
}));

import { RunResultPage } from "@/pages/RunResult";
import { api } from "@/lib/api";
import { teachRunResultApi } from "@/lib/teachRunResultApi";
import type { RunDetail } from "@/lib/types";
import { spyDownloads } from "@/test/downloadKit";

function detail(over: Partial<RunDetail>): RunDetail {
  return {
    run_id: "run_1", workflow_id: "wf_hr_12", workflow_name: "Tăng/giảm BHXH",
    status: "succeeded", started_at: new Date().toISOString(), finished_at: null,
    error: null, steps: [], artifacts: [], source_files: [], ...over,
  };
}

function renderPage() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={["/runs/run_1"]}>
        <Routes><Route path="/runs/:id" element={<RunResultPage />} /></Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("RunResultPage — outcome", () => {
  beforeEach(() => vi.restoreAllMocks());

  it("says the run was rejected, by whom, at which step and why", async () => {
    vi.spyOn(api, "getRun").mockResolvedValue(detail({
      outcome: "rejected",
      outcome_detail: { approval_id: "appr_1", step_id: "s04_approval",
                        decided_by: "hr.approver", reason: "Thiếu chứng từ", decided_at: null },
    }));
    renderPage();
    expect(await screen.findByText("Bị từ chối duyệt")).toBeTruthy();
    const note = screen.getByRole("status");
    for (const part of ["hr.approver", "s04_approval", "Thiếu chứng từ"]) {
      expect(note.textContent).toContain(part);
    }
  });

  it("shows no rejection note for a completed run", async () => {
    vi.spyOn(api, "getRun").mockResolvedValue(detail({ outcome: "completed" }));
    renderPage();
    await screen.findByText("Tăng/giảm BHXH");
    expect(screen.queryByText("Bị từ chối duyệt")).toBeNull();
    expect(screen.queryByRole("status")).toBeNull();
  });

  it.each([
    ["awaiting_login", "Anh/chị finance.lead chưa đăng ký PAT Jira. Vào Kết nối của tôi → Jira để đăng ký."],
    ["degraded", "Chưa cấp quyền nào: không tìm thấy tài khoản cần cấp quyền trên Jira/Confluence."],
  ])("shows the run's own sentence for %s, not only in the log", async (status, error) => {
    vi.spyOn(api, "getRun").mockResolvedValue(detail({ status, error }));
    renderPage();
    expect((await screen.findByText(error)).getAttribute("role")).toBe("status");
  });

  it("drops the machine prefix of the run's message (`[?:fetch]`, exception class)", async () => {
    const sentence = "Không còn phiên đăng nhập của finance.approver để gọi jira-admin — chạy lại quy trình.";
    vi.spyOn(api, "getRun").mockResolvedValue(detail({ status: "failed", error: `McpCallActivityError: ${sentence}` }));
    renderPage();
    const note = await screen.findByRole("alert");
    expect(note.textContent).toContain(sentence);
    expect(note.textContent).not.toContain("McpCallActivityError");
  });

  it("keeps a running run free of an explanation note", async () => {
    vi.spyOn(api, "getRun").mockResolvedValue(detail({ status: "running", error: "x" }));
    renderPage();
    await screen.findByText("Tăng/giảm BHXH");
    expect(screen.queryByText("x")).toBeNull();
  });
});

describe("RunResultPage — report files (#1633)", () => {
  beforeEach(() => vi.restoreAllMocks());

  const withFile = () => detail({ artifacts: [{ id: "43", name: "d02-lt-bao-giam-bhxh.xlsx",
    content_type: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" }] });

  it("downloads a report file through its signed link, in place (no new tab)", async () => {
    vi.spyOn(api, "getRun").mockResolvedValue(withFile());
    const url = vi.spyOn(teachRunResultApi, "downloadUrl").mockResolvedValue("https://minio.example/signed");
    const dl = spyDownloads();
    renderPage();
    fireEvent.click(await screen.findByRole("button", { name: "Tải d02-lt-bao-giam-bhxh.xlsx" }));
    await waitFor(() => expect(dl.hrefs).toEqual(["https://minio.example/signed"]));
    expect(url).toHaveBeenCalledWith({ artifact_id: "43" });
    expect(dl.open).not.toHaveBeenCalled();
    dl.restore();
    expect(screen.queryByText(/link ký sẵn qua API/)).toBeNull();
  });

  it("says so when the link cannot be fetched, without downloading or opening a tab", async () => {
    vi.spyOn(api, "getRun").mockResolvedValue(withFile());
    vi.spyOn(teachRunResultApi, "downloadUrl").mockRejectedValue(new Error("artifact_not_found"));
    const dl = spyDownloads();
    renderPage();
    fireEvent.click(await screen.findByRole("button", { name: "Tải d02-lt-bao-giam-bhxh.xlsx" }));
    expect(await screen.findByText("Không lấy được link tải file — thử lại.")).toBeTruthy();
    expect(dl.hrefs).toEqual([]);
    expect(dl.open).not.toHaveBeenCalled();
    dl.restore();
  });
});

describe("RunResultPage — preview next to download (#1727)", () => {
  beforeEach(() => vi.restoreAllMocks());

  it("every previewable report has Xem trước beside Tải về and opens the file in a dialog", async () => {
    vi.spyOn(api, "getRun").mockResolvedValue(detail({ artifacts: [
      { id: "50", name: "kq.csv", content_type: "text/csv" },
      { id: "51", name: "goc.zip", content_type: "application/zip" },
    ] }));
    vi.spyOn(teachRunResultApi, "downloadUrl").mockResolvedValue("https://files.test/kq?sig=1");
    vi.stubGlobal("fetch", vi.fn(async () => new Response("ma,sl\nA1,5\n")));
    renderPage();
    fireEvent.click(await screen.findByRole("button", { name: "Xem trước kq.csv" }));
    const dialog = await screen.findByRole("dialog");
    expect(await within(dialog).findByText("A1")).toBeTruthy();
    expect(teachRunResultApi.downloadUrl).toHaveBeenCalledWith({ artifact_id: "50", name: "kq.csv" });
    // Loại không hỗ trợ: không có nút Xem trước, vẫn có Tải về + chú thích.
    expect(screen.queryByRole("button", { name: "Xem trước goc.zip" })).toBeNull();
    expect(screen.getByRole("button", { name: "Tải goc.zip" })).toBeTruthy();
    expect(screen.getByTestId("preview-unsupported")).toBeTruthy();
  });
});

describe("RunResultPage — quy trình tên rỗng (#1781)", () => {
  beforeEach(() => vi.restoreAllMocks());

  it("workflow_name rỗng ⇒ tiêu đề là tên dự phòng kèm mã (cùng helper với danh sách/chi tiết)", async () => {
    vi.spyOn(api, "getRun").mockResolvedValue(detail({ workflow_name: "  ", workflow_id: "cross_domain.fptshop_overview.v1" }));
    renderPage();
    expect((await screen.findByRole("heading", { level: 1 })).textContent).toBe("Quy trình chưa đặt tên (…_overview.v1)");
  });

  it("không có cả tên lẫn mã quy trình ⇒ giữ tiêu đề chung “Kết quả chạy”", async () => {
    vi.spyOn(api, "getRun").mockResolvedValue(detail({ workflow_name: "", workflow_id: "" as never }));
    renderPage();
    expect((await screen.findByRole("heading", { level: 1 })).textContent).toBe("Kết quả chạy");
  });
});


describe("RunResultPage — chạy lại (spec run-rerun R-1, R-5)", () => {
  beforeEach(() => vi.restoreAllMocks());

  it("can_rerun false/vắng ⇒ không có nút Chạy lại / Sửa dữ liệu rồi chạy", async () => {
    vi.spyOn(api, "getRun").mockResolvedValue(detail({ status: "failed", can_rerun: false }));
    renderPage();
    await screen.findByText("Tăng/giảm BHXH");
    expect(screen.queryByRole("button", { name: "Chạy lại" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Sửa dữ liệu rồi chạy" })).toBeNull();
  });

  it("can_rerun true ⇒ hiện cả hai nút cạnh trạng thái", async () => {
    vi.spyOn(api, "getRun").mockResolvedValue(detail({ status: "failed", can_rerun: true }));
    renderPage();
    expect(await screen.findByRole("button", { name: "Chạy lại" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Sửa dữ liệu rồi chạy" })).toBeTruthy();
  });
});
