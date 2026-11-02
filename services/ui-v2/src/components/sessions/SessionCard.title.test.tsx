import { describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import type { SessionItem } from "@/lib/types";
import { SessionCard } from "./SessionCard";
import { sessionTitle, sessionTitleCodes } from "./sessionsModel";

// Phiên do hệ thống tạo không có `name` (#1709): thẻ phải phân biệt được, không phải mọi thẻ đều là "api".
const base: SessionItem = { session_id: "s1", status: "expired", source_system: "api" };

function card(over: Partial<SessionItem>, titleCode?: string) {
  const noop = vi.fn();
  return render(
    <SessionCard
      session={{ ...base, ...over }} catalog={[]} probeOutcome={null} isProbing={false} isRelogging={false} titleCode={titleCode}
      onRename={noop} onTransfer={noop} onRevoke={noop} onProbe={noop} onReLogin={noop}
    />,
  );
}

describe("sessionTitle (#1709)", () => {
  it("có name ⇒ dùng nguyên", () => {
    expect(sessionTitle({ ...base, name: "Cổng thuế của tôi" }, "api")).toBe("Cổng thuế của tôi");
  });

  it("không name ⇒ cổng · chủ phiên · thời điểm tạo; hai phiên cùng cổng ra hai tên khác nhau", () => {
    const a = sessionTitle({ ...base, actor: "finance.lead", created_at: "2026-10-31 08:00" }, "Cổng thuế");
    const b = sessionTitle({ ...base, actor: "finance.lead", created_at: "2026-10-31 18:31" }, "Cổng thuế");
    expect(a).toContain("Cổng thuế · finance.lead · ");
    expect(a).toContain("31/10/2026");
    expect(a).not.toBe(b);
  });

  it("khoá máy (api_cred:/social_token:) ⇒ 'Khoá truy cập tự động', không in mã nội bộ", () => {
    const title = sessionTitle({ ...base, key: "api_cred:fptshop:mcp_user.run_x:access_token:principal", actor: "finance.lead", created_at: "2026-10-31 18:31" }, "api");
    expect(title).toMatch(/^Khoá truy cập tự động · finance\.lead · /);
    expect(title).not.toMatch(/api_cred|mcp_user/);
    expect(sessionTitle({ ...base, key: "social_token:t:fb:p" }, "fb")).toBe("Khoá truy cập tự động");
  });

  it("thiếu mọi thứ ⇒ lùi về session_id (không trống)", () => {
    expect(sessionTitle({ session_id: "sess_9" }, "—")).toBe("sess_9");
  });
});

describe("SessionCard — tiêu đề phiên không tên (#1709)", () => {
  it("hai thẻ cùng cổng 'api' chỉ khác giờ ⇒ hai tiêu đề khác nhau", () => {
    const { unmount } = card({ actor: "finance.lead", created_at: "2026-10-31 08:00" });
    const first = screen.getByRole("heading", { level: 2 }).textContent;
    unmount();
    card({ actor: "finance.lead", created_at: "2026-10-31 18:31" });
    expect(screen.getByRole("heading", { level: 2 }).textContent).not.toBe(first);
    expect(first).not.toBe("api");
  });
});

describe("sessionTitleCodes (#1750)", () => {
  const mk = (id: string, over: Partial<SessionItem> = {}): SessionItem => ({
    ...base, session_id: id, key: "api_cred:t:mcp_user.run_x:access_token:principal",
    actor: "datnm11", created_at: "2026-11-02 14:17", ...over,
  });

  it("thẻ trùng tiêu đề nhận đuôi khác nhau; thẻ duy nhất không có đuôi", () => {
    const list = [mk("sess_aaaa1111"), mk("sess_bbbb2222"), mk("sess_cccc3333", { created_at: "2026-11-02 15:00" })];
    const codes = sessionTitleCodes(list, []);
    expect(codes.get("sess_aaaa1111")).toBe("1111");
    expect(codes.get("sess_bbbb2222")).toBe("2222");
    expect(codes.has("sess_cccc3333")).toBe(false);
    const titles = list.map((s) => sessionTitle(s, "api", codes.get(s.session_id)));
    expect(new Set(titles).size).toBe(3);
    expect(titles[0]).toMatch(/^Khoá truy cập tự động · datnm11 · .* · mã …1111$/);
  });

  it("đuôi kéo dài khi 4 ký tự cuối của phần riêng vẫn trùng", () => {
    const codes = sessionTitleCodes([mk("1aWXY"), mk("2aWXY"), mk("3zzzz")], []);
    expect(codes.get("1aWXY")).toBe("1aWXY");
    expect(codes.get("2aWXY")).toBe("2aWXY");
    expect(codes.get("3zzzz")).toBe("3zzzz");
  });

  // #1765: id khoá máy `api_cred:<hex>:access_token:principal` — hậu tố chung không được lộ ra thẻ.
  it("bỏ hậu tố kỹ thuật chung của nhóm: đuôi lấy từ phần riêng, không chứa access_token:principal (#1765)", () => {
    const ids = ["api_cred:9f3a1c:access_token:principal", "api_cred:77b21d:access_token:principal", "api_cred:00c4e1:access_token:principal"];
    const codes = sessionTitleCodes(ids.map((id) => mk(id)), []);
    expect([...codes.values()]).toEqual(["a1c", "21d", "4e1"].map((x) => expect.stringMatching(new RegExp(`${x}$`))));
    for (const code of codes.values()) {
      expect(code).not.toContain("access_token");
      expect(code).not.toContain("principal");
      expect(code.length).toBeLessThanOrEqual(6);
    }
    expect(new Set(codes.values()).size).toBe(3);
    const title = sessionTitle(mk(ids[0]), "api", codes.get(ids[0]));
    expect(title).not.toContain("access_token:principal");
  });

  it("thẻ có name trùng nhau cũng được phân biệt; không trùng ⇒ không đuôi", () => {
    expect(sessionTitleCodes([mk("s1", { name: "Cổng A" }), mk("s2", { name: "Cổng B" })], []).size).toBe(0);
    expect(sessionTitleCodes([mk("s_x1", { name: "Cổng A" }), mk("s_y2", { name: "Cổng A" })], []).size).toBe(2);
  });

  it("thẻ hiển thị đuôi trong tiêu đề", () => {
    card({ key: "api_cred:t:o:k", actor: "datnm11", created_at: "2026-11-02 14:17", session_id: "sess_zz99" }, "zz99");
    expect(screen.getByRole("heading", { level: 2 }).textContent).toContain("mã …zz99");
  });
});
