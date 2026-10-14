import { beforeEach, describe, expect, it, vi } from "vitest";
import { act, fireEvent, render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { DocumentUploadForm } from "@/components/kb/DocumentUploadForm";
import { kbApi } from "@/lib/kbApi";
import type { KbScope } from "@/lib/kbTypes";

vi.mock("@/lib/kbApi", () => ({ kbApi: { uploadDocument: vi.fn(), getJob: vi.fn() } }));

const SCOPES: KbScope[] = [
  { id: 12, tenant_id: "long_chau", business_unit: "pharmacy", label: "Long Châu · Nhà thuốc",
    aliases: [], source_department_codes: [], status: "active" },
  { id: 13, tenant_id: "long_chau", business_unit: "vaccine", label: "Long Châu · Vaccine",
    aliases: [], source_department_codes: [], status: "active" },
];

function renderForm() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const onIngested = vi.fn();
  render(
    <QueryClientProvider client={client}>
      <DocumentUploadForm scopes={SCOPES} onIngested={onIngested} />
    </QueryClientProvider>,
  );
  return { onIngested };
}

function pickFile() {
  fireEvent.change(screen.getByLabelText("Tệp văn bản"), {
    target: { files: [new File(["x"], "qd.pdf", { type: "application/pdf" })] },
  });
}

function submit() {
  fireEvent.click(screen.getByRole("button", { name: "Tải lên" }));
}

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(kbApi.getJob).mockResolvedValue({
    job_id: "job_1", document_id: 41, status: "ready",
    error_code: null, filename: "qd.pdf", title: "Quy định", created_at: null,
  });
});

describe("Quản trị kho văn bản — biểu mẫu tải lên", () => {
  it("chặn gửi khi chưa chọn phạm vi áp dụng", async () => {
    renderForm();
    pickFile();
    submit();

    expect(await screen.findByText("Chọn ít nhất một phạm vi áp dụng.")).toBeTruthy();
    expect(kbApi.uploadDocument).not.toHaveBeenCalled();
  });

  it("chặn gửi khi chưa chọn tệp", async () => {
    renderForm();
    fireEvent.click(screen.getByLabelText("Long Châu · Vaccine"));
    submit();

    expect(await screen.findByText("Chọn tệp văn bản (PDF, DOCX, MD/TXT) trước khi tải lên.")).toBeTruthy();
    expect(kbApi.uploadDocument).not.toHaveBeenCalled();
  });

  it("chặn gửi khi ngày hết hiệu lực nhỏ hơn ngày hiệu lực", async () => {
    renderForm();
    pickFile();
    fireEvent.click(screen.getByLabelText("Long Châu · Vaccine"));
    fireEvent.change(screen.getByLabelText("Hiệu lực từ"), { target: { value: "2026-03-01" } });
    fireEvent.change(screen.getByLabelText("Hết hiệu lực"), { target: { value: "2026-01-01" } });
    submit();

    expect(await screen.findByText("Ngày hết hiệu lực phải không nhỏ hơn ngày hiệu lực.")).toBeTruthy();
    expect(kbApi.uploadDocument).not.toHaveBeenCalled();
  });

  it("gửi đủ scope_ids + audience mặc định “tất cả”, rồi poll job tới ready", async () => {
    vi.mocked(kbApi.uploadDocument).mockResolvedValue({
      document_id: null, job_id: "job_1", status: "processing",
    });
    const { onIngested } = renderForm();

    pickFile();
    fireEvent.click(screen.getByLabelText("Long Châu · Vaccine"));
    fireEvent.change(screen.getByLabelText("Mã văn bản"), { target: { value: "QĐ-2026-015" } });
    await act(async () => {
      submit();
    });

    expect(kbApi.uploadDocument).toHaveBeenCalledWith(expect.objectContaining({
      scope_ids: [13], doc_code: "QĐ-2026-015", audience: [{ kind: "all" }],
    }));
    // Job kết thúc ⇒ danh sách được refresh một lần.
    expect(await screen.findByText("Đã xử lý xong — văn bản sẵn dùng.")).toBeTruthy();
    expect(onIngested).toHaveBeenCalled();
  });

  it("chuyển quyền xem sang nhóm/vai trò thì gửi đúng audience", async () => {
    vi.mocked(kbApi.uploadDocument).mockResolvedValue({
      document_id: null, job_id: "job_1", status: "processing",
    });
    renderForm();

    pickFile();
    fireEvent.click(screen.getByLabelText("Long Châu · Vaccine"));
    fireEvent.click(screen.getByLabelText("Giới hạn theo nhóm / vai trò"));
    fireEvent.change(screen.getByLabelText("Tên nhóm / vai trò 1"), { target: { value: "finance.tax_lead" } });
    await act(async () => {
      submit();
    });

    expect(kbApi.uploadDocument).toHaveBeenCalledWith(expect.objectContaining({
      audience: [{ kind: "group", value: "finance.tax_lead" }],
    }));
  });

  // TD-0281: the picker's accept list is the FE half of the upload contract —
  // it must match services/api/_kb_upload.allowed_extensions() (which now derives
  // .pptx from the shared format registry) and must NOT offer the legacy binary
  // Office formats, which the API refuses with a 422.
  it("nhận .pptx và không mời định dạng Office cũ", async () => {
    renderForm();
    const input = screen.getByLabelText("Tệp văn bản") as HTMLInputElement;
    const accepted = input.accept.split(",").map((s) => s.trim());

    expect(accepted).toEqual([".pdf", ".docx", ".xlsx", ".pptx", ".html", ".md", ".txt"]);
    expect(accepted).not.toContain(".doc");
    expect(accepted).not.toContain(".ppt");
    expect(accepted).not.toContain(".xls");
  });

  it("gửi được tệp .pptx", async () => {
    vi.mocked(kbApi.uploadDocument).mockResolvedValue({
      document_id: null, job_id: "job_1", status: "processing",
    });
    renderForm();

    fireEvent.change(screen.getByLabelText("Tệp văn bản"), {
      target: {
        files: [new File(["x"], "gioi-thieu.pptx", {
          type: "application/vnd.openxmlformats-officedocument.presentationml.presentation",
        })],
      },
    });
    fireEvent.click(screen.getByLabelText("Long Châu · Vaccine"));
    await act(async () => {
      submit();
    });

    expect(kbApi.uploadDocument).toHaveBeenCalledWith(expect.objectContaining({
      file: expect.objectContaining({ name: "gioi-thieu.pptx" }),
    }));
  });
});
