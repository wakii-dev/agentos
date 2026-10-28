/**
 * Dữ liệu mẫu + render cho test tab "Từ điển" v2 (chỉ dùng trong `*.test.tsx`). Mỗi file
 * test vẫn tự `vi.mock("@/lib/kbShorthandApi")` (vi.mock được hoist theo file).
 */
import { render } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { vi } from "vitest";
import { DictionaryTab } from "@/components/kb/DictionaryTab";
import { ApiError } from "@/lib/http";
import { kbShorthandApi } from "@/lib/kbShorthandApi";
import type { KbDictionaryLevel, KbShorthand, KbSynonymSet } from "@/lib/kbShorthandTypes";

export function abbr(over: Partial<KbShorthand> = {}): KbShorthand {
  return {
    id: 737, term: "bhtn", expansion: "bảo hiểm thất nghiệp", kind: "abbreviation", status: "active",
    source: "admin", note: null, created_by: "hr.lead", created_at: null, updated_at: null,
    source_document_id: null, shared: false, group_id: null, row_version: 1, ...over,
  };
}

export function synSet(over: Partial<KbSynonymSet> = {}): KbSynonymSet {
  const terms = over.terms ?? ["nghỉ sinh", "nghỉ đẻ", "nghỉ thai sản"];
  const status = over.status ?? "active";
  return {
    group_id: 770, shared: false, status, terms,
    members: terms.map((t, i) => ({ id: 770 + i, term: t, status })),
    pending_terms: [], row_version: 42, updated_at: "2026-10-27T00:00:00Z", ...over,
  };
}

/** Dòng thành viên của bộ (nguồn hiển thị). */
export function member(groupId: number, over: Partial<KbShorthand> = {}): KbShorthand {
  return abbr({ id: groupId, term: "nghỉ sinh", kind: "synonym", group_id: groupId, created_by: "Trần Thị B", ...over });
}

export function apiError(status: number, detail: Record<string, unknown>): ApiError {
  return new ApiError(status, "err", JSON.stringify({ detail }));
}

export function mockDictionary(
  { level = "admin", rows = [abbr()], sets = [synSet()] }:
  { level?: KbDictionaryLevel; rows?: KbShorthand[]; sets?: KbSynonymSet[] } = {},
) {
  vi.mocked(kbShorthandApi.listShorthand).mockResolvedValue({
    shorthand: rows, count: rows.length, statuses: ["active", "proposed", "rejected"],
    kinds: ["abbreviation", "synonym"], my_level: level,
  });
  vi.mocked(kbShorthandApi.listSynonymSets).mockResolvedValue({ sets, count: sets.length, my_level: level });
}

export function renderDictionary() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <DictionaryTab />
    </QueryClientProvider>,
  );
}

