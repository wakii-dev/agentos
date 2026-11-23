/** Test ô "Giao diện" (spec portal-shell-layout R-1, OQ-8): là <select>, 3 lựa chọn, ghi khoá + data-theme. */
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import { ThemeSetting } from "@/components/settings/ThemeSetting";
import { setThemeMode, THEME_KEY } from "@/lib/theme";

/** jsdom ở repo này không có `localStorage` ⇒ gắn bản trong RAM. */
function installMemoryLocalStorage(): void {
  const store = new Map<string, string>();
  const stub: Pick<Storage, "getItem" | "setItem" | "removeItem" | "clear"> = {
    getItem: (k: string) => store.get(k) ?? null,
    setItem: (k: string, v: string) => void store.set(k, String(v)),
    removeItem: (k: string) => void store.delete(k),
    clear: () => store.clear(),
  };
  Object.defineProperty(globalThis, "localStorage", { value: stub, configurable: true, writable: true });
}

beforeEach(() => {
  installMemoryLocalStorage();
  setThemeMode("system");
});

afterEach(() => {
  setThemeMode("system");
  delete document.documentElement.dataset.theme;
});

describe("ThemeSetting", () => {
  it("là <select> tên truy cập 'Giao diện' (từ <label>), đúng 3 lựa chọn, mặc định Theo hệ thống", () => {
    render(<ThemeSetting />);
    const select = screen.getByLabelText("Giao diện") as HTMLSelectElement;
    expect(select.tagName).toBe("SELECT");
    expect(Array.from(select.options).map((o) => [o.value, o.textContent])).toEqual([
      ["light", "Sáng"],
      ["dark", "Tối"],
      ["system", "Theo hệ thống"],
    ]);
    expect(select.value).toBe("system");
    expect(select.selectedOptions[0]?.textContent).toBe("Theo hệ thống");
  });

  it("chọn Tối ⇒ data-theme=dark và khoá được ghi; chọn Theo hệ thống ⇒ khoá bị xoá", () => {
    render(<ThemeSetting />);
    const select = screen.getByLabelText("Giao diện") as HTMLSelectElement;
    fireEvent.change(select, { target: { value: "dark" } });
    expect(document.documentElement.dataset.theme).toBe("dark");
    expect(localStorage.getItem(THEME_KEY)).toBe("dark");
    expect(select.value).toBe("dark");
    fireEvent.change(select, { target: { value: "system" } });
    expect(localStorage.getItem(THEME_KEY)).toBeNull();
    expect(select.value).toBe("system");
  });

  it("không dựng nhóm radio (OQ-8: dùng SelectInput)", () => {
    const { container } = render(<ThemeSetting />);
    expect(screen.queryAllByRole("radio")).toHaveLength(0);
    expect(screen.queryByRole("radiogroup")).toBeNull();
    expect(container.querySelector('[role="radio"],[role="radiogroup"],input[type="radio"]')).toBeNull();
  });
});
