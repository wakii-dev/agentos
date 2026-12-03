import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { useFileDownload } from "@/components/runs/useArtifactDownload";
import type { PreviewSource } from "@/lib/artifactPreview/source";

function wrapper({ children }: { children: ReactNode }) {
  const client = new QueryClient({ defaultOptions: { mutations: { retry: false } } });
  return <QueryClientProvider client={client}>{children}</QueryClientProvider>;
}

const source = (getUrl: () => Promise<string>): PreviewSource => ({ key: "k", name: "ket-qua.xlsx", getUrl });

describe("useFileDownload", () => {
  afterEach(() => vi.restoreAllMocks());

  it("tải ngay trên trang bằng <a download>, không mở tab (BU: tab about:blank thừa)", async () => {
    const open = vi.spyOn(window, "open");
    const clicked: { href: string; download: string }[] = [];
    vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (this: HTMLAnchorElement) {
      clicked.push({ href: this.href, download: this.download });
    });
    const { result } = renderHook(() => useFileDownload(), { wrapper });
    act(() => result.current.start(source(async () => "https://s3.example.test/f?sig=1")));
    await waitFor(() => expect(clicked).toHaveLength(1));
    expect(clicked[0]).toEqual({ href: "https://s3.example.test/f?sig=1", download: "ket-qua.xlsx" });
    expect(open).not.toHaveBeenCalled();
    expect(document.querySelectorAll("a[download]")).toHaveLength(0);
  });

  it("xin link lỗi ⇒ trả lỗi cho nơi gọi, không tải, không mở tab", async () => {
    const open = vi.spyOn(window, "open");
    const click = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => undefined);
    const { result } = renderHook(() => useFileDownload(), { wrapper });
    act(() => result.current.start(source(async () => { throw new Error("403"); })));
    await waitFor(() => expect(result.current.error).toBeInstanceOf(Error));
    expect(click).not.toHaveBeenCalled();
    expect(open).not.toHaveBeenCalled();
  });
});
