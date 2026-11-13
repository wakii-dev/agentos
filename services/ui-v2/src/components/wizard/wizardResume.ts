/**
 * Mở lại biểu mẫu dự phòng (wizard) — phần KHÔNG phải state.
 *
 * Suy "bước đang dở" và đọc `v2_setup` đã chuyển vào state container duy nhất
 * (`components/teach/teachReducer`: `resumedStep` + `hydratedBuild`) theo R-5 /
 * INV-1 §3.4: bước đang dở và cách tính đã lưu là **state của phiên**, nên chúng
 * phải có một writer duy nhất thay vì một hàm đọc `Record<string, unknown>` rời rồi
 * đổ vào `useState` của component. Kiểu của `v2_setup` nay là `TeachV2Setup` trên
 * `TeachDraft` (`lib/teachApi`) — khai ở nơi khai hợp đồng bản nháp.
 *
 * Còn lại ở đây đúng hai thứ KHÔNG phải state:
 *  • `STEP_PHASE` — bảng bước → `phase` durable (reducer lấy nghịch đảo từ CHÍNH
 *    bảng này, nên chỉ có một bảng trong repo);
 *  • `sampleSlotSelection` — suy slot nguồn/kết quả từ response intake, thuần đọc.
 */

/** Bước biểu mẫu → `phase` mà backend ghi vào phiên (`_ALLOWED_PHASES`). */
export const STEP_PHASE = {
  2: "propose",
  3: "orchestrate",
  4: "trial",
  5: "activate",
} as const;

/** Durable intake sample slots replace ephemeral browser File objects on resume. */
export function sampleSlotSelection(intakeResponse: Record<string, unknown> | undefined): {
  inputSlots: string[]; expectedSlot: string;
} {
  const data = (intakeResponse?.data ?? intakeResponse) as Record<string, unknown> | undefined;
  const samples = (data?.sample_columns ?? {}) as Record<string, unknown>;
  const keys = Object.keys(samples);
  return {
    inputSlots: keys.filter((key) => key !== "expected"),
    expectedSlot: keys.includes("expected") ? "expected" : "",
  };
}
