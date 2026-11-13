import { afterEach, describe, expect, it } from "vitest";
import { skillTypeCategoryLabel, skillTypeName } from "@/lib/skillTypeLabels";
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

describe("skillTypeCategoryLabel — nhãn nhóm theo ngôn ngữ (#1701)", () => {
  const st = { category: "ingest", category_label: "Thu thập", category_label_en: "Ingest" };

  it("VI dùng category_label; EN dùng category_label_en (không dùng nhãn VI)", async () => {
    expect(skillTypeCategoryLabel(st)).toBe("Thu thập");
    await setLocale("en");
    expect(skillTypeCategoryLabel(st)).toBe("Ingest");
  });

  it("thiếu nhãn của ngôn ngữ đang chọn ⇒ mã làm đẹp; không có cả mã ⇒ null", async () => {
    await setLocale("en");
    expect(skillTypeCategoryLabel({ category: "new_group", category_label: "Nhóm mới" })).toBe("New group");
    expect(skillTypeCategoryLabel({})).toBeNull();
    await setLocale("vi");
    expect(skillTypeCategoryLabel({ category: "new_group", category_label_en: "New" })).toBe("New group");
  });
});
