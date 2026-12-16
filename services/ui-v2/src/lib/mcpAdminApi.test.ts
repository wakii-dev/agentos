/**
 * TD-0686 — kiểu viết tay của `mcpAdminApi.ts` ↔ hợp đồng. Test đọc client TS SINH RA
 * (`contracts/generated/ts/openapi.ts`, khuôn `feedbackApi.test.ts`) và so tên trường cấp 1 + enum.
 * Mỗi kiểu viết tay có một hằng `Record<keyof Kiểu, true>`: thêm/bớt trường ở kiểu viết tay ⇒ `tsc` đỏ;
 * thêm/bớt ở hợp đồng ⇒ vitest đỏ.
 */
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import {
  MCP_LEVELS,
  MCP_WRITABLE_TOKEN_STRATEGIES,
  type McpCredentialHeaderRules,
  type McpEffects,
  type McpLabelSource,
  type McpRefreshReport,
  type McpServer,
  type McpServerCreate,
  type McpServerList,
  type McpServerUpdate,
  type McpTokenStrategy,
  type McpTool,
  type McpToolLabelUpdate,
  type McpToolOverride,
} from "@/lib/mcpAdminApi";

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
  return [...block.matchAll(/"(\w+)"/g)].map((m) => m[1]!).sort();
}

const keysOf = (rec: Record<string, true>): string[] => Object.keys(rec).sort();

const OVERRIDE_KEYS: Record<keyof McpToolOverride, true> = {
  effects: true, delegation_level: true, reason: true, by: true, at: true,
};
const TOOL_KEYS: Record<keyof McpTool, true> = {
  name: true, server_key: true, tool_name: true, description: true, effects: true, delegation_level: true,
  enabled: true, source: true, label_source: true, upstream_effects: true, annotations: true, override: true,
  last_seen_at: true,
};
const SERVER_KEYS: Record<keyof McpServer, true> = {
  server_key: true, display_name: true, enabled: true, source: true, base_url: true, timeout_s: true,
  token_strategy: true, credential_headers: true, allow_tools: true, tools: true, transport: true, allowed_roles: true,
};
const SERVER_LIST_KEYS: Record<keyof McpServerList, true> = {
  tenant_id: true, gateway: true, credential_header_rules: true, servers: true,
};
const HEADER_RULES_KEYS: Record<keyof McpCredentialHeaderRules, true> = {
  pattern: true, reserved: true, max: true,
};
const REFRESH_KEYS: Record<keyof McpRefreshReport, true> = {
  tenant_id: true, seen: true, upserted: true, disabled: true, skipped: true, label_drift: true,
  quarantined: true, per_server_errors: true,
};
const CREATE_KEYS: Record<keyof McpServerCreate, true> = {
  tenant_id: true, server_key: true, display_name: true, base_url: true, token_strategy: true,
  timeout_s: true, credential_headers: true, reason: true,
};
const UPDATE_KEYS: Record<keyof McpServerUpdate, true> = {
  tenant_id: true, display_name: true, base_url: true, token_strategy: true, timeout_s: true,
  enabled: true, credential_headers: true, allowed_roles: true, reason: true,
};
const LABEL_KEYS: Record<keyof McpToolLabelUpdate, true> = {
  tenant_id: true, effects: true, delegation_level: true, reason: true, clear: true,
};

const EFFECTS_VALUES: Record<McpEffects, true> = { read: true, write: true };
const TOKEN_STRATEGY_VALUES: Record<McpTokenStrategy, true> = {
  user: true, client_credentials: true, skill_owner_secret: true, runner_pat: true, approver_pat: true,
  item_actor_pat: true, item_actor_sso: true,
};
const LABEL_SOURCE_VALUES: Record<McpLabelSource, true> = {
  seed: true, annotation: true, default: true, admin: true,
};

describe("mcpAdminApi — kiểu viết tay ↔ trường của hợp đồng sinh ra", () => {
  it.each([
    ["McpToolOverride", OVERRIDE_KEYS, "McpToolOverride"],
    ["McpTool", TOOL_KEYS, "McpTool"],
    ["McpServer", SERVER_KEYS, "McpServer"],
    ["McpServerList", SERVER_LIST_KEYS, "McpServerList"],
    ["McpCredentialHeaderRules", HEADER_RULES_KEYS, "McpCredentialHeaderRules"],
    ["McpRefreshReport", REFRESH_KEYS, "McpRefreshReport"],
    ["McpServerCreate", CREATE_KEYS, "McpServerCreateRequest"],
    ["McpServerUpdate", UPDATE_KEYS, "McpServerUpdateRequest"],
    ["McpToolLabelUpdate", LABEL_KEYS, "McpToolLabelRequest"],
  ] as const)("%s khớp %s", (_hand, keys, schema) => {
    expect(keysOf(keys)).toEqual(fields(schema));
  });
});

describe("mcpAdminApi — enum viết tay ↔ hợp đồng sinh ra", () => {
  it("MCP_LEVELS ↔ McpDelegationLevel", () => {
    expect([...MCP_LEVELS].sort()).toEqual(enumOf(/\n {8}McpDelegationLevel: ([^;]*);/));
  });
  it("McpEffects ↔ McpEffects", () => {
    expect(keysOf(EFFECTS_VALUES)).toEqual(enumOf(/\n {8}McpEffects: ([^;]*);/));
  });
  it("McpTokenStrategy ↔ McpServer.token_strategy", () => {
    expect(keysOf(TOKEN_STRATEGY_VALUES)).toEqual(enumOf(/\n {8}McpServer: \{[\s\S]*?\btoken_strategy: ([^;]*);/));
  });
  it("MCP_WRITABLE_TOKEN_STRATEGIES ↔ McpServerCreateRequest.token_strategy", () => {
    expect([...MCP_WRITABLE_TOKEN_STRATEGIES].sort()).toEqual(
      enumOf(/\n {8}McpServerCreateRequest: \{[\s\S]*?\btoken_strategy: ([^;]*);/),
    );
  });
  it("McpLabelSource ↔ McpTool.label_source", () => {
    expect(keysOf(LABEL_SOURCE_VALUES)).toEqual(enumOf(/\n {8}McpTool: \{[\s\S]*?\blabel_source: ([^;]*);/));
  });
});
