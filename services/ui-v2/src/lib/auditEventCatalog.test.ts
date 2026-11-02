/**
 * Hợp đồng nhật ký ↔ backend (#1675): MỌI loại sự kiện mà mã nguồn BE ghi vào `audit_events` phải có nhãn
 * riêng (hoặc rơi về nhãn nhóm theo tiền tố, có cảnh báo) — không còn "Sự kiện khác" cho cả trang.
 *
 * Danh sách loại sự kiện ĐỌC từ mã nguồn `services/**\/*.py` (không gõ tay), bằng các mẫu ghi nhật ký thật của repo:
 *  1. kwarg literal `event_type="x.y"` / `event="x.y"` (`store.audit`, `_audit`, `audit(...)`);
 *  2. hằng có tên chứa AUDIT/EVENT gán chuỗi `"x.y"`, và dict `AUDIT_EVENTS = {…}`;
 *  3. `_audit(conn, "x.y", …)` (đối số vị trí);
 *  4. `INSERT INTO audit_events … 'x.y'` (SQL trực tiếp);
 *  5. f-string `event_type=f"prefix.{status}"` → chỉ lấy TIỀN TỐ: mỗi tiền tố phải có nhãn nhóm.
 * Loại ghi bằng cách khác (vd. tuple lặp) không bị bắt — nhưng nhãn thêm tay vẫn hợp lệ.
 */
import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { afterEach, describe, expect, it, vi } from "vitest";
import {
  KNOWN_EVENT_TYPES, auditEventLabel, hasOwnEventLabel, sortedEventLabels, unlabeledAuditEventTypes,
} from "@/lib/auditApi";
import { CATALOG_EVENT_META } from "@/lib/auditEventCatalog";

const REPO = join(process.cwd(), "..", "..");
const SKIP_DIRS = new Set(["tests", "migrations", "eval", "node_modules", "__pycache__", "ui-v2", "bff", "edge-gateway"]);
const TYPE = "[a-z][a-z0-9_]*(?:\\.[a-z0-9_]+)+";

function pyFiles(dir: string, out: string[] = []): string[] {
  for (const e of readdirSync(dir, { withFileTypes: true })) {
    if (e.isDirectory()) {
      if (!SKIP_DIRS.has(e.name)) pyFiles(join(dir, e.name), out);
    } else if (e.name.endsWith(".py")) out.push(join(dir, e.name));
  }
  return out;
}

function backendEventTypes(): { exact: Set<string>; prefixes: Set<string> } {
  const exact = new Set<string>();
  const prefixes = new Set<string>();
  const literal = new RegExp(`\\b(?:event_type|event)\\s*=\\s*"(${TYPE})"`, "g");
  const fstring = /\bevent_type\s*=\s*f"([a-z][a-z0-9_.]*\.)\{/g;
  const constant = new RegExp(`^\\s*([A-Z][A-Z0-9_]*)\\s*(?::[^=\\n]+)?=\\s*"(${TYPE})"\\s*(?:#.*)?$`, "gm");
  const dict = /^\s*([A-Z][A-Z0-9_]*)\s*(?::[^=\n]+)?=\s*\{([^}]*)\}/gm;
  const positional = new RegExp(`\\b_audit\\(\\s*\\w+\\s*,\\s*"(${TYPE})"`, "g");
  const sql = new RegExp(`INSERT INTO audit_events[\\s\\S]{0,400}?'(${TYPE})'`, "g");
  const dotted = new RegExp(`"(${TYPE})"`, "g");
  for (const file of pyFiles(join(REPO, "services"))) {
    const src = readFileSync(file, "utf8");
    for (const m of src.matchAll(literal)) exact.add(m[1]!);
    for (const m of src.matchAll(fstring)) prefixes.add(m[1]!);
    for (const m of src.matchAll(constant)) if (/AUDIT|EVENT/.test(m[1]!)) exact.add(m[2]!);
    for (const m of src.matchAll(dict)) if (/AUDIT|EVENT/.test(m[1]!)) for (const d of m[2]!.matchAll(dotted)) exact.add(d[1]!);
    for (const m of src.matchAll(positional)) exact.add(m[1]!);
    for (const m of src.matchAll(sql)) exact.add(m[1]!);
  }
  return { exact, prefixes };
}

afterEach(() => vi.restoreAllMocks());

describe("nhãn loại sự kiện nhật ký ↔ mã nguồn backend (#1675)", () => {
  const { exact, prefixes } = backendEventTypes();

  it("đọc được danh sách loại sự kiện từ BE (chống mẫu bắt hỏng âm thầm)", () => {
    expect(exact.size).toBeGreaterThanOrEqual(190);
    for (const known of ["admin.rbac.set", "device.enrolled", "skill.published", "workflow.published", "recording.started"]) {
      expect(exact.has(known), known).toBe(true);
    }
    expect(prefixes.has("run.")).toBe(true);
  });

  it("MỌI loại sự kiện BE ghi đều có nhãn riêng (thiếu ⇒ thêm vào auditEventCatalog.ts)", () => {
    const missing = [...exact].filter((type) => !hasOwnEventLabel(type)).sort();
    expect(missing).toEqual([]);
  });

  it("mọi tiền tố f-string của BE (vd. `run.{status}`) có nhãn nhóm, không rơi về 'Sự kiện khác'", () => {
    vi.spyOn(console, "warn").mockImplementation(() => undefined);
    for (const prefix of prefixes) {
      expect(auditEventLabel(`${prefix}brand_new_status`), prefix).not.toBe("Sự kiện khác");
    }
  });

  it("nhãn là chữ người đọc: khác mã máy, không còn dạng snake_case/dấu chấm", () => {
    for (const type of exact) {
      const label = auditEventLabel(type);
      expect(label, type).not.toBe(type);
      expect(label, type).not.toMatch(/^[a-z0-9_.]+$/);
    }
  });

  it("loại do danh mục thêm có nhãn duy nhất (bộ lọc không có hai lựa chọn trùng chữ)", () => {
    const labels = Object.keys(CATALOG_EVENT_META).map(auditEventLabel);
    expect(new Set(labels).size).toBe(labels.length);
    expect(Object.keys(CATALOG_EVENT_META).every((k) => KNOWN_EVENT_TYPES.includes(k))).toBe(true);
  });

  it("loại MỚI chưa có nhãn riêng: hiện nhãn nhóm theo tiền tố + cảnh báo một lần; tiền tố lạ ⇒ câu trung tính", () => {
    const warn = vi.spyOn(console, "warn").mockImplementation(() => undefined);
    expect(auditEventLabel("device.brand_new_thing")).toBe("Thiết bị: sự kiện khác");
    expect(auditEventLabel("device.brand_new_thing")).toBe("Thiết bị: sự kiện khác");
    expect(warn).toHaveBeenCalledTimes(1);
    expect(unlabeledAuditEventTypes()).toContain("device.brand_new_thing");
    expect(auditEventLabel("ai.narrative.run_summary")).toBe("Tóm tắt do AI viết");
    expect(auditEventLabel("zzz.brand_new")).toBe("Sự kiện khác");
  });

  it("bộ lọc 'Loại sự kiện' liệt kê cả nhãn nhóm, mỗi nhãn một lần", () => {
    const labels = sortedEventLabels();
    expect(new Set(labels).size).toBe(labels.length);
    expect(labels).toContain("Thiết bị: sự kiện khác");
    expect(labels).toContain("Tạo phòng ban");
  });
});
