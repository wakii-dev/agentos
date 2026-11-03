/**
 * platform-feedback T-7 — client ↔ hợp đồng. `feedbackTypes.ts` là bản sao tay; test đọc client TS SINH RA
 * (`contracts/generated/ts/openapi.ts`, khuôn `kbLearningLabels.test.ts`) và so từng enum + tên trường.
 * Các test cửa khẳng định đường, method, tên field multipart và URL tải tệp.
 */
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "@/lib/http";

const callMock = vi.fn();
vi.mock("@/lib/http", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/http")>();
  return { ...actual, call: (...args: unknown[]) => callMock(...args) };
});

const { buildCreateForm, buildReplyForm, feedbackApi, feedbackErrorCode } = await import("@/lib/feedbackApi");
const types = await import("@/lib/feedbackTypes");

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

beforeEach(() => callMock.mockReset());

describe("vốn từ ↔ hợp đồng sinh ra", () => {
  it.each([
    ["FeedbackCategory", types.FEEDBACK_CATEGORIES],
    ["FeedbackSeverity", types.FEEDBACK_SEVERITIES],
    ["FeedbackStatus", types.FEEDBACK_STATUSES],
  ])("%s khớp đúng", (name, values) => {
    expect([...values].sort()).toEqual(enumOf(new RegExp(`\\n {8}${name}: ([^;]*);`)));
  });

  it("enum lồng: actor_kind, kind của sự kiện, kind của tệp", () => {
    expect([...types.FEEDBACK_ACTOR_KINDS].sort()).toEqual(enumOf(/FeedbackEvent: \{[\s\S]*?actor_kind: ([^;]*);/));
    expect([...types.FEEDBACK_EVENT_KINDS].sort()).toEqual(enumOf(/FeedbackEvent: \{[\s\S]*?\bkind: ([^;]*);/));
    expect([...types.FEEDBACK_ATTACHMENT_KINDS].sort()).toEqual(enumOf(/FeedbackAttachment: \{[\s\S]*?\bkind: ([^;]*);/));
  });

  it.each([
    ["Feedback", ["ai_category", "ai_summary", "category", "code", "context", "created_at", "description", "feedback_id", "jira_key", "reporter_sub", "severity", "status", "tenant_id", "updated_at"]],
    // Mục danh sách: Feedback bỏ `context` (review finding 9).
    ["FeedbackSummary", ["ai_category", "ai_summary", "category", "code", "created_at", "description", "feedback_id", "jira_key", "reporter_sub", "severity", "status", "tenant_id", "updated_at"]],
    ["FeedbackEvent", ["actor_kind", "body", "created_at", "event_id", "feedback_id", "from_status", "kind", "to_status"]],
    ["FeedbackAttachment", ["attachment_id", "content_type", "created_at", "event_id", "feedback_id", "file_name", "kind", "size_bytes"]],
    ["FeedbackDetail", ["attachments", "events", "expired_attachments", "feedback"]],
    ["FeedbackCreateForm", ["category", "context", "description", "files", "severity"]],
    ["FeedbackReplyForm", ["body", "files"]],
  ])("trường của %s khớp hợp đồng", (name, expected) => {
    expect(fields(name)).toEqual(expected);
  });

  it("FeedbackSettings.limits có đủ 8 giới hạn FE dùng (gồm 2 hạn lưu R-16); FeedbackPage.items là FeedbackSummary", () => {
    const body = schemaBody("FeedbackSettings");
    for (const key of ["allowed_types", "attachment_retention_days", "closed_retention_days", "max_description", "max_files", "max_recording_seconds", "max_reply", "max_total_bytes"]) {
      expect(body).toMatch(new RegExp(`\\b${key}:`));
    }
    expect(GENERATED).toMatch(/FeedbackPage: [^\n]*"next_cursor" \| "has_more"/);
    expect(GENERATED).toMatch(/\n {8}FeedbackPage: [^\n]*\n {12}items: components\["schemas"\]\["FeedbackSummary"\]\[\];/);
  });
});

describe("form multipart", () => {
  it("POST /feedback: category, severity, description, context (chuỗi JSON), files lặp lại", () => {
    const a = new File(["a"], "screenshot.png", { type: "image/png" });
    const b = new File(["b"], "app.log", { type: "" });
    const form = buildCreateForm({
      category: "bug", severity: "major", description: "Lỗi", context: { route: "/kb" }, files: [a, b],
    });
    expect(form.get("category")).toBe("bug");
    expect(form.get("severity")).toBe("major");
    expect(form.get("description")).toBe("Lỗi");
    expect(JSON.parse(String(form.get("context")))).toEqual({ route: "/kb" });
    expect(form.getAll("files").map((f) => (f as File).name)).toEqual(["screenshot.png", "app.log"]);
    expect([...form.keys()].sort()).toEqual(["category", "context", "description", "files", "files", "severity"]);
  });

  it("không có context ⇒ không gửi field context", () => {
    const form = buildCreateForm({ category: "suggestion", severity: "minor", description: "x" });
    expect(form.has("context")).toBe(false);
    expect(form.has("files")).toBe(false);
  });

  it("trả lời: body + files", () => {
    const form = buildReplyForm("thêm ảnh", [new File(["x"], "b.png", { type: "image/png" })]);
    expect(form.get("body")).toBe("thêm ảnh");
    expect(form.getAll("files")).toHaveLength(1);
  });
});

describe("đường gọi", () => {
  it("settings không tự chuyển về /login; submit/reply là POST FormData; mã được encode", async () => {
    callMock.mockResolvedValue({});
    await feedbackApi.settings();
    expect(callMock).toHaveBeenLastCalledWith("/feedback/settings", { noAuthRedirect: true });
    const form = new FormData();
    await feedbackApi.submit(form);
    expect(callMock).toHaveBeenLastCalledWith("/feedback", { method: "POST", body: form });
    await feedbackApi.listMine({ cursor: "c1", limit: 20 });
    expect(callMock).toHaveBeenLastCalledWith("/feedback/mine?cursor=c1&limit=20");
    await feedbackApi.listMine();
    expect(callMock).toHaveBeenLastCalledWith("/feedback/mine");
    await feedbackApi.get("fb_0123456789abcdef");
    expect(callMock).toHaveBeenLastCalledWith("/feedback/fb_0123456789abcdef");
    await feedbackApi.reply("fb/x", form);
    expect(callMock).toHaveBeenLastCalledWith("/feedback/fb%2Fx/replies", { method: "POST", body: form });
  });

  it("attachmentUrl đi qua BFF, không gọi call()", () => {
    expect(feedbackApi.attachmentUrl("fb_1", "fba_2")).toBe("/bff/api/feedback/fb_1/attachments/fba_2");
    expect(callMock).not.toHaveBeenCalled();
  });
});

describe("feedbackErrorCode", () => {
  it("đọc detail.error; lỗi khác ⇒ null", () => {
    const body = JSON.stringify({ detail: { error: "FEEDBACK_DISABLED", detail: "tắt" } });
    expect(feedbackErrorCode(new ApiError(404, "Not Found", body))).toBe("FEEDBACK_DISABLED");
    expect(feedbackErrorCode(new ApiError(500, "x", "not json"))).toBeNull();
    expect(feedbackErrorCode(new Error("x"))).toBeNull();
  });
});
