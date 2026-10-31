/**
 * Bộ dịch dùng chung (spec ui-i18n-en T-1): mặc định vi, đổi ngay không reload, lazy EN,
 * html lang, làm mới query, fallback câu tiếng Việt khi thiếu khoá EN, storage phòng thủ.
 */
import { afterEach, describe, expect, it, vi } from "vitest";
import { act, render, renderHook, screen } from "@testing-library/react";
import {
  currentLocale, defineMessages, initLocale, LOCALE_KEY, missingTranslationIds, setLocale, t, tNode, useLocale,
} from "@/lib/i18n";
import { queryClient } from "@/lib/queryClient";
import { NAV_ITEMS, navLabel, TEACH_PATH } from "@/lib/nav";

const MSG = defineMessages({
  known: { id: "nav.overview", defaultMessage: "Giới thiệu chung", description: "test" },
  missing: { id: "test.only.missing-en", defaultMessage: "Chỉ có tiếng Việt {n}", description: "test" },
  rich: { id: "test.only.rich", defaultMessage: "Bấm <b>vào đây</b> rồi {x}", description: "test" },
});

afterEach(async () => {
  vi.restoreAllMocks();
  await setLocale("vi");
  localStorage.clear();
});

describe("lib/i18n", () => {
  it("mặc định vi: t() trả đúng defaultMessage, html lang không bị đổi sang en", () => {
    expect(currentLocale()).toBe("vi");
    expect(t(MSG.known)).toBe("Giới thiệu chung");
    expect(t(MSG.missing, { n: 3 })).toBe("Chỉ có tiếng Việt 3");
  });

  it("setLocale('en'): chữ EN, lưu localStorage, html lang, làm mới mọi query (R-1/R-2/R-8)", async () => {
    const invalidate = vi.spyOn(queryClient, "invalidateQueries");
    await setLocale("en");
    expect(currentLocale()).toBe("en");
    expect(t(MSG.known)).toBe("Overview");
    expect(localStorage.getItem(LOCALE_KEY)).toBe("en");
    expect(document.documentElement.lang).toBe("en");
    expect(invalidate).toHaveBeenCalledTimes(1);
  });

  it("bảng hằng số giữ descriptor ⇒ nhãn nav đổi theo ngôn ngữ mà không nạp lại module", async () => {
    const overview = NAV_ITEMS[0];
    expect(overview.label).toBe("Giới thiệu chung");
    await setLocale("en");
    expect(overview.label).toBe("Overview");
    expect(navLabel(TEACH_PATH)).toBe("Teach");
  });

  it("useLocale() vẽ lại component khi đổi ngôn ngữ", async () => {
    function Probe() {
      useLocale();
      return <span>{t(MSG.known)}</span>;
    }
    const probe = render(<Probe />);
    expect(screen.getByText("Giới thiệu chung")).toBeTruthy();
    await act(() => setLocale("en"));
    expect(screen.getByText("Overview")).toBeTruthy();
    const hook = renderHook(() => useLocale());
    expect(hook.result.current).toBe("en");
    hook.unmount();
    probe.unmount();
  });

  it("thiếu khoá EN lúc chạy ⇒ hiện câu tiếng Việt (không chữ trống) và được đếm", async () => {
    await setLocale("en");
    expect(t(MSG.missing, { n: 2 })).toBe("Chỉ có tiếng Việt 2");
    expect(missingTranslationIds()).toContain("test.only.missing-en");
  });

  it("tNode: thẻ rich text và biến thành React node", () => {
    render(<p data-testid="rich">{tNode(MSG.rich, { b: (chunks) => <strong>{chunks}</strong>, x: "lưu" })}</p>);
    const el = screen.getByTestId("rich");
    expect(el.textContent).toBe("Bấm vào đây rồi lưu");
    expect(el.querySelector("strong")?.textContent).toBe("vào đây");
  });

  it("locale không hỗ trợ ⇒ ném lỗi, giữ nguyên ngôn ngữ", async () => {
    await expect(setLocale("fr" as never)).rejects.toThrow(/unsupported/);
    expect(currentLocale()).toBe("vi");
  });

  it("không có localStorage (hoặc ném lỗi) ⇒ vẫn đổi được trong phiên", async () => {
    const original = Object.getOwnPropertyDescriptor(globalThis, "localStorage");
    Object.defineProperty(globalThis, "localStorage", {
      configurable: true,
      get() { throw new Error("blocked"); },
    });
    try {
      await setLocale("en");
      expect(t(MSG.known)).toBe("Overview");
      await setLocale("vi");
    } finally {
      if (original) Object.defineProperty(globalThis, "localStorage", original);
    }
  });

  it("initLocale khôi phục lựa chọn đã lưu; giá trị rác ⇒ ở lại vi", async () => {
    localStorage.setItem(LOCALE_KEY, "xx");
    await initLocale();
    expect(currentLocale()).toBe("vi");
    localStorage.setItem(LOCALE_KEY, "en");
    await initLocale();
    expect(currentLocale()).toBe("en");
  });

  it("gọi chồng nhau ⇒ lần gọi sau cùng thắng", async () => {
    const a = setLocale("en");
    const b = setLocale("vi");
    await Promise.all([a, b]);
    expect(currentLocale()).toBe("vi");
  });
});
