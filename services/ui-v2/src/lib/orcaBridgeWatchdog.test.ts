import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { afterEach, describe, expect, it } from "vitest";
// @ts-expect-error orcaBridge.mjs is plain ESM JavaScript without .d.ts declarations
import { createOrcaBridge } from "../../orcaBridge.mjs";

function createFakeOrcaFixture() {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), "agentos-orca-watchdog-"));
  const orcaDir = path.join(root, "orca-server");
  const binDir = path.join(orcaDir, "bin");
  const dataDir = path.join(root, "data");
  const persistDir = path.join(root, "persist");
  fs.mkdirSync(binDir, { recursive: true });
  fs.mkdirSync(dataDir, { recursive: true });

  const orcaBin = path.join(binDir, "orca-ide");
  const script = `#!/usr/bin/env node
const fs = require("node:fs");
const net = require("node:net");
const path = require("node:path");

const args = process.argv.slice(2);
const dataDir = process.env.ORCA_USER_DATA_PATH;

if (args[0] === "environment" && args[1] === "list") {
  process.stdout.write(JSON.stringify({ ok: true, result: { environments: [] } }) + "\\n");
  process.exit(0);
}

if (args[0] !== "serve") {
  process.stdout.write(JSON.stringify({ ok: true, result: {} }) + "\\n");
  process.exit(0);
}

fs.mkdirSync(dataDir, { recursive: true });
const sockPath = path.join(dataDir, "o-" + process.pid + ".sock");
try { fs.unlinkSync(sockPath); } catch {}
const runtimeId = "rt-" + process.pid + "-" + Date.now();
const authToken = "tok-" + process.pid;

const server = net.createServer((conn) => {
  let buf = "";
  conn.on("data", (chunk) => {
    buf += chunk.toString("utf8");
    let idx;
    while ((idx = buf.indexOf("\\n")) !== -1) {
      const line = buf.slice(0, idx).trim();
      buf = buf.slice(idx + 1);
      if (!line) continue;
      let msg;
      try { msg = JSON.parse(line); } catch { continue; }
      let result = {};
      if (msg.method === "agent.list") result = { agents: [] };
      else if (msg.method === "repo.list") result = { repos: [] };
      else if (msg.method === "terminal.list") result = { terminals: [{ handle: "portal", worktreePath: process.cwd(), orphaned: false }] };
      else if (msg.method === "ping.pid") result = { pid: process.pid };
      conn.write(JSON.stringify({ id: msg.id, ok: true, result, _meta: { runtimeId } }) + "\\n");
    }
  });
});

server.listen(sockPath, () => {
  fs.writeFileSync(
    path.join(dataDir, "orca-runtime.json"),
    JSON.stringify({
      runtimeId,
      pid: process.pid,
      authToken,
      startedAt: Date.now(),
      transports: [{ kind: "unix", endpoint: sockPath }],
    })
  );
  process.stdout.write("orca_server_ready\\n");
});

const shutdown = () => {
  try { server.close(); } catch {}
  try { fs.unlinkSync(sockPath); } catch {}
  process.exit(0);
};
process.on("SIGTERM", shutdown);
process.on("SIGINT", shutdown);
`;
  fs.writeFileSync(orcaBin, script, { mode: 0o755 });
  return { root, orcaDir, dataDir, persistDir };
}

async function waitFor(predicate: () => Promise<boolean> | boolean, timeoutMs = 6000) {
  const deadline = Date.now() + timeoutMs;
  while (Date.now() < deadline) {
    if (await predicate()) return true;
    await new Promise((r) => setTimeout(r, 80));
  }
  return false;
}

describe("orcaBridge live probe and auto-restart watchdog", () => {
  const cleanups: Array<() => void> = [];

  afterEach(() => {
    while (cleanups.length > 0) {
      const fn = cleanups.pop();
      try {
        fn?.();
      } catch {
        /* ignore */
      }
    }
  });

  it("detects dead orcad process and automatically restarts it via watchdog", async () => {
    const fx = createFakeOrcaFixture();
    const bridge = createOrcaBridge({
      orcaDir: fx.orcaDir,
      dataDir: fx.dataDir,
      orcaPersistDir: fx.persistDir,
      tunnel: false,
      autoWatchdog: true,
      watchdogIntervalMs: 300,
      restartBaseDelayMs: 120,
      restartMaxDelayMs: 500,
    });
    cleanups.push(() => {
      bridge.stop();
      fs.rmSync(fx.root, { recursive: true, force: true });
    });

    const started = await bridge.ensureStarted();
    expect(started).toBe(true);
    expect(await bridge.probeAlive()).toBe(true);

    const firstMeta = bridge.getMeta();
    expect(firstMeta?.pid).toBeTruthy();

    // Simulate sudden crash (SIGKILL) of orcad process
    process.kill(firstMeta!.pid!, "SIGKILL");

    const recovered = await waitFor(async () => {
      const meta = bridge.getMeta();
      if (!meta?.pid || meta.pid === firstMeta!.pid) return false;
      return await bridge.probeAlive();
    }, 6000);

    expect(recovered).toBe(true);
    const secondMeta = bridge.getMeta();
    expect(secondMeta?.pid).not.toBe(firstMeta?.pid);
    expect(bridge.status().watchdogActive).toBe(true);
  });

  it("self-heals transparently when an RPC call hits a dead daemon", async () => {
    const fx = createFakeOrcaFixture();
    const bridge = createOrcaBridge({
      orcaDir: fx.orcaDir,
      dataDir: fx.dataDir,
      orcaPersistDir: fx.persistDir,
      tunnel: false,
      autoWatchdog: true,
      watchdogIntervalMs: 30_000, // keep background interval long so call() triggers self-heal directly
      restartBaseDelayMs: 150,
    });
    cleanups.push(() => {
      bridge.stop();
      fs.rmSync(fx.root, { recursive: true, force: true });
    });

    await bridge.ensureStarted();
    const firstMeta = bridge.getMeta();
    expect(firstMeta?.pid).toBeTruthy();

    // Kill orcad and wait briefly so process is dead before RPC call
    process.kill(firstMeta!.pid!, "SIGKILL");
    await waitFor(() => {
      try {
        process.kill(firstMeta!.pid!, 0);
        return false;
      } catch {
        return true;
      }
    }, 2000);

    const res = await bridge.call("ping.pid", {}, { timeoutMs: 4000 });
    expect(res?.pid).toBeTruthy();
    expect(res?.pid).not.toBe(firstMeta!.pid);
  });

  it("exposes orcaVersion/maxListedRuns, lists >16 runs, dispatches tasks, and marks unsupported cancel cleanly", async () => {
    const root = fs.mkdtempSync(path.join(os.tmpdir(), "agentos-orca-compat-"));
    const orcaDir = path.join(root, "orca-server");
    const binDir = path.join(orcaDir, "bin");
    const dataDir = path.join(root, "data");
    const persistDir = path.join(root, "persist");
    fs.mkdirSync(binDir, { recursive: true });
    fs.mkdirSync(dataDir, { recursive: true });

    const orcaBin = path.join(binDir, "orca-ide");
    const script = `#!/usr/bin/env node
const fs = require("node:fs");
const net = require("node:net");
const path = require("node:path");
const args = process.argv.slice(2);
const dataDir = process.env.ORCA_USER_DATA_PATH;
if (args[0] === "environment" && args[1] === "list") {
  process.stdout.write(JSON.stringify({ ok: true, result: { environments: [] } }) + "\\n");
  process.exit(0);
}
if (args[0] !== "serve") {
  process.stdout.write(JSON.stringify({ ok: true, result: {} }) + "\\n");
  process.exit(0);
}
fs.mkdirSync(dataDir, { recursive: true });
const sockPath = path.join(dataDir, "o-" + process.pid + ".sock");
try { fs.unlinkSync(sockPath); } catch {}
const runtimeId = "rt-compat-" + process.pid;
const authToken = "tok-" + process.pid;
const runs = Array.from({ length: 20 }, (_, i) => ({ id: "run-" + (i + 1), objective: "Obj " + (i + 1), legacy: 0 }));
const dispatched = [];
const server = net.createServer((conn) => {
  let buf = "";
  conn.on("data", (chunk) => {
    buf += chunk.toString("utf8");
    let idx;
    while ((idx = buf.indexOf("\\n")) !== -1) {
      const line = buf.slice(0, idx).trim();
      buf = buf.slice(idx + 1);
      if (!line) continue;
      let msg;
      try { msg = JSON.parse(line); } catch { continue; }
      if (msg.method === "orchestration.taskCancel") {
        conn.write(JSON.stringify({ id: msg.id, ok: false, error: { message: "unknown method: orchestration.taskCancel" }, _meta: { runtimeId } }) + "\\n");
        continue;
      }
      let result = {};
      if (msg.method === "agent.list") result = { agents: [{ orcaSessionId: "sess-1", title: "worker-1", state: "idle" }] };
      else if (msg.method === "repo.list") result = { repos: [] };
      else if (msg.method === "terminal.list") result = { terminals: [{ handle: "portal-custom", title: "AgentOS Portal", worktreePath: process.cwd(), orphaned: false }] };
      else if (msg.method === "ping.pid") result = { pid: process.pid };
      else if (msg.method === "orchestration.runList") result = { runs };
      else if (msg.method === "orchestration.taskList") {
        const rid = msg.params && msg.params.run;
        result = { tasks: [{ id: "task-" + rid, task_title: "Task " + rid, status: "ready", created_by_terminal_handle: "portal-custom" }] };
      } else if (msg.method === "orchestration.dispatch") {
        dispatched.push(msg.params);
        result = { ok: true, count: dispatched.length };
      }
      conn.write(JSON.stringify({ id: msg.id, ok: true, result, _meta: { runtimeId } }) + "\\n");
    }
  });
});
server.listen(sockPath, () => {
  fs.writeFileSync(path.join(dataDir, "orca-runtime.json"), JSON.stringify({ runtimeId, pid: process.pid, authToken, startedAt: Date.now(), transports: [{ kind: "unix", endpoint: sockPath }] }));
  process.stdout.write("orca_server_ready\\n");
});
const shutdown = () => { try { server.close(); } catch {} try { fs.unlinkSync(sockPath); } catch {} process.exit(0); };
process.on("SIGTERM", shutdown);
process.on("SIGINT", shutdown);
`;
    fs.writeFileSync(orcaBin, script, { mode: 0o755 });

    const bridge = createOrcaBridge({
      orcaDir,
      dataDir,
      orcaPersistDir: persistDir,
      tunnel: false,
      autoWatchdog: false,
      maxListedRuns: 50,
    });
    cleanups.push(() => {
      bridge.stop();
      fs.rmSync(root, { recursive: true, force: true });
    });

    await bridge.ensureStarted();
    const st = bridge.status();
    expect(st.orcaVersion).toBeTruthy();
    expect(st.maxListedRuns).toBe(50);

    const { tasks } = await bridge.listAllTasks({ includeCompleted: true });
    expect(tasks.length).toBe(20);
    expect(tasks.some((t: { taskId: string }) => t.taskId === "task-run-20")).toBe(true);
    // Prefix-agnostic terminal handle lookup should label portal-custom as AgentOS Portal
    expect(tasks[0].requestedBy).toBe("AgentOS Portal");

    const dispatchRes = await bridge.dispatchTask({
      taskId: "task-run-1",
      runId: "run-1",
      botId: "sess-1",
    });
    expect(dispatchRes.dispatched).toBe(true);

    await expect(
      bridge.cancelTask({ taskId: "task-run-1", runId: "run-1" })
    ).rejects.toMatchObject({ code: "unsupported" });
  });
});
