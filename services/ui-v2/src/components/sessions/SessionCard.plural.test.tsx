import { afterEach, describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import { setLocale } from "@/lib/i18n";
import type { SessionItem } from "@/lib/types";
import { SessionCard } from "./SessionCard";

// Số ít/số nhiều của hạn phiên và số quy trình dùng phiên (#1660): EN phải nói "1 day left" / "1 workflow".
function renderCard(over: Partial<SessionItem>) {
  const noop = vi.fn();
  return render(
    <SessionCard
      session={{ session_id: "s1", name: "Phiên thử", status: "active", ...over }}
      catalog={[]} probeOutcome={null} isProbing={false} isRelogging={false}
      onRename={noop} onTransfer={noop} onRevoke={noop} onProbe={noop} onReLogin={noop}
    />,
  );
}

afterEach(async () => {
  await setLocale("vi");
});

describe("SessionCard — ICU plural", () => {
  it.each([
    [1, "1 day left", "Used by 1 workflow"],
    [2, "2 days left", "Used by 2 workflows"],
  ])("EN, %i ⇒ số ít/số nhiều đúng ngữ pháp", async (n, left, used) => {
    await setLocale("en");
    renderCard({ expires_in_days: n, bound_workflow_count: n });
    expect(screen.getByText(left)).toBeTruthy();
    expect(screen.getByText(used)).toBeTruthy();
  });

  it("VI giữ nguyên câu (tiếng Việt không chia số ít/nhiều)", () => {
    renderCard({ expires_in_days: 1, bound_workflow_count: 1 });
    expect(screen.getByText("Còn 1 ngày")).toBeTruthy();
    expect(screen.getByText("1 quy trình dùng")).toBeTruthy();
  });
});
