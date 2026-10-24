/**
 * "Định tuyến ý định" trên `/admin/settings` (TD-1964 / capability registry R2b) qua ingress
 * thật, user admin của realm. Lane `intent_settings` (`scripts/e2e-local.sh`).
 *
 * Lưu `intent.effectful_margin` cho một chuỗi qua giao diện ⇒ thấy "Đã lưu", giá trị + nguồn
 * "Đã lưu trên Portal" sau khi tải lại, và đúng MỘT dòng kiểm toán `admin.intent_setting.set`
 * (actor, key, before → after). Đảo được: cuối test trả cấu hình về trạng thái trước
 * (`value: null` nếu trước đó chưa đặt riêng ⇒ quay về mặc định của hệ thống).
 */
import { expect, test } from "@playwright/test";
import { AUTH_STATE } from "./helpers/kb";
import { apiCall } from "./helpers/api";

test.use({ storageState: AUTH_STATE.admin });

const KEY = "intent.effectful_margin";
const LABEL = "Khoảng cách tối thiểu để tự chạy quy trình thay vì hỏi lại";

interface Setting { key: string; value: number | string; source: string }
interface AuditItem { id: number; event_type: string; actor: string; payload?: unknown; payload_json?: unknown }

function payloadOf(item: AuditItem): Record<string, unknown> {
  const raw = item.payload ?? item.payload_json;
  return (typeof raw === "string" ? JSON.parse(raw) : raw ?? {}) as Record<string, unknown>;
}

test("lưu effectful_margin ⇒ có hiệu lực, nguồn Portal, ghi đúng một dòng kiểm toán", async ({ page }) => {
  await page.goto("/admin/settings");
  const section = page.getByRole("region", { name: "Định tuyến ý định" });
  await expect(section.getByRole("heading", { name: "Định tuyến ý định" })).toBeVisible();
  await expect(section.getByRole("spinbutton", { name: LABEL })).toBeVisible(); // tenants + settings loaded
  const tenant = await section.getByLabel("Chuỗi (tenant)").inputValue();
  expect(tenant).not.toBe("");

  const before = await apiCall<{ settings: Setting[] }>(page, `/admin/intent-settings?tenant_id=${tenant}`);
  expect(before.status).toBe(200);
  const original = before.body!.settings.find((s) => s.key === KEY)!;
  const target = Number(original.value) === 0.17 ? 0.18 : 0.17;

  const seen = await apiCall<{ items: AuditItem[] }>(page, "/audit?page_size=1");
  const lastId = Math.max(0, ...(seen.body?.items ?? []).map((i) => Number(i.id)));

  const input = section.getByRole("spinbutton", { name: LABEL });
  await input.fill(String(target));
  await section.getByRole("button", { name: `Lưu ${LABEL}` }).click();
  await expect(section.getByText(`Đã lưu “${LABEL}” cho chuỗi ${tenant}.`)).toBeVisible();

  await page.reload();
  const again = page.getByRole("region", { name: "Định tuyến ý định" });
  await expect(again.getByRole("spinbutton", { name: LABEL })).toHaveValue(String(target));
  const row = again.getByRole("row").filter({ hasText: LABEL });
  await expect(row.getByText("Đã lưu trên Portal")).toBeVisible();

  const audit = await apiCall<{ items: AuditItem[] }>(page, "/audit?page_size=50");
  expect(audit.status).toBe(200);
  const mine = audit.body!.items.filter((i) => Number(i.id) > lastId && i.event_type === "admin.intent_setting.set")
    .map(payloadOf).filter((p) => p.key === KEY && p.tenant_id === tenant && Number(p.after) === target);
  expect(mine.length, JSON.stringify(mine)).toBe(1);
  expect(Number(mine[0].before)).toBe(Number(original.value));
  expect(mine[0].after_source).toBe("db");

  // Đảo lại: chưa đặt riêng trước đó ⇒ bỏ giá trị riêng (về mặc định), có thì đặt lại số cũ.
  const restore = await apiCall(page, "/admin/intent-settings", {
    method: "PUT",
    body: { tenant_id: tenant, key: KEY, value: original.source === "db" ? original.value : null },
  });
  expect(restore.status, restore.text).toBe(200);
});
