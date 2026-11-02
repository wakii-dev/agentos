import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import { DOC_REASON_LABELS, describeGateDetail } from "@/lib/kbGateLogLabels";
import { gateReasonLabel } from "@/lib/kbFaqLabels";

/** Hợp đồng thật: `DOC_LIFECYCLE_GATE` trong doc_lifecycle_journal.py — đọc nguồn, không chép tay (#1733). */
function backendDocReasonCodes(): string[] {
  const src = readFileSync(join(process.cwd(), "..", "..", "services/runtime/knowledge/doc_lifecycle_journal.py"), "utf8");
  const block = /DOC_LIFECYCLE_GATE:[^=]*=\s*\{([\s\S]*?)\n\}/.exec(src)?.[1];
  if (!block) throw new Error("không tìm thấy DOC_LIFECYCLE_GATE trong doc_lifecycle_journal.py");
  const codes = [...block.matchAll(/\(\s*"[a-z_]+"\s*,\s*"([a-z_]+)"\s*\)/g)].map((m) => m[1]!);
  expect(codes.length).toBeGreaterThanOrEqual(17);
  return codes;
}

describe("nhãn lý do nhật ký cổng ↔ DOC_LIFECYCLE_GATE của BE", () => {
  it("mọi reason_code vòng đời văn bản BE ghi đều có nhãn người đọc (không in mã máy)", () => {
    for (const code of backendDocReasonCodes()) {
      const label = DOC_REASON_LABELS[code] ?? gateReasonLabel(code);
      expect(DOC_REASON_LABELS[code], code).toBeTruthy();
      expect(label, code).not.toBe(code);
      expect(label, code).not.toMatch(/^[a-z_]+$/);
    }
    expect(DOC_REASON_LABELS.document_expired).toBe("Văn bản hết hiệu lực");
  });
});

describe("describeGateDetail — cột chi tiết là JSON gọn của journal_event", () => {
  const raw = '{"from":"effective","to":"expired","row_version":5,"reason":"job ngày 2026-10-30","faq_removed":12}';

  it("hiện lý do làm câu, trạng thái bằng nhãn; JSON gốc chỉ ở phần kỹ thuật", () => {
    const v = describeGateDetail(raw);
    expect(v.sentence).toBe("job ngày 2026-10-30");
    const facts = v.facts.map((f) => `${f.label}: ${f.value}`);
    expect(facts).toContain("Từ: Hiệu lực");
    expect(facts).toContain("Sang: Hết hiệu lực");
    expect(facts).toContain("FAQ đã gỡ: 12");
    expect(JSON.stringify(v.facts)).not.toMatch(/row_version|"effective"|"expired"/);
    expect(v.technical.map((f) => f.key)).toContain("row_version");
    expect(v.rawText).toBe(raw);
  });

  it("chữ tự do giữ nguyên; rỗng ⇒ không có gì; JSON hỏng ⇒ coi là chữ tự do (không nổ)", () => {
    expect(describeGateDetail("tự động bởi job")).toMatchObject({ freeText: true, rawText: "tự động bởi job" });
    expect(describeGateDetail("")).toMatchObject({ freeText: false, rawText: "", facts: [] });
    expect(describeGateDetail("{không phải json")).toMatchObject({ freeText: true });
    expect(describeGateDetail("[1,2]")).toMatchObject({ freeText: true });
  });
});
