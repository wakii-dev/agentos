/**
 * Phiên dạy việc — **danh tính của file mẫu** (spec v3-teach-byot O-1, AD-5).
 *
 * Luật chốt ở đây (đỏ khi gỡ bản sửa): slot gửi lên server phải suy từ TÊN FILE,
 * không bao giờ từ số lượng file đang có ở FE.
 *
 * Vì sao quan trọng: `state.samples` không bền (bản nháp server không trả kho
 * mẫu), nên sau khi mở lại phiên nó rỗng. Với cách đánh số cũ (`upload_${n+1}`)
 * lần nạp sau khi mở lại luôn bắt đầu từ `upload_1` và **đè lên slot cùng tên
 * đã có trên server** — backend GỘP file mới vào slot đó
 * (`_source_sample_writer.persist_uploaded_sample`), tạo ra một "nguồn" mang tên
 * file A nhưng có cột A ∪ B. Đó là silent-wrong ở biên FE↔BE, và nó làm sai
 * đúng thứ AD-5 dựng ra để bảo vệ (khoá/cột so sánh lấy từ header THẬT của ĐÚNG
 * file).
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { renderHook, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { type ReactNode } from "react";
import { sampleSlotId, useTeachSession } from "@/components/teach/useTeachSession";
import { teachApi, type TeachSamplePreview } from "@/lib/teachApi";

vi.mock("@/lib/teachApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/teachApi")>();
  return {
    ...actual,
    teachApi: {
      createSession: vi.fn(),
      getDraft: vi.fn(),
      uploadSample: vi.fn(),
      streamChat: vi.fn(() => () => {}),
      undoTurn: vi.fn(),
      runTrial: vi.fn(),
      activate: vi.fn(),
    },
  };
});

vi.mock("@/lib/api", () => ({
  api: { me: vi.fn().mockResolvedValue({ username: "finance.lead", groups: [] }) },
}));

vi.mock("@/lib/workforceApi", () => ({
  workforceApi: { listWorkers: vi.fn().mockResolvedValue({ items: [] }) },
}));

function wrapper({ children }: { children: ReactNode }) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return <QueryClientProvider client={client}>{children}</QueryClientProvider>;
}

/** Hook trên một phiên ĐÃ CÓ (đúng cảnh mở lại phiên: `state.samples` rỗng). */
function mountSession(sessionId = "tsess_abc") {
  return renderHook(
    () => useTeachSession({
      sessionId,
      onSessionCreated: () => {},
      onActivated: () => {},
    }),
    { wrapper },
  );
}

function csv(name: string): File {
  return new File(["ref,so_tien\nTX-1,10\n"], name, { type: "text/csv" });
}

function preview(slot: string, filename: string): TeachSamplePreview {
  return { slot, filename, columns: ["ref", "so_tien"], rows: [] };
}

const slotsSentToServer = () =>
  vi.mocked(teachApi.uploadSample).mock.calls.map((call) => call[2]);

describe("sampleSlotId", () => {
  it("là tên file, không phải số thứ tự", () => {
    expect(sampleSlotId("sao-ke-mb.csv")).toBe("sao-ke-mb.csv");
  });

  it("file khác nhau ⇒ slot khác nhau (không gộp hai nguồn vào một slot)", () => {
    expect(sampleSlotId("sao-ke.csv")).not.toBe(sampleSlotId("so-ke-toan.csv"));
  });

  it("bỏ phần đường dẫn và ký tự điều khiển; rỗng ⇒ vẫn có danh tính", () => {
    expect(sampleSlotId("C:\\Users\\ke-toan\\sao ke.xlsx")).toBe("sao ke.xlsx");
    expect(sampleSlotId("   ")).toBe("upload");
  });

  it("cắt ở 200 ký tự (backend từ chối danh tính nguồn > 240)", () => {
    expect(sampleSlotId(`${"a".repeat(300)}.csv`)).toHaveLength(200);
  });
});

describe("useTeachSession — nạp file mẫu", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(teachApi.getDraft).mockResolvedValue({ session_id: "tsess_abc" });
    vi.mocked(teachApi.uploadSample).mockImplementation(
      async (_session: string, file: File, slot: string) => preview(slot, file.name),
    );
  });

  it("gửi slot theo TÊN FILE cho từng file, không theo thứ tự nạp", async () => {
    const { result } = mountSession();
    result.current.uploadSamples([csv("sao-ke.csv"), csv("so-ke-toan.csv")]);
    await waitFor(() => expect(teachApi.uploadSample).toHaveBeenCalledTimes(2));
    expect(slotsSentToServer()).toEqual(["sao-ke.csv", "so-ke-toan.csv"]);
  });

  it("mở lại phiên rồi nạp file MỚI ⇒ KHÔNG dùng lại slot của file cũ", async () => {
    // Phiên đã có `sao-ke.csv` trên server; FE vừa mở lại nên danh sách local rỗng.
    const { result } = mountSession();
    result.current.uploadSamples([csv("so-ke-toan.csv")]);
    await waitFor(() => expect(teachApi.uploadSample).toHaveBeenCalledTimes(1));
    expect(slotsSentToServer()).toEqual(["so-ke-toan.csv"]);
    // Cách cũ (`upload_${samples.length + 1}`) trả `upload_1` ở đây ⇒ đè slot của
    // `sao-ke.csv` đã nạp trước khi mở lại.
    expect(slotsSentToServer()[0]).not.toMatch(/^upload_\d+$/);
  });

  it("nạp lại CHÍNH file đó ⇒ cùng slot (server thay thế, không nhân đôi nguồn)", async () => {
    const { result } = mountSession();
    result.current.uploadSamples([csv("sao-ke.csv")]);
    await waitFor(() => expect(teachApi.uploadSample).toHaveBeenCalledTimes(1));
    await waitFor(() => expect(result.current.state.samples).toHaveLength(1));

    result.current.uploadSamples([csv("sao-ke.csv")]);
    await waitFor(() => expect(teachApi.uploadSample).toHaveBeenCalledTimes(2));
    expect(slotsSentToServer()).toEqual(["sao-ke.csv", "sao-ke.csv"]);
    expect(result.current.state.samples).toHaveLength(1);
  });
});
