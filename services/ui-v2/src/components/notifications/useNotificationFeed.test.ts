/** Cập nhật cache lạc quan khi đánh dấu đã đọc (spec portal-notifications R-4). */
import { describe, expect, it } from "vitest";
import { markFeedRead } from "@/components/notifications/useNotificationFeed";
import type { NotificationFeed, NotificationItem } from "@/lib/notificationsApi";

const base = (key: string, read = false): NotificationItem => ({
  key, kind: "approval_new", severity: "warn", toast: true, title_key: "x", params: {},
  href: "/approvals", created_at: "2026-11-17T08:00:00Z", read,
});
const FEED: NotificationFeed = { items: [base("a"), base("b"), base("c", true)], unread: 2, cursor: "c", in_app: true };

describe("markFeedRead", () => {
  it("theo khoá: chỉ đổi mục chưa đọc có trong danh sách, giảm unread đúng số đã đổi", () => {
    const next = markFeedRead(FEED, { keys: ["a", "c", "zzz"] });
    expect(next.items.map((i) => i.read)).toEqual([true, false, true]);
    expect(next.unread).toBe(1);
    expect(FEED.items[0].read).toBe(false); // không sửa bản cũ (để rollback)
  });

  it("tất cả: mọi mục đã đọc, unread = 0", () => {
    const next = markFeedRead(FEED, { all: true });
    expect(next.items.every((i) => i.read)).toBe(true);
    expect(next.unread).toBe(0);
  });
});
