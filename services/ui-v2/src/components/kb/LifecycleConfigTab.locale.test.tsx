import { afterEach, describe, expect, it, vi } from "vitest";
import { render, screen, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { CONFIG_SECTIONS, LifecycleConfigTab } from "@/components/kb/LifecycleConfigTab";
import { setLocale } from "@/lib/i18n";

// Panel thật gọi API ⇒ thay bằng vỏ rỗng; thứ cần đo ở đây là NHÃN sub-tab theo ngôn ngữ (#1670).
vi.mock("@/components/kb/ApprovalStagesTab", () => ({ ApprovalStagesTab: () => null }));
vi.mock("@/components/kb/CancelReasonSection", () => ({ CancelReasonSection: () => null }));
vi.mock("@/components/kb/CategoriesTab", () => ({ CategoriesTab: () => null }));
vi.mock("@/components/kb/LifecycleSettingSection", () => ({ LifecycleSettingSection: () => null }));
vi.mock("@/components/kb/ScopesTab", () => ({ ScopesTab: () => null }));
vi.mock("@/components/kb/ThresholdSection", () => ({ ThresholdSection: () => null }));

afterEach(async () => {
  await setLocale("vi");
  localStorage.clear();
});

const tabNames = () =>
  within(screen.getByRole("tablist")).getAllByRole("tab").map((el) => el.textContent);

describe("LifecycleConfigTab — nhãn sub-tab đổi theo ngôn ngữ SAU khi nạp module (#1670)", () => {
  it("đổi sang EN ⇒ cả 6 sub-tab hiện tiếng Anh (không kẹt tiếng Việt lúc nạp module)", async () => {
    await setLocale("en");
    render(
      <QueryClientProvider client={new QueryClient()}>
        <LifecycleConfigTab />
      </QueryClientProvider>,
    );
    expect(tabNames()).toEqual([
      "Categories", "Scopes", "Review chain", "Cancellation reason codes",
      "AI alert thresholds", "SLA & job schedule",
    ]);
  });

  it("nhãn của CONFIG_SECTIONS đọc lúc dùng, không chốt lúc nạp", async () => {
    await setLocale("en");
    const en = CONFIG_SECTIONS.map((c) => c.label);
    await setLocale("vi");
    const vi_ = CONFIG_SECTIONS.map((c) => c.label);
    expect(en[0]).toBe("Categories");
    expect(vi_[0]).toBe("Danh mục");
  });
});
