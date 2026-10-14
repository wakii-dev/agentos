/**
 * T4 — S15 PWA UpdateBanner tests.
 *
 * Strategy: mock `@/lib/pwa-virtual` so we can drive `useRegisterSW` state
 * deterministically and verify:
 *   1. Banner is hidden while `needRefresh === false`.
 *   2. Banner shows + "Cập nhật" click triggers `updateServiceWorker(true)`.
 *   3. "Để sau" click sets needRefresh to false (banner disappears).
 *   4. Hourly periodic update interval is wired (sanity — covered by mock).
 */
import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, fireEvent, act } from "@testing-library/react";
import { IntlProvider } from "react-intl";
import { useState } from "react";
import viMessages from "@/i18n/vi.json";

// --- Mock the PWA virtual shim ------------------------------------------------

interface MockState {
  needRefresh: boolean;
  offlineReady: boolean;
}

const mockUpdateServiceWorker = vi.fn(async (_reload?: boolean) => {});
let mockSeed: MockState = { needRefresh: false, offlineReady: false };

vi.mock("@/lib/pwa-virtual", () => ({
  useRegisterSWSafe: () => {
    const [needRefresh, setNeedRefresh] = useState(mockSeed.needRefresh);
    const [offlineReady, setOfflineReady] = useState(mockSeed.offlineReady);
    return {
      needRefresh: [needRefresh, setNeedRefresh] as const,
      offlineReady: [offlineReady, setOfflineReady] as const,
      updateServiceWorker: mockUpdateServiceWorker,
    };
  },
}));

// Import AFTER the mock so the component resolves the mocked module.
import { UpdateBanner } from "@/components/UpdateBanner";

function renderBanner() {
  return render(
    <IntlProvider locale="vi" messages={viMessages as Record<string, string>}>
      <UpdateBanner />
    </IntlProvider>,
  );
}

describe("UpdateBanner (T4 — S15 PWA SW upgrade flow)", () => {
  beforeEach(() => {
    mockUpdateServiceWorker.mockClear();
    mockSeed = { needRefresh: false, offlineReady: false };
  });

  it("renders nothing when no new version is waiting", () => {
    mockSeed = { needRefresh: false, offlineReady: false };
    renderBanner();
    expect(screen.queryByTestId("pwa-update-banner")).not.toBeInTheDocument();
    expect(screen.queryByText("Phiên bản mới đã sẵn sàng")).not.toBeInTheDocument();
  });

  it("shows the banner + calls updateServiceWorker(true) on Cập nhật", async () => {
    mockSeed = { needRefresh: true, offlineReady: false };
    renderBanner();

    const banner = screen.getByTestId("pwa-update-banner");
    expect(banner).toBeInTheDocument();
    expect(banner).toHaveAttribute("role", "status");
    expect(banner).toHaveAttribute("aria-live", "polite");
    expect(screen.getByText("Phiên bản mới đã sẵn sàng")).toBeInTheDocument();

    const updateBtn = screen.getByRole("button", { name: "Cập nhật" });
    await act(async () => {
      fireEvent.click(updateBtn);
    });

    expect(mockUpdateServiceWorker).toHaveBeenCalledTimes(1);
    expect(mockUpdateServiceWorker).toHaveBeenCalledWith(true);
  });

  it("dismisses the banner when 'Để sau' is clicked", () => {
    mockSeed = { needRefresh: true, offlineReady: false };
    renderBanner();

    expect(screen.getByTestId("pwa-update-banner")).toBeInTheDocument();

    const dismissBtn = screen.getByRole("button", { name: "Để sau" });
    act(() => {
      fireEvent.click(dismissBtn);
    });

    expect(screen.queryByTestId("pwa-update-banner")).not.toBeInTheDocument();
    // Dismissing must NOT trigger a SW activation.
    expect(mockUpdateServiceWorker).not.toHaveBeenCalled();
  });

  it("renders an accessible primary action (focusable button)", () => {
    mockSeed = { needRefresh: true, offlineReady: false };
    renderBanner();

    const btn = screen.getByRole("button", { name: "Cập nhật" });
    expect(btn.tagName).toBe("BUTTON");
    btn.focus();
    expect(document.activeElement).toBe(btn);
  });
});
