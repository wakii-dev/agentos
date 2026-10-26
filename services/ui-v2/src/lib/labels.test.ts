/**
 * Nhãn trạng thái ca làm phải phủ ĐỦ vốn từ của hợp đồng.
 *
 * Vốn từ đọc từ client SINH RA (`contracts/generated/ts/openapi.ts` →
 * `RunStatus`), không chép lại ở đây: một danh sách chép tay trong test là bản
 * sao thứ hai, và nó sẽ lệch cùng lúc với bản đầu. Đó đúng là lỗi file này tồn
 * tại để chặn — backend mở `runs.status` thêm `awaiting_login` (v3-teach-byot
 * O-5: ca làm đỗ chờ chính người nó chạy hộ đăng nhập), Portal không học theo,
 * nên Badge hiện nguyên chuỗi máy `awaiting_login` cho người dùng cuối và ca làm
 * đỗ không nằm trong tab "Đang chờ".
 */
import { readFileSync } from "node:fs";
import { join } from "node:path";

import { describe, expect, it } from "vitest";

import {
  PARKED_RUN_STATUSES,
  WAITING_RUN_STATUSES,
  isWaitingRunStatus,
  runStatusLabel,
} from "@/lib/labels";

/** `RunStatus` của hợp đồng, lấy từ client TS sinh ra bởi `make contracts-gen`. */
function contractRunStatuses(): string[] {
  // `process.cwd()` là services/ui-v2 khi chạy `npm test` (khuôn authToken.test.ts).
  const generated = join(process.cwd(), "..", "..", "contracts/generated/ts/openapi.ts");
  const text = readFileSync(generated, "utf8");
  const union = /RunStatus:\s*([\s\S]*?);/.exec(text)?.[1];
  if (!union) throw new Error(`không tìm thấy RunStatus trong ${generated}`);
  const values = [...union.matchAll(/"([a-z_]+)"/g)].map((m) => m[1]!);
  // Cổng quét 0 giá trị thì luôn xanh — tệ hơn là không có cổng.
  expect(values.length).toBeGreaterThan(4);
  return values;
}

describe("runStatusLabel ↔ vốn từ hợp đồng", () => {
  it("mọi trạng thái hợp đồng khai đều có nhãn tiếng Việt, không lọt chuỗi máy", () => {
    const missing = contractRunStatuses().filter((status) => {
      const label = runStatusLabel(status);
      // Nhánh fallback trả về chính `status` làm text ⇒ chưa có nhãn.
      return label.text === status;
    });

    expect(missing).toEqual([]);
  });

  it("awaiting_login có nhãn riêng + token màu cảnh báo (đỗ, chưa xong)", () => {
    const label = runStatusLabel("awaiting_login");
    expect(label.text).toBe("Chờ đăng nhập");
    expect(label.cls).toContain("status-warn");
  });

  it("partially_failed (cowork-sheet-row-enrich R-9) ⇒ 'Xong một phần', màu cảnh báo", () => {
    const label = runStatusLabel("partially_failed");
    expect(label.text).toBe("Xong một phần");
    expect(label.cls).toContain("status-warn");
    expect(contractRunStatuses()).toContain("partially_failed");
  });

  it("thiếu trạng thái ⇒ '—', trạng thái lạ ⇒ hiện nguyên văn (không nổ)", () => {
    expect(runStatusLabel(null).text).toBe("—");
    expect(runStatusLabel(undefined).text).toBe("—");
    expect(runStatusLabel("tu_dung_nghi_ra").text).toBe("tu_dung_nghi_ra");
  });
});

describe("tập trạng thái ĐỖ chờ người", () => {
  it("awaiting_login là trạng thái đỗ, nằm trong vốn từ hợp đồng", () => {
    expect(PARKED_RUN_STATUSES).toContain("awaiting_login");
    expect(contractRunStatuses()).toContain("awaiting_login");
  });

  it("tab 'Đang chờ' bao gồm cả chờ duyệt và chờ đăng nhập", () => {
    for (const status of PARKED_RUN_STATUSES) {
      expect(isWaitingRunStatus(status), status).toBe(true);
      expect(WAITING_RUN_STATUSES, status).toContain(status);
    }
    expect(isWaitingRunStatus("pending")).toBe(true);
    expect(isWaitingRunStatus("queued")).toBe(true);
  });

  it("trạng thái đã kết thúc KHÔNG phải đang chờ", () => {
    for (const status of ["running", "succeeded", "partially_failed", "failed", "cancelled", "degraded"]) {
      expect(isWaitingRunStatus(status), status).toBe(false);
    }
    expect(isWaitingRunStatus(null)).toBe(false);
  });
});
