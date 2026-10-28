import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { kbWorklistApi, quarantineReasonLabel } from "@/lib/kbWorklistApi";
import { call } from "@/lib/http";

vi.mock("@/lib/http", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/http")>();
  return { ...actual, call: vi.fn() };
});

describe("quarantineReasonLabel — bảng tra từ vựng đóng", () => {
  it("dịch mọi mã QUARANTINE_REASONS sang tiếng Việt", () => {
    expect(quarantineReasonLabel("duplicate_run")).toBe("Trùng lần nạp trước");
    expect(quarantineReasonLabel("noise_token")).toBe("Lẫn ký tự nhiễu");
    expect(quarantineReasonLabel("cell_not_in_source")).toBe("Ô không có trong văn bản nguồn");
    expect(quarantineReasonLabel("measure_not_numeric")).toBe("Giá trị không phải số");
  });

  it("mã lạ hiện nguyên trạng, rỗng ⇒ dấu gạch", () => {
    expect(quarantineReasonLabel("brand_new_reason")).toBe("brand_new_reason");
    expect(quarantineReasonLabel("")).toBe("—");
  });
});

describe("kbWorklistApi — đường gọi typed client", () => {
  beforeEach(() => vi.clearAllMocks());
  afterEach(() => vi.restoreAllMocks());

  it("counts() bóc map từ {counts:{...}} và rỗng ⇒ {}", async () => {
    vi.mocked(call).mockResolvedValueOnce({ counts: { faq: 3, quarantine: 4 } });
    expect(await kbWorklistApi.counts()).toEqual({ faq: 3, quarantine: 4 });

    vi.mocked(call).mockResolvedValueOnce({});
    expect(await kbWorklistApi.counts()).toEqual({});

    expect(vi.mocked(call)).toHaveBeenCalledWith("/kb/worklist/counts");
  });

  it("quarantine() luôn gửi status=quarantined và chuyển con trỏ", async () => {
    vi.mocked(call).mockResolvedValue({ items: [], next_cursor: null, has_more: false });

    await kbWorklistApi.quarantine();
    expect(vi.mocked(call)).toHaveBeenLastCalledWith("/kb/tables?status=quarantined");

    await kbWorklistApi.quarantine({ cursor: "abc", limit: 20 });
    const path = vi.mocked(call).mock.calls.at(-1)?.[0] as string;
    expect(path.startsWith("/kb/tables?")).toBe(true);
    expect(path).toContain("status=quarantined");
    expect(path).toContain("cursor=abc");
    expect(path).toContain("limit=20");
    // KHÔNG offset pagination (api-contract §3).
    expect(path).not.toContain("page=");
    expect(path).not.toContain("offset=");
  });

  it("v2: quarantine({document_id}) lọc theo văn bản (link “Xử lý một phần”)", async () => {
    vi.mocked(call).mockResolvedValue({ items: [], next_cursor: null, has_more: false });
    await kbWorklistApi.quarantine({ document_id: 7 });
    expect(vi.mocked(call)).toHaveBeenLastCalledWith("/kb/tables?status=quarantined&document_id=7");
  });
});
