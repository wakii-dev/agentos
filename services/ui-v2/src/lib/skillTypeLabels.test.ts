import { afterEach, describe, expect, it } from "vitest";
import { skillTypeName } from "@/lib/skillTypeLabels";
import { setLocale } from "@/lib/i18n";

afterEach(async () => { await setLocale("vi"); });

describe("skillTypeName — tên loại kỹ năng dựng sẵn theo ngôn ngữ (#1673)", () => {
  it("VI giữ tên tiếng Việt; EN dịch theo type_id dù máy chủ trả tên VI", async () => {
    expect(skillTypeName("reconcile", "Đối soát")).toBe("Đối soát");
    await setLocale("en");
    expect(skillTypeName("reconcile", "Đối soát")).toBe("Reconcile");
    expect(skillTypeName("form_upload", "Nhận file từ người dùng")).toBe("Receive a file from the user");
    expect(skillTypeName("dataset_sink", "Lưu vào kho dữ liệu kỳ")).toBe("Save to period data store");
  });

  it("loại do tenant đặt (không dựng sẵn) là dữ liệu ⇒ giữ tên máy chủ; thiếu tên ⇒ mã", async () => {
    await setLocale("en");
    expect(skillTypeName("tenant_custom", "Kiểm tra hợp đồng")).toBe("Kiểm tra hợp đồng");
    expect(skillTypeName("tenant_custom", null)).toBe("tenant_custom");
  });

  it("đủ 17 loại dựng sẵn đều có bản EN khác tên VI cố định của máy chủ", async () => {
    const ids = ["form_upload", "fetch", "detect", "mapping", "narrative", "reconcile", "approval", "transform",
      "report", "action", "notify", "sentinel", "evaluator", "db_insert", "dataset_sink", "dataset_source", "extractor"];
    await setLocale("en");
    for (const id of ids) {
      expect(skillTypeName(id, "VI")).not.toBe("VI");
      expect(skillTypeName(id, "VI")).toMatch(/^[A-Za-z ]+$/);
    }
  });
});
