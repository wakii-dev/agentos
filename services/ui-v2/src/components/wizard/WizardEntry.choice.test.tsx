import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { WizardEntry } from "@/components/wizard/WizardEntry";
import { api } from "@/lib/api";

vi.mock("@/lib/api", () => ({
  api: { fromRequirement: vi.fn(), uploadSample: vi.fn(), sampleColumns: vi.fn() },
}));
vi.mock("@/components/wizard/RecordingStudio", () => ({ RecordingStudio: () => <div>Recording studio</div> }));

function renderEntry(onCreated = vi.fn()) {
  const client = new QueryClient({ defaultOptions: { mutations: { retry: false } } });
  render(<QueryClientProvider client={client}><WizardEntry onCreated={onCreated} /></QueryClientProvider>);
  return onCreated;
}

describe("WizardEntry Excel choice", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(api.fromRequirement).mockResolvedValue({ data: { session_id: "session-1" } });
    vi.mocked(api.uploadSample).mockResolvedValue({});
    vi.mocked(api.sampleColumns).mockResolvedValue({} as Awaited<ReturnType<typeof api.sampleColumns>>);
  });

  it("starts with only the name and Excel question", () => {
    renderEntry();
    expect(screen.getByLabelText("Đặt tên cho quy trình")).toBeTruthy();
    expect(screen.getByText("Bạn có thao tác với file excel không?")).toBeTruthy();
    expect(screen.queryByLabelText("Mô tả việc cần làm")).toBeNull();
    expect(screen.queryByText(/Bắt đầu dạy/)).toBeNull();
    expect(screen.queryByLabelText(/File bạn tự tải lên/)).toBeNull();
    expect((screen.getByRole("button", { name: /Tiếp tục/ }) as HTMLButtonElement).disabled).toBe(true);
  });

  it("uses the name as description in the Excel branch", async () => {
    const onCreated = renderEntry();
    fireEvent.change(screen.getByLabelText("Đặt tên cho quy trình"), { target: { value: "Báo cáo tháng" } });
    fireEvent.click(screen.getByRole("radio", { name: "Có" }));
    expect(screen.getByText(/Bắt đầu dạy/)).toBeTruthy();
    expect(screen.getByLabelText(/File bạn tự tải lên/)).toBeTruthy();
    expect(screen.queryByLabelText("Mô tả việc cần làm")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: /Tiếp tục/ }));
    await waitFor(() => expect(onCreated).toHaveBeenCalledOnce());
    const form = vi.mocked(api.fromRequirement).mock.calls[0][0] as FormData;
    expect(form.get("name")).toBe("Báo cáo tháng");
    expect(form.get("description")).toBe("Báo cáo tháng");
  });

  it("requires a description without Excel and ignores files selected in the other branch", async () => {
    const onCreated = renderEntry();
    fireEvent.change(screen.getByLabelText("Đặt tên cho quy trình"), { target: { value: "Theo dõi doanh thu" } });
    fireEvent.click(screen.getByRole("radio", { name: "Có" }));
    fireEvent.change(screen.getByLabelText(/File bạn tự tải lên/), {
      target: { files: [new File(["a,b"], "input.csv", { type: "text/csv" })] },
    });
    fireEvent.click(screen.getByRole("radio", { name: "Không" }));
    expect(screen.queryByLabelText(/File bạn tự tải lên/)).toBeNull();
    expect((screen.getByRole("button", { name: /Tiếp tục/ }) as HTMLButtonElement).disabled).toBe(true);
    fireEvent.change(screen.getByLabelText("Mô tả việc cần làm"), { target: { value: "Tổng hợp số liệu từ portal" } });
    fireEvent.click(screen.getByRole("button", { name: /Tiếp tục/ }));
    await waitFor(() => expect(onCreated).toHaveBeenCalledOnce());
    expect((vi.mocked(api.fromRequirement).mock.calls[0][0] as FormData).get("description"))
      .toBe("Tổng hợp số liệu từ portal");
    expect(api.uploadSample).not.toHaveBeenCalled();
    expect(onCreated.mock.calls[0][1].inputs).toEqual([]);
  });
});
