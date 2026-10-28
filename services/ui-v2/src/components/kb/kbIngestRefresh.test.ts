import { describe, expect, it } from "vitest";
import { QueryClient } from "@tanstack/react-query";

import { refreshAfterIngest } from "./kbIngestRefresh";

// TD-0288: nạp văn bản xong phải làm mới cả FAQ (FaqTab dùng ["kb","faq","list",…]),
// không chỉ danh sách văn bản. Đỏ khi bỏ ["kb","faq"] khỏi danh sách.
describe("refreshAfterIngest", () => {
  it("làm cũ danh sách văn bản, danh sách FAQ và nhật ký cổng", () => {
    const qc = new QueryClient();
    const keys = [
      ["kb", "documents"],
      ["kb", "faq", "list", "pending", ""],
      ["kb", "gate-log", "all"],
      ["kb", "scopes"],
    ];
    for (const key of keys) qc.setQueryData(key, []);
    refreshAfterIngest(qc);
    const stale = (key: string[]) => qc.getQueryState(key)?.isInvalidated;
    expect(stale(keys[0])).toBe(true);
    expect(stale(keys[1])).toBe(true);
    expect(stale(keys[2])).toBe(true);
    expect(stale(keys[3])).toBe(false);
  });
});

// v2 R-48: chip "Cần xử lý" đọc /kb/warnings — văn bản vừa nạp phải làm cũ số đó.
describe("refreshAfterIngest — cảnh báo", () => {
  it("làm cũ danh sách cảnh báo", () => {
    const qc = new QueryClient();
    qc.setQueryData(["kb", "warnings", "list", ""], []);
    refreshAfterIngest(qc);
    expect(qc.getQueryState(["kb", "warnings", "list", ""])?.isInvalidated).toBe(true);
  });
});
