/**
 * INV-1 (rules §3.4; spec `teach-recorded-workflow-e2e` R-1): `teachReducer` là writer DUY
 * NHẤT của state phiên dạy — không có `useState` nào giữ state bản nháp trong
 * `components/teach/**`. Kiểm bằng grep trên mã nguồn (đúng như acceptance của R-1).
 *
 * `useState` chỉ được phép cho trạng thái GIAO DIỆN thuần (không bền, không ai khác cần):
 * mỗi chỗ được liệt kê đích danh dưới đây kèm biến của nó. Thêm một `useState` mới ⇒ test
 * đỏ ⇒ hoặc đưa state vào reducer, hoặc chứng minh nó chỉ là giao diện và thêm vào danh sách.
 */
import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";

const DIR = join(process.cwd(), "src", "components", "teach");

/** file → các biến `useState` được phép (trạng thái giao diện thuần). */
const UI_ONLY_STATE: Record<string, string[]> = {
  "TeachChatPanel.tsx": ["text"], // chữ đang gõ trong ô nhập
  "TeachFileDrop.tsx": ["openSlot"], // chip file mẫu đang mở bảng xem trước (spec ui-ux-polish-wave-2 R-A5)
  "TeachDropShell.tsx": ["dragging"], // đang kéo file ngang cột trái (spec ui-ux-polish-wave-2 R-A5)
  "TeachDeviceRecordBox.tsx": ["copied"], // phản hồi nút Copy
  "TeachRecordingDisclosure.tsx": ["open"], // mục gập đang mở
  "TeachDraftSteps.tsx": ["opened"], // bước đang mở của cột phải (hiển thị tạm, không phải dữ liệu bền — spec ui-ux-polish-wave-2 R-A1)
};

function sources(): string[] {
  return readdirSync(DIR).filter((name) => /\.(ts|tsx)$/.test(name) && !/\.test\.(ts|tsx)$/.test(name));
}

describe("INV-1 — không useState giữ state bản nháp trong components/teach", () => {
  it("mọi useState đều là trạng thái giao diện đã liệt kê", () => {
    const found: Record<string, string[]> = {};
    for (const name of sources()) {
      const text = readFileSync(join(DIR, name), "utf8");
      const vars = [...text.matchAll(/const \[(\w+), \w+\] = useState\b/g)].map((m) => m[1]);
      const calls = (text.match(/\buseState\s*[(<]/g) ?? []).length;
      expect(vars.length, `${name}: useState không theo dạng const [x, setX]`).toBe(calls);
      if (vars.length > 0) found[name] = vars;
    }
    expect(found).toEqual(UI_ONLY_STATE);
  });

  it("sự kiện sống đi vào reducer bằng dispatch, không bằng state cục bộ", () => {
    const hook = readFileSync(join(DIR, "useTeachEvents.ts"), "utf8");
    expect(hook).toContain('dispatch({ type: "LIVE_EVENT", event })');
    expect(hook).not.toMatch(/useState\b/);
  });
});
