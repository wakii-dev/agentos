/**
 * Phiên dạy việc — **danh tính của file mẫu** (spec v3-teach-byot O-1, AD-5).
 *
 * Luật chốt ở đây (đỏ khi gỡ bản sửa): slot gửi lên server phải suy từ TÊN FILE,
 * không bao giờ từ số lượng file đang có ở FE.
 *
 * Vì sao quan trọng: danh tính của một nguồn bền không được phép suy từ một danh
 * sách tạm. Với cách đánh số cũ (`upload_${n+1}`), lần nạp sau khi mở lại phiên
 * luôn bắt đầu từ `upload_1` và **đè lên slot cùng tên đã có trên server** —
 * backend GỘP file mới vào slot đó
 * (`_source_sample_writer.persist_uploaded_sample`), tạo ra một "nguồn" mang tên
 * file A nhưng có cột A ∪ B. Đó là silent-wrong ở biên FE↔BE, và nó làm sai
 * đúng thứ AD-5 dựng ra để bảo vệ (khoá/cột so sánh lấy từ header THẬT của ĐÚNG
 * file).
 *
 * Từ O-5 (`v3-stage3-unblock.html`) bản nháp trả thêm `uploaded_samples`, nên mở lại
 * phiên là khung "File mẫu" hiện lại — test cuối file ghim nguyên đường đó qua hook.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { renderHook, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { type ReactNode } from "react";
import { sampleSlotId, useTeachSession } from "@/components/teach/useTeachSession";
import { useOwnerCandidates } from "@/components/wizard/ownerCandidates";
import { teachApi, type TeachSamplePreview } from "@/lib/teachApi";

/**
 * Hook ứng viên làm chủ được mock để chứng minh hook này dùng **đúng bản dùng
 * chung** (xem describe "nguồn ứng viên làm chủ" ở cuối file), chứ không phải một
 * bản sao riêng trong `useTeachSession.ts`.
 */
vi.mock("@/components/wizard/ownerCandidates", () => ({
  useOwnerCandidates: vi.fn(() => ({
    candidates: [{ worker_id: "wk_shared_hook", display_name: "An Dùng Chung" }],
    viewerGroups: ["finance.tax_lead"],
    loading: false,
    error: null,
    truncated: false,
    query: "",
    setQuery: () => {},
  })),
}));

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

// Sự kiện sống của phiên có test riêng (`useTeachSessionLive.test.tsx`) — ở đây không mở stream.
vi.mock("@/lib/teachEventsApi", () => ({ subscribeTeachEvents: vi.fn(() => () => {}) }));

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

/**
 * Một bề mặt chọn chủ, một nguồn ứng viên (rules §3.5 · §6.4 · §13.1.3).
 *
 * Trang Dạy việc và biểu mẫu dự phòng (wizard bước 4) phải đọc danh sách ứng viên
 * từ **cùng một hook** — nếu không, "ai được giao" có hai định nghĩa (lọc khác
 * nhau, câu lỗi khác nhau) và hai màn sẽ nói lệch nhau về cùng một câu hỏi. Ở
 * lượt review này file đã có một bản sao riêng của hook; nó được gộp về
 * `components/wizard/ownerCandidates`.
 *
 * ĐỎ khi ai đó dựng lại một bản riêng trong file này: mock dưới đây sẽ không còn
 * được dùng, nên `owners` không mang giá trị mốc.
 */
describe("useTeachSession — nguồn ứng viên làm chủ", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(teachApi.getDraft).mockResolvedValue({ session_id: "tsess_abc" });
  });

  it("đọc ứng viên từ ĐÚNG hook dùng chung, không dựng bản riêng", async () => {
    const { result } = mountSession();
    await waitFor(() => expect(result.current.owners.candidates).toHaveLength(1));
    expect(result.current.owners.candidates[0].worker_id).toBe("wk_shared_hook");
    expect(result.current.owners.viewerGroups).toEqual(["finance.tax_lead"]);
    expect(useOwnerCandidates).toHaveBeenCalled();
  });
});

/**
 * O-5 — mở lại phiên là thấy lại khung "File mẫu".
 *
 * Đây là trace một giá trị đi **xuyên biên** (rules §8.5): `uploaded_samples` do
 * `GET /v2/setup/teach/{id}` trả (BE: `teams_draft_read_helpers.uploaded_samples_
 * projection`) → `teachApi.getDraft` → query bản nháp → `HYDRATE` → `state.samples`,
 * tức CHÍNH prop mà `TeachFileDrop` vẽ thẻ từ đó. Khai kiểu mà không ai đọc là bài học
 * TD-e (`trial_status`), nên test này kiểm đầu CUỐI: giá trị tới được chỗ hiển thị.
 */
describe("useTeachSession — mở lại phiên (O-5)", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(teachApi.getDraft).mockResolvedValue({
      session_id: "tsess_abc",
      uploaded_samples: [
        { slot: "sao-ke.csv", filename: "sao-ke.csv", columns: ["ref", "ngay", "so_tien"] },
        { slot: "so-ke-toan.csv", filename: "so-ke-toan.csv", columns: ["ref", "tai_khoan"] },
      ],
    });
  });

  it("khung 'File mẫu' hiện lại từ uploaded_samples, không cần nạp lại file", async () => {
    const { result } = mountSession();
    await waitFor(() => expect(result.current.state.samples).toHaveLength(2));
    expect(result.current.state.samples.map((item) => item.filename))
      .toEqual(["sao-ke.csv", "so-ke-toan.csv"]);
    expect(result.current.state.samples[0].columns).toEqual(["ref", "ngay", "so_tien"]);
    // Không có lần nạp nào: thẻ tới từ bản nháp durable, không từ hành động người dùng.
    expect(teachApi.uploadSample).not.toHaveBeenCalled();
  });
});
