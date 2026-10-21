/**
 * TD-0533 — `useOwnerCandidates` không được cắt danh sách im lặng.
 *
 * Đỏ khi gỡ bản sửa: bỏ `truncated` (đọc `has_more`) ⇒ test đầu đỏ; bỏ việc gửi chữ
 * tìm lên server qua `q` ⇒ test thứ hai đỏ (người không có ở trang đầu không bao giờ
 * chọn được).
 */
import type { ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { act, renderHook, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { OWNER_PAGE_LIMIT, useOwnerCandidates } from "@/components/wizard/ownerCandidates";
import { api } from "@/lib/api";
import { workforceApi } from "@/lib/workforceApi";

vi.mock("@/lib/api", () => ({ api: { me: vi.fn() } }));
vi.mock("@/lib/workforceApi", () => ({ workforceApi: { listWorkers: vi.fn() } }));

const AN = {
  worker_id: "wk_1", display_name: "An Đối Soát", job_role: null, org_unit: null,
  owner_sub: null, manager_sub: null, visibility: "tenant", workplace: "cluster",
  delegation_level: 2, status: "active", workflows: [], usage: null, open_issues: 0,
  created_at: null, updated_at: null,
};

function wrapper({ children }: { children: ReactNode }) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return <QueryClientProvider client={client}>{children}</QueryClientProvider>;
}

describe("useOwnerCandidates — danh sách có thể chưa đủ", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(api.me).mockResolvedValue({ username: "u", roles: [], groups: [] } as never);
  });

  it("server báo has_more ⇒ truncated, và trang đầu xin đúng trần limit", async () => {
    vi.mocked(workforceApi.listWorkers).mockResolvedValue({
      items: [AN] as never, next_cursor: "c2", has_more: true,
    });
    const { result } = renderHook(() => useOwnerCandidates(), { wrapper });
    await waitFor(() => expect(result.current.candidates).toHaveLength(1));
    expect(result.current.truncated).toBe(true);
    expect(workforceApi.listWorkers).toHaveBeenCalledWith({ status: "active", limit: OWNER_PAGE_LIMIT });
  });

  it("gõ chữ tìm ⇒ hỏi lại server với q (đã cắt khoảng trắng)", async () => {
    vi.mocked(workforceApi.listWorkers).mockResolvedValue({
      items: [AN] as never, next_cursor: null, has_more: false,
    });
    const { result } = renderHook(() => useOwnerCandidates(), { wrapper });
    await waitFor(() => expect(result.current.candidates).toHaveLength(1));
    expect(result.current.truncated).toBe(false);

    act(() => result.current.setQuery("  An Kho "));
    expect(result.current.query).toBe("  An Kho ");
    await waitFor(() => expect(workforceApi.listWorkers).toHaveBeenLastCalledWith({
      status: "active", limit: OWNER_PAGE_LIMIT, q: "An Kho",
    }));
  });
});
