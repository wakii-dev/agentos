/**
 * "Bảng tra cứu" trên `/admin/reference-tables` (factory S1e TD-1976) qua ingress thật, user
 * admin của realm. Lane `reference_tables` (`scripts/e2e-local.sh`). Cần một chuỗi đã cài gói có
 * bảng (vd W3 `ams_w3_conclusions` trên long_chau — `scripts/seed_worker_pack.py`).
 *
 * Sửa một ô qua giao diện ⇒ "Đã lưu … thành phiên bản x.y.(z+1)", bảng mở lại ở phiên bản mới,
 * đúng MỘT dòng kiểm toán `pack_table.version_created` (from → to), quy trình đang dùng bản cũ
 * hiện "Cần phát hành lại". Phiên bản không sửa tại chỗ được, nên cuối test lưu lại nội dung cũ
 * thành một phiên bản nữa (dữ liệu trở về như trước; lịch sử giữ cả hai bản).
 */
import { expect, test } from "@playwright/test";
import { AUTH_STATE } from "./helpers/kb";
import { apiCall } from "./helpers/api";

test.use({ storageState: AUTH_STATE.admin });

interface Summary { name: string; version: string; row_count: number }
interface View { name: string; version: string; columns: { name: string; type: string }[]; rows: Record<string, unknown>[] }
interface AuditItem { id: number; event_type: string; payload?: unknown; payload_json?: unknown }

function payloadOf(item: AuditItem): Record<string, unknown> {
  const raw = item.payload ?? item.payload_json;
  return (typeof raw === "string" ? JSON.parse(raw) : raw ?? {}) as Record<string, unknown>;
}

function bump(v: string): string {
  const [a, b, c] = v.split(".").map(Number);
  return `${a}.${b}.${c + 1}`;
}

test("sửa một ô ⇒ phiên bản mới, một dòng kiểm toán, quy trình cũ được đánh dấu", async ({ page }) => {
  await page.goto("/admin/reference-tables");
  const section = page.getByRole("region", { name: "Bảng tra cứu" });
  await expect(section.getByRole("heading", { name: "Bảng tra cứu" })).toBeVisible();
  const tenant = await section.getByLabel("Chuỗi (tenant)").inputValue();
  const list = await apiCall<{ tables: Summary[] }>(page, `/admin/pack-tables?tenant_id=${tenant}`);
  expect(list.status).toBe(200);
  test.skip(!list.body!.tables.length, `chuỗi ${tenant} chưa có bảng tra cứu — cài một gói có bảng trước`);
  const table = list.body!.tables[0];
  const before = (await apiCall<View>(page, `/admin/pack-tables/${table.name}?tenant_id=${tenant}`)).body!;
  const textCol = before.columns.find((c) => c.type === "string")!;

  const seen = await apiCall<{ items: AuditItem[] }>(page, "/audit?page_size=1");
  const lastId = Math.max(0, ...(seen.body?.items ?? []).map((i) => Number(i.id)));

  await section.getByRole("button", { name: `Mở bảng ${table.name}` }).click();
  const region = page.getByRole("region", { name: `Bảng ${table.name}` });
  const cell = region.getByLabel(`Dòng 1 — ${textCol.name}`);
  const original = await cell.inputValue();
  await cell.fill(`${original} (e2e)`);
  await region.getByRole("button", { name: "Lưu thành phiên bản mới" }).click();
  const next = bump(before.version);
  await expect(section.getByText(`Đã lưu bảng “${table.name}” thành phiên bản ${next}.`, { exact: false })).toBeVisible();
  await expect(region.getByRole("heading", { name: `${table.name} — phiên bản ${next}` })).toBeVisible();

  const audit = await apiCall<{ items: AuditItem[] }>(page, "/audit?page_size=50");
  const mine = audit.body!.items.filter((i) => Number(i.id) > lastId && i.event_type === "pack_table.version_created")
    .map(payloadOf).filter((p) => p.name === table.name);
  expect(mine.length, JSON.stringify(mine)).toBe(1);
  expect([mine[0].from_version, mine[0].to_version]).toEqual([before.version, next]);
  const after = (await apiCall<View & { bound_workflows: { stale: boolean }[] }>(
    page, `/admin/pack-tables/${table.name}?tenant_id=${tenant}`)).body!;
  if (after.bound_workflows.length) await expect(region.getByText("Cần phát hành lại").first()).toBeVisible();

  // Trả dữ liệu về như trước: một phiên bản nữa với đúng các dòng cũ.
  const restore = await apiCall(page, `/admin/pack-tables/${table.name}/versions`, {
    method: "POST", body: { tenant_id: tenant, base_version: next, rows: before.rows },
  });
  expect(restore.status, restore.text).toBe(200);
});

test("tìm mã, lọc dòng bật và lưu thêm dòng khi đang lọc", async ({ page }) => {
  const name = "fixture_reference_table";
  const tenant_id = "long_chau";
  const version = "1.0.0";
  const rows = [{ code: "00100", enabled: false }, { code: "00656", enabled: true }];
  const summary = { name, version, pack_id: "fixture", description: "", row_count: rows.length };
  const view = {
    ...summary, tenant_id, rows, content_hash: "fixture", bound_workflows: [],
    columns: [{ name: "code", type: "string" }, { name: "enabled", type: "boolean" }],
    versions: [{ version, content_hash: "fixture", installed_at: null }],
  };
  await page.route("**/bff/api/auth/me", (route) => route.fulfill({
    json: { username: "fixture.editor", tenant_id, capabilities: ["pack_tables.edit"] },
  }));
  await page.route("**/bff/api/admin/pack-tables", (route) => route.fulfill({
    json: { tenant_id, tables: [summary] },
  }));
  await page.route(`**/bff/api/admin/pack-tables/${name}?tenant_id=${tenant_id}`, (route) =>
    route.fulfill({ json: view }));
  await page.route(`**/bff/api/admin/pack-tables/${name}/versions`, (route) => {
    const edited = [...rows, { code: "00700", enabled: false }];
    expect(route.request().postDataJSON()).toEqual({ tenant_id, base_version: version, rows: edited });
    return route.fulfill({ json: { ...view, rows: edited, version: "1.0.1" } });
  });

  await page.goto("/settings");
  await page.getByRole("button", { name: "Bảng tra cứu", exact: true }).click();
  await page.getByRole("button", { name: `Mở bảng ${name}` }).click();
  const editor = page.getByRole("region", { name: `Bảng ${name}` });
  const search = editor.getByRole("searchbox");
  await search.fill("00656");
  await expect(editor.getByRole("textbox")).toHaveCount(1);
  await expect(editor.getByLabel("Dòng 2 — code")).toHaveValue("00656");
  await search.clear();
  await editor.getByLabel("Lọc theo enabled").selectOption("on");
  await expect(editor.getByLabel("Dòng 1 — code")).toHaveCount(0);
  await editor.getByRole("button", { name: "Thêm dòng" }).click();
  await editor.getByLabel("Dòng 3 — code").fill("00700");
  await editor.getByRole("button", { name: "Lưu thành phiên bản mới" }).click();
  await expect(editor.getByRole("heading", { name: `${name} — phiên bản 1.0.1` })).toBeVisible();
});
