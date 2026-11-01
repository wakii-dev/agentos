import { describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import type { SessionItem } from "@/lib/types";
import { SessionCard } from "./SessionCard";
import { sessionTitle } from "./sessionsModel";

// Phiên do hệ thống tạo không có `name` (#1709): thẻ phải phân biệt được, không phải mọi thẻ đều là "api".
const base: SessionItem = { session_id: "s1", status: "expired", source_system: "api" };

function card(over: Partial<SessionItem>) {
  const noop = vi.fn();
  return render(
    <SessionCard
      session={{ ...base, ...over }} catalog={[]} probeOutcome={null} isProbing={false} isRelogging={false}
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
