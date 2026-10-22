import { beforeEach, describe, expect, it, vi } from "vitest";
import { teachRunResultApi } from "@/lib/teachRunResultApi";
import { call } from "@/lib/http";

vi.mock("@/lib/http", async (orig) => ({ ...(await orig<typeof import("@/lib/http")>()), call: vi.fn() }));

beforeEach(() => vi.clearAllMocks());

describe("teachRunResultApi.downloadUrl (review UI-9)", () => {
  it("xin link bằng ĐÚNG mã artifact của tóm tắt — không tìm theo tên/đường dẫn", async () => {
    vi.mocked(call).mockResolvedValueOnce({ url: "https://minio.example/signed" });
    const url = await teachRunResultApi.downloadUrl({ artifact_id: 9, name: "ket-qua.xlsx" });
    expect(url).toBe("https://minio.example/signed");
    expect(call).toHaveBeenCalledTimes(1);
    expect(call).toHaveBeenLastCalledWith("/artifacts/9/download-url");
  });

  it("server không trả link ⇒ ném lỗi, không mở gì", async () => {
    vi.mocked(call).mockResolvedValueOnce({});
    await expect(teachRunResultApi.downloadUrl({ artifact_id: 9, name: "x" })).rejects.toThrow("download_url_missing");
  });
});
