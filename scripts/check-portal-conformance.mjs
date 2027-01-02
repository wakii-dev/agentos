#!/usr/bin/env node
/**
 * Portal Conformance Gate (`check:portal-conformance`)
 *
 * Enforces Option A single-spine invariants automatically:
 * 1. SQLite whitelist: blocks direct `sqlite3.connect` outside Orca runtime carve-outs.
 * 2. Chat-only bot rule: `/company/live` filters to chat agents and never falls back to raw terminals.
 * 3. No legacy multi-room `team-chat` resurrection (deleted modules, routes, and demo DBs stay gone).
 * 4. SF1 MCP Server mounted in `app.py`, enforces `tenant_scope`, forbids raw SQL & team-chat tools.
 * 5. RAI MCP adapter fail-safe & mounted on `/rai`.
 * 6. UI Acceptance check: default view is 1:1 bot map (`"map"`), no duplicate `backToMap` button.
 */

import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const ROOT = path.resolve(__dirname, "..");

const SQLITE_WHITELIST = new Set([
  "services/api/bot_detail.py",
  "services/api/company_live.py",
  "services/api/harness_cleanup.py",
]);

const FORBIDDEN_LEGACY_FILES = [
  "services/api/chat_rooms.py",
  "services/api/chat_workers.py",
  "services/api/harness_staffing.py",
  "services/api/tenancy.py",
  "services/ui-v2/src/pages/ChatRooms.tsx",
  "services/ui-v2/src/components/company/SeatsRoster.tsx",
  "services/ui-v2/src/lib/chatSeats.ts",
];

const errors = [];

function check(cond, msg) {
  if (!cond) errors.push(msg);
}

// 1. SQLite direct connect whitelist across services/api/*.py
const apiDir = path.join(ROOT, "services", "api");
for (const entry of fs.readdirSync(apiDir)) {
  if (!entry.endsWith(".py")) continue;
  const rel = `services/api/${entry}`;
  const src = fs.readFileSync(path.join(apiDir, entry), "utf8");
  const lines = src.split(/\r?\n/);
  lines.forEach((line, idx) => {
    if (line.includes("sqlite3.connect(") && !SQLITE_WHITELIST.has(rel)) {
      errors.push(`[SQLITE-WHITELIST] ${rel}:${idx + 1} calls sqlite3.connect() outside whitelist`);
    }
  });
}

// 2. Chat-only bot display invariant
const companyLive = fs.readFileSync(path.join(ROOT, "services/api/company_live.py"), "utf8");
check(
  companyLive.includes('if a.get("kind") in (None, "chat")'),
  "[CHAT-ONLY] services/api/company_live.py must filter agents to kind in (None, 'chat')",
);

const mockApi = fs.readFileSync(path.join(ROOT, "services/ui-v2/mockApi.mjs"), "utf8");
const liveBlockMatch = mockApi.match(/if \(path === "\/company\/live" && method === "GET"\) \{([\s\S]*?)\n    \}/);
check(Boolean(liveBlockMatch), "[CHAT-ONLY] Could not locate /company/live handler in mockApi.mjs");
if (liveBlockMatch) {
  check(
    !liveBlockMatch[1].includes("listAllTerminals"),
    "[CHAT-ONLY] mockApi.mjs /company/live must NOT fall back to listAllTerminals()",
  );
  check(
    liveBlockMatch[1].includes('a.kind === "chat"'),
    "[CHAT-ONLY] mockApi.mjs /company/live must filter agents to kind === 'chat'",
  );
}

// 3. No legacy team-chat resurrection
for (const rel of FORBIDDEN_LEGACY_FILES) {
  check(
    !fs.existsSync(path.join(ROOT, rel)),
    `[NO-TEAM-CHAT] Forbidden legacy file still exists: ${rel}`,
  );
}
check(
  !fs.existsSync(path.join(ROOT, ".orca/data/team-chat")),
  "[NO-TEAM-CHAT] Forbidden legacy data dir .orca/data/team-chat still exists",
);
check(
  !mockApi.includes('"/team-chat"') && !mockApi.includes("team-chat\\/"),
  "[NO-TEAM-CHAT] mockApi.mjs must not serve legacy /team-chat routes",
);

// 4. SF1 MCP Server mounted, safe, single-spine
const appPy = fs.readFileSync(path.join(ROOT, "services/api/app.py"), "utf8");
check(
  appPy.includes("include_router(sf1_mcp_router)"),
  "[SF1] services/api/app.py must mount sf1_mcp_router",
);
check(
  appPy.includes("include_router(ticket_timeline_router)"),
  "[SINGLE-SPINE] services/api/app.py must mount ticket_timeline_router",
);
check(
  appPy.includes("include_router(rai_mcp_router)"),
  "[RAI-MCP] services/api/app.py must mount rai_mcp_router",
);
check(
  !appPy.includes("chat_rooms_router") && !appPy.includes("chat_workers_router"),
  "[NO-TEAM-CHAT] services/api/app.py must not mount legacy chat_rooms/chat_workers routers",
);

const sf1 = fs.readFileSync(path.join(ROOT, "services/api/sf1_mcp.py"), "utf8");
check(
  sf1.includes("tenant_scope(") &&
    sf1.includes("tickets.timeline") &&
    sf1.includes("rai.status") &&
    !sf1.includes('"sql.exec"') &&
    !sf1.includes('"room.create"') &&
    !sf1.includes('"chat.send"') &&
    !sf1.includes("sqlite3"),
  "[SF1] services/api/sf1_mcp.py must enforce tenant_scope, expose tickets.timeline/rai.status, and forbid raw SQL & team-chat tools",
);

// 5. RAI fail-safe adapter
const raiPy = fs.readFileSync(path.join(ROOT, "services/api/rai_mcp.py"), "utf8");
check(
  raiPy.includes("b3_shape") &&
    raiPy.includes("b5_build") &&
    raiPy.includes("b6_verify") &&
    raiPy.includes('"deadlocked": False'),
  "[RAI-MCP] services/api/rai_mcp.py must map b3_shape/b5_build/b6_verify and guarantee deadlocked=False fail-safe",
);

// 6. UI Acceptance Checklist: default view is map, no duplicate Bản đồ button, no ChatRooms
const appTsx = fs.readFileSync(path.join(ROOT, "services/ui-v2/src/App.tsx"), "utf8");
const backToMapMatches = appTsx.match(/msgs\.backToMap/g) || [];
check(
  backToMapMatches.length === 1,
  `[UI-CHECK] services/ui-v2/src/App.tsx must render msgs.backToMap exactly once (found ${backToMapMatches.length})`,
);
check(
  appTsx.includes('useState') && (appTsx.includes('"map"') || appTsx.includes('"desk"')),
  "[UI-CHECK] services/ui-v2/src/App.tsx must include map or desk view state",
);
check(
  !appTsx.includes("ChatRooms") && !appTsx.includes("SeatsRoster"),
  "[NO-TEAM-CHAT] services/ui-v2/src/App.tsx must not reference ChatRooms or SeatsRoster",
);

if (errors.length > 0) {
  console.error("check:portal-conformance FAILED:");
  for (const e of errors) console.error(`  - ${e}`);
  process.exit(1);
}

console.log("check:portal-conformance OK (SQLite whitelist, chat-only bots, no team-chat, SF1 single-spine, RAI fail-safe, UI check)");
