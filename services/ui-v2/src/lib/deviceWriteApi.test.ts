import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";

import {
  fieldDisplayValue,
  type DeviceStandingApproval,
  type DeviceStandingApprovalList,
  type DeviceWriteConfirmation,
  type DeviceWriteConfirmationDecision,
  type DeviceWriteConfirmationList,
  type DeviceWriteFormField,
  type DeviceWriteFormSummary,
  type StandingApprovalStatus,
  type WriteConfirmationMode,
  type WriteConfirmationStatus,
} from "./deviceWriteApi";

describe("fieldDisplayValue (review Pass 2 — same rule as Cowork writeConfirm.ts)", () => {
  it("a withheld (null) value is masked, never shown as empty", () => {
    const masked = fieldDisplayValue({ seq: 1, label: "a", value: null, sensitive: true });
    expect(fieldDisplayValue({ seq: 1, label: "a", value: null, sensitive: false })).toBe(masked);
    expect(fieldDisplayValue({ seq: 1, label: "a", value: "", sensitive: false })).toBe("(để trống)");
    expect(fieldDisplayValue({ seq: 1, label: "a", value: "x", sensitive: false })).toBe("x");
  });
});

// ── Kiểu viết tay ↔ hợp đồng sinh ra (TD-0686, khuôn feedbackApi.test.ts) ──────────────────────────
// Test đọc client TS SINH RA bằng readFileSync (không import vào mã ứng dụng). Mỗi `KEYS` là
// Record<keyof Kiểu, true>: thêm/bớt trường ở kiểu viết tay ⇒ tsc lỗi; ở hợp đồng ⇒ vitest đỏ.

const GENERATED = readFileSync(join(process.cwd(), "..", "..", "contracts/generated/ts/openapi.ts"), "utf8");

/** Thân `Name: { … };` của một schema (khối đầu tiên khớp, thụt 8 dấu cách như file sinh ra). */
function schemaBody(name: string): string {
  const body = new RegExp(`\\n {8}${name}: \\{([\\s\\S]*?)\\n {8}\\};`).exec(GENERATED)?.[1];
  if (!body) throw new Error(`không thấy schema ${name} trong openapi.ts`);
  return body;
}

/** Tên trường cấp 1 (thụt 12 dấu cách). */
function fields(name: string): string[] {
  return [...schemaBody(name).matchAll(/^ {12}(\w+)\??:/gm)].map((m) => m[1]!).sort();
}

function enumOf(pattern: RegExp): string[] {
  const block = pattern.exec(GENERATED)?.[1];
  if (!block) throw new Error(`không thấy ${pattern} trong openapi.ts`);
  return [...block.matchAll(/"([a-z_]+)"/g)].map((m) => m[1]!).sort();
}

const SUMMARY_KEYS: Record<keyof DeviceWriteFormSummary, true> = {
  workflow_id: true, workflow_name: true, step_name: true, origin: true, page_url: true, fields: true,
};
const CONFIRMATION_KEYS: Record<keyof DeviceWriteConfirmation, true> = {
  confirmation_id: true, job_id: true, run_id: true, step_id: true, device_id: true, device_name: true,
  user_sub: true, workflow_id: true, level: true, status: true, mode: true, standing_id: true, summary: true,
  summary_hash: true, decided_by: true, decided_at: true, reason: true, expires_at: true, created_at: true,
  standing_allowed: true,
};
const CONFIRMATION_LIST_KEYS: Record<keyof DeviceWriteConfirmationList, true> = { items: true };
const DECISION_KEYS: Record<keyof DeviceWriteConfirmationDecision, true> = {
  decision: true, standing: true, reason: true,
};
const STANDING_KEYS: Record<keyof DeviceStandingApproval, true> = {
  standing_id: true, workflow_id: true, workflow_name: true, step_id: true, step_name: true, user_sub: true,
  device_id: true, device_name: true, status: true, created_from: true, created_by: true, created_at: true,
  ended_by: true, ended_at: true, end_reason: true, last_used_at: true,
};
const STANDING_LIST_KEYS: Record<keyof DeviceStandingApprovalList, true> = { items: true, standing_enabled: true };
const FORM_FIELD_KEYS: Record<keyof DeviceWriteFormField, true> = {
  seq: true, label: true, value: true, sensitive: true,
};

const CONFIRMATION_STATUSES: Record<WriteConfirmationStatus, true> = {
  pending: true, confirmed: true, cancelled: true, expired: true, auto_approved: true, refused: true,
};
const CONFIRMATION_MODES: Record<WriteConfirmationMode, true> = { manual: true, standing: true };
const STANDING_STATUSES: Record<StandingApprovalStatus, true> = { active: true, revoked: true, invalidated: true };

const sortedKeys = (o: Record<string, true>) => Object.keys(o).sort();

describe("kiểu viết tay ↔ hợp đồng sinh ra (deviceWriteApi)", () => {
  it.each([
    ["DeviceWriteFormSummary", SUMMARY_KEYS],
    ["DeviceWriteConfirmation", CONFIRMATION_KEYS],
    ["DeviceWriteConfirmationList", CONFIRMATION_LIST_KEYS],
    ["DeviceWriteConfirmationDecision", DECISION_KEYS],
    ["DeviceStandingApproval", STANDING_KEYS],
    ["DeviceStandingApprovalList", STANDING_LIST_KEYS],
  ] as const)("%s khớp tên trường", (name, keys) => {
    expect(sortedKeys(keys)).toEqual(fields(name));
  });

  it("DeviceWriteFormField khớp khối inline DeviceWriteFormSummary.fields", () => {
    const inline = /^ {12}fields: \{([\s\S]*?)^ {12}\}\[\];/m.exec(schemaBody("DeviceWriteFormSummary"))?.[1];
    if (!inline) throw new Error("không thấy khối inline fields của DeviceWriteFormSummary");
    const names = [...inline.matchAll(/^ {16}(\w+)\??:/gm)].map((m) => m[1]!).sort();
    expect(sortedKeys(FORM_FIELD_KEYS)).toEqual(names);
  });

  it.each([
    ["WriteConfirmationStatus", CONFIRMATION_STATUSES, /DeviceWriteConfirmation: \{[\s\S]*?\bstatus: ([^;]*);/],
    ["WriteConfirmationMode", CONFIRMATION_MODES, /DeviceWriteConfirmation: \{[\s\S]*?\bmode: ([^;]*);/],
    ["StandingApprovalStatus", STANDING_STATUSES, /DeviceStandingApproval: \{[\s\S]*?\bstatus: ([^;]*);/],
  ] as const)("enum %s khớp", (_name, values, pattern) => {
    expect(sortedKeys(values)).toEqual(enumOf(pattern));
  });
});
