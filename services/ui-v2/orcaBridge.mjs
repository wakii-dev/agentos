/**
 * Node.js bridge linking AgentOS UI-V2 directly to the local headless stablyai/orca
 * daemon (`orcad`) over its Unix-socket NDJSON RPC transport.
 *
 * Wire format mirrors `services/api/orca_rpc.py`:
 *   request:  {"id", "authToken", "method", "params", ...envelopeExtra}\n
 *   response: {"id", "ok": true, "result", "_meta": {"runtimeId"}}\n
 */

import { execFile, spawn } from "node:child_process";
import crypto from "node:crypto";
import fs from "node:fs";
import net from "node:net";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { promisify } from "node:util";

const execFileAsync = promisify(execFile);

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const REPO_ROOT = path.resolve(__dirname, "../..");

export const DEFAULT_ORCA_VERSION = String(process.env.ORCA_VERSION || "1.4.324").trim() || "1.4.324";
export const DEFAULT_ORCA_DIR = path.join(REPO_ROOT, ".orca", `orca-server-${DEFAULT_ORCA_VERSION}-linux-x64`);
export const DEFAULT_DATA_DIR = path.join(REPO_ROOT, ".orca", "data");
export const DEFAULT_ORCA_PERSIST_DIR = path.join(REPO_ROOT, ".orca-persist");
export const DEFAULT_CLOUDFLARED_BIN = path.join(REPO_ROOT, ".orca", "bin", "cloudflared");
export const DEFAULT_NGROK_BIN = path.join(REPO_ROOT, ".orca", "bin", "ngrok");
export const DEFAULT_NGROK_DOMAIN = String(process.env.NGROK_DOMAIN || "").trim();
export const DEFAULT_CLAUDE_PERSIST_DIR = path.join(REPO_ROOT, ".claude-config");
export const DEFAULT_TUNNEL_FLAG = path.join(REPO_ROOT, ".orca", "enable-tunnel");
export const DEFAULT_TUNNEL_STATE = path.join(REPO_ROOT, ".orca", "tunnel.json");
export const DEFAULT_TUNNEL_PID = path.join(REPO_ROOT, ".orca", "cloudflared.pid");
export const DEFAULT_TUNNEL_LOG = path.join(REPO_ROOT, ".orca", "cloudflared.log");
export const DEFAULT_NGROK_PID = path.join(REPO_ROOT, ".orca", "ngrok.pid");
export const DEFAULT_NGROK_LOG = path.join(REPO_ROOT, ".orca", "ngrok.log");
export const DEFAULT_ORCAD_LOG = path.join(REPO_ROOT, ".orca", "orcad.log");

function loadRepoDotEnv() {
  try {
    const envPath = path.join(REPO_ROOT, ".env");
    if (!fs.existsSync(envPath)) return;
    const lines = fs.readFileSync(envPath, "utf8").split(/\r?\n/);
    for (const rawLine of lines) {
      const line = rawLine.trim();
      if (!line || line.startsWith("#")) continue;
      const eq = line.indexOf("=");
      if (eq <= 0) continue;
      const key = line.slice(0, eq).trim();
      let val = line.slice(eq + 1).trim();
      if ((val.startsWith('"') && val.endsWith('"')) || (val.startsWith("'") && val.endsWith("'"))) {
        val = val.slice(1, -1);
      }
      if (key && !(process.env[key] || "").trim() && val) {
        process.env[key] = val;
      }
    }
  } catch {
    /* ignore */
  }
}

function isPidAlive(pid) {
  if (!Number.isInteger(pid) || pid <= 0) return false;
  try {
    process.kill(pid, 0);
    return true;
  } catch {
    return false;
  }
}

function readTunnelPid() {
  try {
    const raw = fs.readFileSync(DEFAULT_TUNNEL_PID, "utf8").trim();
    const pid = Number.parseInt(raw, 10);
    return Number.isInteger(pid) && pid > 0 ? pid : null;
  } catch {
    return null;
  }
}

function readTunnelState() {
  try {
    const raw = JSON.parse(fs.readFileSync(DEFAULT_TUNNEL_STATE, "utf8"));
    if (typeof raw?.wsUrl === "string" && raw.wsUrl.startsWith("wss://")) {
      return raw;
    }
    return null;
  } catch {
    return null;
  }
}

function readRuntimeMeta(dataDir) {
  const metaPath = path.join(dataDir, "orca-runtime.json");
  try {
    const raw = JSON.parse(fs.readFileSync(metaPath, "utf8"));
    const unix = (raw.transports || []).find((t) => t.kind === "unix");
    const ws = (raw.transports || []).find((t) => t.kind === "websocket");
    if (!unix?.endpoint || !raw.runtimeId || !raw.authToken) return null;
    return {
      runtimeId: String(raw.runtimeId),
      authToken: String(raw.authToken),
      pid: Number.isInteger(raw.pid) && raw.pid > 0 ? raw.pid : null,
      unixEndpoint: String(unix.endpoint),
      wsEndpoint: ws?.endpoint ? String(ws.endpoint) : null,
    };
  } catch {
    return null;
  }
}

export function createOrcaBridge(opts = {}) {
  loadRepoDotEnv();
  const orcaDir = opts.orcaDir || process.env.ORCA_DIR || DEFAULT_ORCA_DIR;
  const dataDir = opts.dataDir || process.env.ORCA_USER_DATA_PATH || DEFAULT_DATA_DIR;
  const orcaBin = path.join(orcaDir, "bin", "orca-ide");
  const cliFallbackBin = path.join(dataDir, "cli", "bin", "orca-ide");
  const bind = opts.bind || process.env.ORCA_BIND || "127.0.0.1";
  const port = String(opts.port || process.env.ORCA_PORT || "6768");
  const cloudflaredBin = opts.cloudflaredBin || process.env.CLOUDFLARED_BIN || DEFAULT_CLOUDFLARED_BIN;
  const ngrokToken = String(opts.ngrokAuthToken || process.env.NGROK_AUTHTOKEN || "").trim();
  const ngrokDomain = String(
    opts.ngrokDomain ?? (process.env.NGROK_DOMAIN || DEFAULT_NGROK_DOMAIN)
  )
    .trim()
    .replace(/^https?:\/\//i, "")
    .replace(/^wss?:\/\//i, "")
    .replace(/\/+$/, "");
  const maxListedRuns = Math.max(
    16,
    Number(opts.maxListedRuns ?? process.env.ORCA_MAX_RUNS ?? 100) || 100
  );
  let dbSchemaWarned = false;
  const tunnelEnabled = Boolean(
    opts.tunnel ?? (process.env.ORCA_ENABLE_TUNNEL === "1" || fs.existsSync(DEFAULT_TUNNEL_FLAG) || Boolean(ngrokToken))
  );
  const allowPublic = Boolean(
    opts.allowPublic ?? (process.env.ORCA_ALLOW_PUBLIC === "1" || tunnelEnabled || Boolean(ngrokDomain))
  );

  const orcaPersistDir = opts.orcaPersistDir || process.env.ORCA_PERSIST_DIR || DEFAULT_ORCA_PERSIST_DIR;
  const autoWatchdog = opts.autoWatchdog ?? !process.env.VITEST;
  const watchdogIntervalMs = Math.max(
    250,
    Number(opts.watchdogIntervalMs ?? process.env.ORCA_WATCHDOG_INTERVAL_MS ?? 10_000) || 10_000
  );
  const restartBaseDelayMs = Math.max(100, Number(opts.restartBaseDelayMs ?? 1_500) || 1_500);
  const restartMaxDelayMs = Math.max(
    restartBaseDelayMs,
    Number(opts.restartMaxDelayMs ?? 30_000) || 30_000
  );
  const staleHangThreshold = Math.max(1, Number(opts.staleHangThreshold ?? 2) || 2);

  let child = null;
  let tunnelChild = null;
  let tunnelUrl = null;
  let tunnelError = null;
  let ngrokStartingPromise = null;
  let sock = null;
  let buf = "";
  let currentMeta = null;
  let startingPromise = null;
  let provisionPromise = null;
  let persistSyncTimer = null;
  let watchdogTimer = null;
  let watchdogChecking = false;
  let restartTimer = null;
  let restartAttempts = 0;
  let consecutiveProbeFailures = 0;
  let lastHealthOkAt = 0;
  let lastRestartAt = 0;
  let lastExitCode = null;
  let lastWatchdogError = null;
  let ensureStartedRan = false;
  let fallbackModeLogged = false;
  let stopped = false;
  const pending = new Map();

  // Remote environment routing & short TTL caches so UI polling stays responsive
  const sessionEnvMap = new Map();
  const envCache = { ts: 0, promise: null, data: [] };
  const remoteReposCache = new Map(); // envName -> { ts, promise, data }
  const remoteAgentsCache = new Map(); // envName -> { ts, promise, data }
  const remoteRunsCache = new Map(); // envName -> { ts, promise, data }
  const remoteTasksCache = new Map(); // `${envName}:${runId}` -> { ts, promise, data }
  const remoteGatesCache = new Map(); // `${envName}:${runId}` -> { ts, promise, data }
  const remoteDispatchCache = new Map(); // `${envName}:${taskId}` -> { ts, data }
  const portalTerminalCache = new Map(); // envKey ('local' | envName) -> handle
  const envHealthMap = new Map(); // envName -> { online: boolean, error: string | null, checkedAt: number }

  let sqliteModPromise = null;
  async function openOrchestrationDbReadOnly() {
    const dbPath = path.join(dataDir, "orchestration.db");
    if (!fs.existsSync(dbPath)) return null;
    try {
      if (!sqliteModPromise) sqliteModPromise = import("node:sqlite");
      const { DatabaseSync } = await sqliteModPromise;
      return new DatabaseSync(dbPath, { readOnly: true });
    } catch {
      return null;
    }
  }

  async function mapWithConcurrency(items, limit, fn) {
    if (!Array.isArray(items) || items.length === 0) return [];
    const results = new Array(items.length);
    let idx = 0;
    const workers = Array.from({ length: Math.min(Math.max(1, limit), items.length) }, async () => {
      while (idx < items.length) {
        const current = idx++;
        results[current] = await fn(items[current], current);
      }
    });
    await Promise.all(workers);
    return results;
  }

  async function getLocalOrchestrationMeta() {
    const db = await openOrchestrationDbReadOnly();
    if (!db) return { dispatches: new Map(), runCoordinators: new Map() };
    const dispatches = new Map();
    const runCoordinators = new Map();
    try {
      const tableRows = db
        .prepare("SELECT name FROM sqlite_master WHERE type = 'table'")
        .all();
      const tables = new Set(tableRows.map((r) => String(r.name || "")));

      if (tables.has("dispatch_contexts")) {
        try {
          const rows = db
            .prepare(
              "SELECT task_id, run_id, assignee_orca_session_id, assignee_handle, creator_orca_session_id, creator_handle, status, dispatched_at, completed_at, last_failure FROM dispatch_contexts WHERE task_id IS NOT NULL ORDER BY rowid DESC"
            )
            .all();
          for (const r of rows) {
            if (!dispatches.has(r.task_id)) dispatches.set(r.task_id, r);
          }
        } catch (err) {
          if (!dbSchemaWarned) {
            dbSchemaWarned = true;
            console.warn("[agentos:orca] dispatch_contexts schema mismatch:", err?.message || err);
          }
        }
      }

      if (tables.has("run_coordinator_handles")) {
        try {
          const coordRows = db
            .prepare("SELECT run_id, terminal_handle FROM run_coordinator_handles ORDER BY first_bound_at DESC")
            .all();
          for (const r of coordRows) {
            if (!runCoordinators.has(r.run_id)) runCoordinators.set(r.run_id, r.terminal_handle);
          }
        } catch (err) {
          if (!dbSchemaWarned) {
            dbSchemaWarned = true;
            console.warn("[agentos:orca] run_coordinator_handles schema mismatch:", err?.message || err);
          }
        }
      }

      if (tables.has("runs")) {
        try {
          const runRows = db
            .prepare("SELECT id, coordinator_handle FROM runs WHERE legacy = 0 AND coordinator_handle IS NOT NULL")
            .all();
          for (const r of runRows) {
            if (!runCoordinators.has(r.id) && r.coordinator_handle) runCoordinators.set(r.id, r.coordinator_handle);
          }
        } catch (err) {
          if (!dbSchemaWarned) {
            dbSchemaWarned = true;
            console.warn("[agentos:orca] runs schema mismatch:", err?.message || err);
          }
        }
      }
      return { dispatches, runCoordinators };
    } catch (err) {
      if (!dbSchemaWarned) {
        dbSchemaWarned = true;
        console.warn("[agentos:orca] orchestration.db read skipped:", err?.message || err);
      }
      return { dispatches, runCoordinators };
    } finally {
      try {
        db.close();
      } catch {
        /* ignore */
      }
    }
  }

  function resolveCliBin() {
    if (fs.existsSync(orcaBin)) return orcaBin;
    if (fs.existsSync(cliFallbackBin)) return cliFallbackBin;
    return null;
  }

  async function runCliJson(args, timeoutMs = 10_000) {
    const bin = resolveCliBin();
    if (!bin) throw new Error("orca-ide CLI binary not found");
    let stdout = "";
    try {
      const res = await execFileAsync(bin, [...args, "--json"], {
        env: { ...process.env, ORCA_USER_DATA_PATH: dataDir },
        timeout: timeoutMs,
        maxBuffer: 4 * 1024 * 1024,
      });
      stdout = res.stdout || "";
    } catch (execErr) {
      stdout = typeof execErr?.stdout === "string" ? execErr.stdout : "";
      if (!stdout.trim()) throw execErr;
    }
    const parsed = JSON.parse(stdout.trim() || "{}");
    if (parsed && parsed.ok === false) {
      const detail = parsed.error?.data?.nextSteps?.[0] || parsed.error?.message || "orca CLI error";
      const err = new Error(String(detail));
      err.code = parsed.error?.code || "cli_error";
      throw err;
    }
    return parsed?.result ?? parsed;
  }

  async function listEnvironments(force = false) {
    const now = Date.now();
    if (!force && now - envCache.ts < 10_000 && envCache.data) return envCache.data;
    if (envCache.promise) return envCache.promise;
    envCache.promise = runCliJson(["environment", "list"], 5000)
      .then((res) => {
        const list = Array.isArray(res?.environments) ? res.environments : [];
        envCache.data = list;
        envCache.ts = Date.now();
        return list;
      })
      .catch(() => envCache.data || [])
      .finally(() => {
        envCache.promise = null;
      });
    return envCache.promise;
  }

  async function fetchRemoteCached(cacheMap, envName, ttlMs, cliArgs, cacheKey = envName) {
    const now = Date.now();
    let entry = cacheMap.get(cacheKey);
    if (!entry) {
      entry = { ts: 0, promise: null, data: null };
      cacheMap.set(cacheKey, entry);
    }
    if (entry.data !== null && now - entry.ts < ttlMs) return entry.data;
    if (entry.promise) return entry.promise;
    entry.promise = runCliJson([...cliArgs, "--environment", envName], 8000)
      .then((res) => {
        entry.data = res;
        entry.ts = Date.now();
        return res;
      })
      .catch(() => entry.data)
      .finally(() => {
        entry.promise = null;
      });
    return entry.promise;
  }

  let tunnelPollTimer = null;

  function writeTunnelState(httpsUrl) {
    try {
      if (!httpsUrl) {
        if (fs.existsSync(DEFAULT_TUNNEL_STATE)) fs.unlinkSync(DEFAULT_TUNNEL_STATE);
        return;
      }
      const wsUrl = httpsUrl.replace(/^https:\/\//i, "wss://");
      fs.writeFileSync(
        DEFAULT_TUNNEL_STATE,
        JSON.stringify({ httpsUrl, wsUrl, updatedAt: new Date().toISOString() }, null, 2),
        { mode: 0o600 }
      );
    } catch {
      /* non-fatal */
    }
  }

  function clearTunnelPoll() {
    if (tunnelPollTimer) {
      clearInterval(tunnelPollTimer);
      tunnelPollTimer = null;
    }
  }

  function ensureClaudePersistence() {
    if (process.env.VITEST || process.env.ORCA_AUTO_PROVISION === "0") return;
    try {
      const homeDir = os.homedir();
      const persistRoot = DEFAULT_CLAUDE_PERSIST_DIR;
      const persistDotClaude = path.join(persistRoot, "dot-claude");
      const persistClaudeJson = path.join(persistRoot, "claude.json");
      fs.mkdirSync(persistDotClaude, { recursive: true, mode: 0o700 });

      const homeClaudeJson = path.join(homeDir, ".claude.json");
      if (!fs.existsSync(persistClaudeJson)) {
        if (fs.existsSync(homeClaudeJson) && !fs.lstatSync(homeClaudeJson).isSymbolicLink()) {
          fs.copyFileSync(homeClaudeJson, persistClaudeJson);
        } else {
          fs.writeFileSync(persistClaudeJson, "{}\n", { mode: 0o600 });
        }
      }
      if (fs.existsSync(homeClaudeJson)) {
        const st = fs.lstatSync(homeClaudeJson);
        if (!st.isSymbolicLink() || fs.readlinkSync(homeClaudeJson) !== persistClaudeJson) {
          fs.rmSync(homeClaudeJson, { force: true });
          fs.symlinkSync(persistClaudeJson, homeClaudeJson);
        }
      } else {
        fs.symlinkSync(persistClaudeJson, homeClaudeJson);
      }

      const homeDotClaude = path.join(homeDir, ".claude");
      if (fs.existsSync(homeDotClaude)) {
        const st = fs.lstatSync(homeDotClaude);
        if (!st.isSymbolicLink()) {
          fs.cpSync(homeDotClaude, persistDotClaude, { recursive: true, force: false });
          fs.rmSync(homeDotClaude, { recursive: true, force: true });
          fs.symlinkSync(persistDotClaude, homeDotClaude);
        } else if (fs.readlinkSync(homeDotClaude) !== persistDotClaude) {
          fs.rmSync(homeDotClaude, { force: true });
          fs.symlinkSync(persistDotClaude, homeDotClaude);
        }
      } else {
        fs.symlinkSync(persistDotClaude, homeDotClaude);
      }
    } catch (err) {
      console.warn(`[agentos:claude] persistence setup warning: ${err?.message || err}`);
    }
  }

  let claudeInstallPromise = null;
  async function ensureClaudeCodeInstalled() {
    if (process.env.VITEST || process.env.ORCA_AUTO_PROVISION === "0") return false;
    if (claudeInstallPromise) return claudeInstallPromise;
    claudeInstallPromise = (async () => {
      ensureClaudePersistence();
      const npmGlobalDir = path.join(DEFAULT_CLAUDE_PERSIST_DIR, "npm-global");
      const claudeBinDir = path.join(npmGlobalDir, "bin");
      const persistedClaudeBin = path.join(claudeBinDir, "claude");
      const homeLocalBin = path.join(os.homedir(), ".local", "bin");

      const ensurePathAndSymlink = () => {
        if (!String(process.env.PATH || "").includes(claudeBinDir)) {
          process.env.PATH = `${claudeBinDir}:${homeLocalBin}:${process.env.PATH || ""}`;
        }
        try {
          if (fs.existsSync(persistedClaudeBin)) {
            fs.mkdirSync(homeLocalBin, { recursive: true });
            const linkTarget = path.join(homeLocalBin, "claude");
            if (fs.existsSync(linkTarget)) {
              const st = fs.lstatSync(linkTarget);
              if (!st.isSymbolicLink() || fs.readlinkSync(linkTarget) !== persistedClaudeBin) {
                fs.rmSync(linkTarget, { force: true });
                fs.symlinkSync(persistedClaudeBin, linkTarget);
              }
            } else {
              fs.symlinkSync(persistedClaudeBin, linkTarget);
            }
          }
        } catch {
          /* non-fatal */
        }
      };

      ensurePathAndSymlink();
      if (fs.existsSync(persistedClaudeBin)) return true;
      try {
        await execFileAsync("bash", ["-lc", "command -v claude"], { timeout: 3000 });
        return true;
      } catch {
        /* claude missing — install into persisted user-writable prefix */
      }
      try {
        fs.mkdirSync(npmGlobalDir, { recursive: true });
        console.log("[agentos:claude] installing @anthropic-ai/claude-code into .claude-config/npm-global...");
        await execFileAsync(
          "npm",
          ["install", "-g", "--prefix", npmGlobalDir, "@anthropic-ai/claude-code"],
          { timeout: 120_000 }
        );
        ensurePathAndSymlink();
        console.log("[agentos:claude] @anthropic-ai/claude-code ready");
        return true;
      } catch (err) {
        console.warn(`[agentos:claude] auto-install skipped/failed: ${err?.message || err}`);
        return false;
      }
    })();
    return claudeInstallPromise;
  }

  function readNgrokPid() {
    try {
      const raw = fs.readFileSync(DEFAULT_NGROK_PID, "utf8").trim();
      const pid = Number.parseInt(raw, 10);
      return Number.isInteger(pid) && pid > 0 ? pid : null;
    } catch {
      return null;
    }
  }

  async function ensureNgrokBinary() {
    if (fs.existsSync(DEFAULT_NGROK_BIN)) return DEFAULT_NGROK_BIN;
    const binDir = path.dirname(DEFAULT_NGROK_BIN);
    fs.mkdirSync(binDir, { recursive: true });
    console.log("[agentos:orca] downloading ngrok v3 CLI to .orca/bin/ngrok...");
    const tmpArchive = path.join(binDir, `.ngrok-${process.pid}-${Date.now()}.tgz`);
    const tmpExtract = path.join(binDir, `.ngrok-extract-${process.pid}-${Date.now()}`);
    try {
      fs.mkdirSync(tmpExtract, { recursive: true });
      await execFileAsync(
        "curl",
        [
          "-fsSL",
          "--retry",
          "3",
          "--retry-delay",
          "1",
          "--connect-timeout",
          "15",
          "--max-time",
          "60",
          "-o",
          tmpArchive,
          "https://bin.equinox.io/c/bNyj1mQVY4c/ngrok-v3-stable-linux-amd64.tgz",
        ],
        { timeout: 65_000 }
      );
      await execFileAsync("tar", ["-xzf", tmpArchive, "-C", tmpExtract], { timeout: 20_000 });
      const extracted = path.join(tmpExtract, "ngrok");
      fs.chmodSync(extracted, 0o755);
      fs.renameSync(extracted, DEFAULT_NGROK_BIN);
    } finally {
      fs.rmSync(tmpArchive, { force: true });
      fs.rmSync(tmpExtract, { recursive: true, force: true });
    }
    return DEFAULT_NGROK_BIN;
  }

  function parseNgrokLogStatus(logText) {
    let url = null;
    let errMsg = null;
    let started = false;
    for (const line of String(logText || "").split(/\r?\n/)) {
      const trimmed = line.trim();
      if (!trimmed) continue;
      try {
        const entry = JSON.parse(trimmed);
        if (entry.msg === "started tunnel" && typeof entry.url === "string" && entry.url.startsWith("https://")) {
          url = entry.url;
          started = true;
          errMsg = null;
        }
        if ((entry.lvl === "eror" || entry.lvl === "crit") && (entry.err || entry.msg)) {
          errMsg = String(entry.err || entry.msg).slice(0, 260);
        }
      } catch {
        const m = trimmed.match(/https:\/\/[a-z0-9.-]+\.ngrok(?:-free)?\.(?:app|io|dev)/i);
        if (m) {
          url = m[0];
          started = true;
        }
      }
    }
    return { started, url, errMsg };
  }

  async function startNgrokTunnel() {
    if (ngrokStartingPromise) return ngrokStartingPromise;
    ngrokStartingPromise = (async () => {
      const existingPid = readNgrokPid();
      const existingState = readTunnelState();
      const expectedWs = ngrokDomain ? `wss://${ngrokDomain}` : null;
      if (existingPid && isPidAlive(existingPid) && existingState?.wsUrl) {
        if (!expectedWs || existingState.wsUrl === expectedWs) {
          tunnelUrl = existingState.wsUrl;
          tunnelError = null;
          return true;
        }
        try {
          process.kill(existingPid, "SIGTERM");
        } catch {
          /* ignore */
        }
      }

      const ngrokBin = await ensureNgrokBinary();
      fs.mkdirSync(path.dirname(DEFAULT_NGROK_LOG), { recursive: true });
      writeTunnelState(null);
      tunnelUrl = null;
      tunnelError = null;

      const args = ["http", `http://127.0.0.1:${port}`, "--log=stdout", "--log-format=json"];
      if (ngrokDomain) args.push("--domain", ngrokDomain);

      // Strip sandbox proxy env vars to avoid ERR_NGROK_9009 on free ngrok accounts
      const cleanEnv = { ...process.env, NGROK_AUTHTOKEN: ngrokToken };
      for (const k of ["HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy", "ALL_PROXY", "all_proxy"]) {
        delete cleanEnv[k];
      }

      console.log(
        `[agentos:orca] starting ngrok tunnel -> http://127.0.0.1:${port}${ngrokDomain ? ` (${ngrokDomain})` : ""}...`
      );
      const logFd = fs.openSync(DEFAULT_NGROK_LOG, "w", 0o600);
      const nProc = spawn(ngrokBin, args, {
        env: cleanEnv,
        stdio: ["ignore", logFd, logFd],
        detached: true,
      });
      fs.closeSync(logFd);
      tunnelChild = nProc;
      try {
        fs.writeFileSync(DEFAULT_NGROK_PID, String(nProc.pid || ""), { mode: 0o600 });
      } catch {
        /* non-fatal */
      }
      nProc.on("exit", (code) => {
        if (tunnelChild === nProc) tunnelChild = null;
        try {
          const logText = fs.readFileSync(DEFAULT_NGROK_LOG, "utf8");
          const parsed = parseNgrokLogStatus(logText);
          if (parsed.errMsg) tunnelError = parsed.errMsg;
          else if (code && code !== 0 && !tunnelError) tunnelError = `ngrok exited with code ${code}`;
        } catch {
          /* ignore */
        }
        tunnelUrl = null;
        writeTunnelState(null);
        try {
          if (fs.existsSync(DEFAULT_NGROK_PID)) fs.unlinkSync(DEFAULT_NGROK_PID);
        } catch {
          /* ignore */
        }
      });
      nProc.unref();

      const deadline = Date.now() + 10_000;
      while (!stopped && Date.now() < deadline) {
        try {
          const logText = fs.readFileSync(DEFAULT_NGROK_LOG, "utf8");
          const parsed = parseNgrokLogStatus(logText);
          if (parsed.started && parsed.url) {
            const httpsUrl = parsed.url;
            tunnelUrl = httpsUrl.replace(/^https:\/\//i, "wss://");
            tunnelError = null;
            writeTunnelState(httpsUrl);
            console.log(`[agentos:orca] ngrok tunnel ready: ${tunnelUrl}`);
            return true;
          }
          if (parsed.errMsg && !isPidAlive(nProc.pid)) {
            tunnelError = parsed.errMsg;
            console.warn(`[agentos:orca] ngrok tunnel failed: ${tunnelError}`);
            return false;
          }
        } catch {
          /* wait for log */
        }
        if (!isPidAlive(nProc.pid)) {
          tunnelError = tunnelError || "ngrok process exited unexpectedly";
          return false;
        }
        await new Promise((r) => setTimeout(r, 250));
      }
      if (!tunnelUrl && !tunnelError) {
        tunnelError = "ngrok timed out waiting for tunnel URL (check .orca/ngrok.log)";
      }
      return Boolean(tunnelUrl);
    })();
    try {
      return await ngrokStartingPromise;
    } finally {
      ngrokStartingPromise = null;
    }
  }

  function ensureTunnelStarted() {
    if (stopped) return;
    if (!tunnelEnabled) {
      if (ngrokDomain && !ngrokToken) {
        tunnelError = "NGROK_AUTHTOKEN is not set — cannot start ngrok tunnel";
      }
      return;
    }
    if (ngrokToken) {
      const existingPid = readNgrokPid();
      if (tunnelChild || (existingPid && isPidAlive(existingPid) && readTunnelState()?.wsUrl)) {
        if (!tunnelUrl) tunnelUrl = readTunnelState()?.wsUrl || null;
        return;
      }
      void startNgrokTunnel().catch((err) => {
        tunnelError = err?.message || String(err);
        console.warn(`[agentos:orca] ngrok start failed: ${tunnelError}`);
      });
      return;
    }
    const existingPid = readTunnelPid();
    const existingState = readTunnelState();
    if (existingPid && isPidAlive(existingPid)) {
      if (existingState?.wsUrl) {
        tunnelUrl = existingState.wsUrl;
        return;
      }
    }
    if (tunnelChild) return;
    if (!fs.existsSync(cloudflaredBin)) {
      console.warn(`[agentos:orca] cloudflared not found at ${cloudflaredBin}`);
      return;
    }
    console.log(`[agentos:orca] starting persistent cloudflared quick tunnel -> http://127.0.0.1:${port}...`);
    fs.mkdirSync(path.dirname(DEFAULT_TUNNEL_LOG), { recursive: true });
    writeTunnelState(null);
    const logFd = fs.openSync(DEFAULT_TUNNEL_LOG, "w", 0o600);
    const tProc = spawn(
      cloudflaredBin,
      ["tunnel", "--url", `http://127.0.0.1:${port}`, "--protocol", "http2", "--no-autoupdate"],
      { stdio: ["ignore", logFd, logFd], detached: true }
    );
    fs.closeSync(logFd);
    tunnelChild = tProc;
    try {
      fs.writeFileSync(DEFAULT_TUNNEL_PID, String(tProc.pid || ""), { mode: 0o600 });
    } catch {
      /* non-fatal */
    }
    tProc.unref();

    clearTunnelPoll();
    const deadline = Date.now() + 25_000;
    tunnelPollTimer = setInterval(() => {
      if (stopped || Date.now() > deadline) {
        clearTunnelPoll();
        return;
      }
      try {
        const text = fs.readFileSync(DEFAULT_TUNNEL_LOG, "utf8");
        const m = text.match(/https:\/\/([a-z0-9-]+\.trycloudflare\.com)/i);
        if (m) {
          const httpsUrl = `https://${m[1]}`;
          tunnelUrl = `wss://${m[1]}`;
          writeTunnelState(httpsUrl);
          console.log(`[agentos:orca] cloudflared tunnel ready: ${tunnelUrl}`);
          clearTunnelPoll();
        }
      } catch {
        /* wait for log flush */
      }
    }, 300);
  }

  const PERSIST_FILES = [
    "orca-e2ee-keypair.json",
    "orca-devices.json",
    "orca-environments.json",
    "host-installation.json",
    "orca-profile-index.json",
    "agent-session-authority.key",
    "orca-secret-protection.json",
    "orca-stats.json",
    "orca-usage-worktree-history.json",
    "codex-pane-accounts.json",
    "orchestration.db",
    "orchestration.db-wal",
    "orchestration.db-shm",
    "agent-session-domain.db",
    "agent-session-domain.db-wal",
    "agent-session-domain.db-shm",
  ];
  const PERSIST_DIRS = ["profiles", "codex-runtime-home", "claude-agent-view"];

  function restoreOrcaPersistState() {
    if (process.env.VITEST || process.env.ORCA_AUTO_PROVISION === "0") return;
    try {
      if (!fs.existsSync(orcaPersistDir)) return;
      fs.mkdirSync(dataDir, { recursive: true, mode: 0o700 });
      let restoredCount = 0;
      for (const file of PERSIST_FILES) {
        const src = path.join(orcaPersistDir, file);
        const dst = path.join(dataDir, file);
        if (fs.existsSync(src) && !fs.existsSync(dst)) {
          fs.copyFileSync(src, dst);
          restoredCount += 1;
        }
      }
      for (const dir of PERSIST_DIRS) {
        const src = path.join(orcaPersistDir, dir);
        const dst = path.join(dataDir, dir);
        if (fs.existsSync(src) && !fs.existsSync(dst)) {
          fs.cpSync(src, dst, { recursive: true });
          restoredCount += 1;
        }
      }
      if (restoredCount > 0) {
        console.log(`[agentos:orca] restored ${restoredCount} persisted identity/state entries from .orca-persist`);
      }
    } catch (err) {
      console.warn(`[agentos:orca] persist restore warning: ${err?.message || err}`);
    }
  }

  function syncOrcaPersistState() {
    if (process.env.VITEST || process.env.ORCA_AUTO_PROVISION === "0") return;
    try {
      if (!fs.existsSync(dataDir)) return;
      fs.mkdirSync(orcaPersistDir, { recursive: true, mode: 0o700 });
      for (const file of PERSIST_FILES) {
        const src = path.join(dataDir, file);
        const dst = path.join(orcaPersistDir, file);
        if (fs.existsSync(src)) {
          const tmp = `${dst}.tmp-${process.pid}`;
          fs.copyFileSync(src, tmp);
          fs.renameSync(tmp, dst);
        }
      }
      for (const dir of PERSIST_DIRS) {
        const src = path.join(dataDir, dir);
        const dst = path.join(orcaPersistDir, dir);
        if (fs.existsSync(src)) {
          fs.cpSync(src, dst, { recursive: true, force: true });
        }
      }
    } catch (err) {
      console.warn(`[agentos:orca] persist sync warning: ${err?.message || err}`);
    }
  }

  function ensurePersistSyncLoop() {
    if (persistSyncTimer || process.env.VITEST || process.env.ORCA_AUTO_PROVISION === "0") return;
    syncOrcaPersistState();
    persistSyncTimer = setInterval(() => {
      syncOrcaPersistState();
    }, 15_000);
    persistSyncTimer.unref?.();
  }

  function failAll(err) {
    for (const entry of pending.values()) {
      clearTimeout(entry.timer);
      entry.reject(err);
    }
    pending.clear();
  }

  function resetSocket() {
    if (sock) {
      sock.removeAllListeners();
      sock.destroy();
      sock = null;
    }
    currentMeta = null;
    buf = "";
  }

  function onLine(line) {
    if (!line.trim()) return;
    let msg;
    try {
      msg = JSON.parse(line);
    } catch {
      return;
    }
    if (!msg || typeof msg !== "object" || msg._keepalive) return;
    const entry = typeof msg.id === "string" ? pending.get(msg.id) : null;
    if (!entry) return;
    pending.delete(msg.id);
    clearTimeout(entry.timer);
    if (msg._meta?.runtimeId && currentMeta && msg._meta.runtimeId !== currentMeta.runtimeId) {
      entry.reject(new Error(`runtimeId mismatch: ${msg._meta.runtimeId} != ${currentMeta.runtimeId}`));
      return;
    }
    if (msg.ok === true) {
      entry.resolve(msg.result);
    } else if (msg.ok === false) {
      const e = new Error(msg.error?.message || "orca runtime error");
      e.code = msg.error?.code || "runtime_error";
      entry.reject(e);
    } else {
      entry.reject(new Error("malformed orca RPC envelope"));
    }
  }

  function ensureSocket(meta) {
    if (sock && !sock.destroyed && currentMeta?.runtimeId === meta.runtimeId && currentMeta?.unixEndpoint === meta.unixEndpoint) {
      return Promise.resolve(sock);
    }
    resetSocket();
    currentMeta = meta;
    return new Promise((resolve, reject) => {
      const s = net.createConnection(meta.unixEndpoint);
      const onConnect = () => {
        s.off("error", onInitErr);
        sock = s;
        s.on("data", (chunk) => {
          buf += chunk.toString("utf8");
          let idx;
          while ((idx = buf.indexOf("\n")) !== -1) {
            const line = buf.slice(0, idx);
            buf = buf.slice(idx + 1);
            onLine(line);
          }
        });
        s.on("close", () => {
          if (sock === s) {
            failAll(new Error("orca socket closed"));
            resetSocket();
          }
        });
        s.on("error", (err) => {
          if (sock === s) {
            failAll(err);
            resetSocket();
          }
        });
        resolve(s);
      };
      const onInitErr = (err) => {
        s.destroy();
        reject(err);
      };
      s.once("connect", onConnect);
      s.once("error", onInitErr);
    });
  }

  async function callOnce(method, params = {}, options = {}) {
    const timeoutMs = options.timeoutMs ?? 8000;
    const envelopeExtra = options.envelopeExtra || null;
    const meta = readRuntimeMeta(dataDir);
    if (!meta) throw new Error("orca-runtime.json not found — orcad is not running");
    const s = await ensureSocket(meta);
    const id = crypto.randomUUID();
    const payload = {
      id,
      authToken: meta.authToken,
      method,
      params,
      ...(envelopeExtra || {}),
    };
    return new Promise((resolve, reject) => {
      const timer = setTimeout(() => {
        pending.delete(id);
        reject(new Error(`orca call ${method} timed out after ${timeoutMs}ms`));
      }, timeoutMs);
      pending.set(id, { resolve, reject, timer });
      s.write(JSON.stringify(payload) + "\n", (err) => {
        if (err) {
          pending.delete(id);
          clearTimeout(timer);
          reject(err);
        }
      });
    });
  }

  async function call(method, params = {}, options = {}) {
    try {
      return await callOnce(method, params, options);
    } catch (err) {
      const canRecover = options.autoRecover !== false && ensureStartedRan && !stopped;
      const msg = String(err?.message || "");
      const isConnErr =
        msg.includes("orca-runtime.json not found") ||
        err?.code === "ENOENT" ||
        err?.code === "ECONNREFUSED" ||
        err?.code === "ECONNRESET" ||
        err?.code === "EPIPE" ||
        msg.includes("orca socket closed");
      if (!canRecover || !isConnErr) {
        throw err;
      }
      resetSocket();
      const recovered = await ensureStarted().catch(() => false);
      if (!recovered) {
        throw err;
      }
      return await callOnce(method, params, { ...options, autoRecover: false });
    }
  }

  async function probeAlive() {
    const meta = readRuntimeMeta(dataDir);
    if (!meta) return false;
    if (meta.pid && !isPidAlive(meta.pid)) {
      resetSocket();
      return false;
    }
    try {
      await call("agent.list", {}, { timeoutMs: 2500, autoRecover: false });
      consecutiveProbeFailures = 0;
      lastHealthOkAt = Date.now();
      return true;
    } catch {
      resetSocket();
      return false;
    }
  }

  async function ensureDefaultReposRegistered() {
    try {
      const listed = await call("repo.list", {}, { timeoutMs: 4000 });
      const existingPaths = new Set((listed?.repos || []).map((r) => r.path));
      const candidates = [REPO_ROOT];
      const projectsDir = path.join(REPO_ROOT, "projects");
      if (fs.existsSync(projectsDir)) {
        for (const entry of fs.readdirSync(projectsDir, { withFileTypes: true })) {
          if (entry.isDirectory()) candidates.push(path.join(projectsDir, entry.name));
        }
      }
      for (const repoPath of candidates) {
        if (!existingPaths.has(repoPath)) {
          const kind = fs.existsSync(path.join(repoPath, ".git")) ? "git" : "folder";
          await call("repo.add", { path: repoPath, kind }, { timeoutMs: 5000 }).catch(() => {});
        }
      }
      const termList = await call("terminal.list", {}, { timeoutMs: 4000 }).catch(() => null);
      const activeTerms = (termList?.terminals || []).filter((t) => !t?.orphaned);
      for (const repoPath of candidates) {
        if (!activeTerms.some((t) => t.worktreePath === repoPath)) {
          const title = repoPath === REPO_ROOT ? "AgentOS Portal" : `${path.basename(repoPath)} agent`;
          await call("terminal.create", { title, worktree: repoPath }, { timeoutMs: 5000 }).catch(() => {});
        }
      }
    } catch {
      /* non-fatal: user can add repos manually */
    }
  }

  function clearRestartTimer() {
    if (restartTimer) {
      clearTimeout(restartTimer);
      restartTimer = null;
    }
  }

  function terminateHungRuntimeIfNeeded(meta) {
    if (consecutiveProbeFailures < staleHangThreshold) return;
    if (child && !child.killed) {
      console.warn(`[agentos:orca] terminating unresponsive orcad child (pid=${child.pid ?? "unknown"})`);
      try {
        child.kill("SIGTERM");
      } catch {
        /* ignore */
      }
      child = null;
    } else if (meta?.pid && isPidAlive(meta.pid)) {
      console.warn(`[agentos:orca] terminating unresponsive detached orcad (pid=${meta.pid})`);
      try {
        process.kill(meta.pid, "SIGTERM");
      } catch {
        /* ignore */
      }
    }
  }

  function scheduleRestart(reason) {
    if (stopped || !autoWatchdog || restartTimer || startingPromise) return;
    if (!fs.existsSync(orcaBin) && process.env.ORCA_AUTO_PROVISION === "0") return;
    restartAttempts += 1;
    const exp = Math.min(restartAttempts - 1, 4);
    const delayMs = Math.min(restartMaxDelayMs, restartBaseDelayMs * Math.pow(2, exp));
    lastWatchdogError = reason || "orcad disconnected";
    console.warn(
      `[agentos:orca] scheduling orcad auto-restart in ${delayMs}ms (attempt ${restartAttempts}: ${lastWatchdogError})`
    );
    restartTimer = setTimeout(async () => {
      restartTimer = null;
      if (stopped) return;
      lastRestartAt = Date.now();
      const ok = await ensureStarted().catch((err) => {
        lastWatchdogError = err?.message || String(err);
        return false;
      });
      if (!ok && !stopped) {
        scheduleRestart(lastWatchdogError || "auto-restart probe failed");
      }
    }, delayMs);
    restartTimer.unref?.();
  }

  async function checkHealthAndRecover() {
    if (stopped || watchdogChecking || startingPromise) return false;
    watchdogChecking = true;
    try {
      const alive = await probeAlive();
      if (alive) {
        restartAttempts = 0;
        consecutiveProbeFailures = 0;
        lastWatchdogError = null;
        ensureTunnelStarted();
        return true;
      }
      if (!fs.existsSync(orcaBin) && process.env.ORCA_AUTO_PROVISION === "0") {
        return false;
      }
      consecutiveProbeFailures += 1;
      lastWatchdogError = "probeAlive failed";
      const staleMeta = readRuntimeMeta(dataDir);
      terminateHungRuntimeIfNeeded(staleMeta);
      if (!stopped && !startingPromise) {
        console.warn("[agentos:orca] watchdog detected dead or unresponsive orcad — attempting auto-restart...");
        lastRestartAt = Date.now();
        const recovered = await ensureStarted().catch((err) => {
          lastWatchdogError = err?.message || String(err);
          return false;
        });
        if (recovered) {
          restartAttempts = 0;
          consecutiveProbeFailures = 0;
          lastWatchdogError = null;
          return true;
        }
        scheduleRestart(lastWatchdogError || "watchdog recovery failed");
      }
      return false;
    } finally {
      watchdogChecking = false;
    }
  }

  function ensureWatchdogLoop() {
    if (!autoWatchdog || watchdogTimer || stopped) return;
    watchdogTimer = setInterval(() => {
      void checkHealthAndRecover();
    }, watchdogIntervalMs);
    watchdogTimer.unref?.();
  }

  function triggerRecovery() {
    if (stopped || startingPromise || restartTimer) return;
    if (!fs.existsSync(orcaBin) && process.env.ORCA_AUTO_PROVISION === "0") return;
    void checkHealthAndRecover();
  }

  async function ensureOrcaBinaryProvisioned() {
    if (fs.existsSync(orcaBin)) return true;
    const canAutoProvision =
      process.platform === "linux" &&
      process.arch === "x64" &&
      process.env.ORCA_AUTO_PROVISION !== "0" &&
      !process.env.VITEST;
    if (!canAutoProvision || opts.orcaDir || process.env.ORCA_DIR) {
      return false;
    }
    if (provisionPromise) return provisionPromise;

    provisionPromise = (async () => {
      const baseDir = path.dirname(orcaDir);
      const binParent = path.join(baseDir, "bin");
      fs.mkdirSync(binParent, { recursive: true });
      fs.mkdirSync(dataDir, { recursive: true, mode: 0o700 });

      const lockFile = path.join(baseDir, ".provision.lock");
      let lockFd = null;
      const lockDeadline = Date.now() + 90_000;
      while (!stopped && Date.now() < lockDeadline) {
        if (fs.existsSync(orcaBin)) return true;
        try {
          lockFd = fs.openSync(lockFile, "wx", 0o600);
          fs.writeFileSync(lockFd, `${process.pid}\n`);
          break;
        } catch (err) {
          if (err?.code !== "EEXIST") break;
          try {
            const st = fs.statSync(lockFile);
            if (Date.now() - st.mtimeMs > 180_000) {
              fs.rmSync(lockFile, { force: true });
              continue;
            }
          } catch {
            continue;
          }
          await new Promise((r) => setTimeout(r, 250));
        }
      }

      if (fs.existsSync(orcaBin)) {
        if (lockFd !== null) {
          try {
            fs.closeSync(lockFd);
          } catch {
            /* ignore */
          }
          fs.rmSync(lockFile, { force: true });
        }
        return true;
      }

      const tmpArchive = path.join(baseDir, `.orca-server-${process.pid}-${Date.now()}.tar.gz`);
      const tmpExtract = path.join(baseDir, `.orca-extract-${process.pid}-${Date.now()}`);
      try {
        console.log(`[agentos:orca] orca binary missing after container reset — downloading v${DEFAULT_ORCA_VERSION}...`);
        await execFileAsync(
          "curl",
          [
            "-fsSL",
            "--retry",
            "3",
            "--retry-delay",
            "2",
            "--connect-timeout",
            "15",
            "--max-time",
            "180",
            "-o",
            tmpArchive,
            `https://github.com/stablyai/orca/releases/download/v${DEFAULT_ORCA_VERSION}/orca-server-linux-x64.tar.gz`,
          ],
          { timeout: 190_000 }
        );
        fs.mkdirSync(tmpExtract, { recursive: true });
        await execFileAsync("tar", ["-xzf", tmpArchive, "-C", tmpExtract], { timeout: 60_000 });

        const extractedDir = path.join(tmpExtract, path.basename(orcaDir));
        const srcDir = fs.existsSync(extractedDir)
          ? extractedDir
          : fs
              .readdirSync(tmpExtract, { withFileTypes: true })
              .filter((e) => e.isDirectory())
              .map((e) => path.join(tmpExtract, e.name))[0];
        if (!srcDir || !fs.existsSync(path.join(srcDir, "bin", "orca-ide"))) {
          throw new Error("extracted archive missing bin/orca-ide");
        }
        if (!fs.existsSync(orcaBin)) {
          fs.rmSync(orcaDir, { recursive: true, force: true });
          fs.renameSync(srcDir, orcaDir);
        }

        if (!fs.existsSync(cloudflaredBin)) {
          const tmpCf = `${cloudflaredBin}.tmp-${process.pid}-${Date.now()}`;
          await execFileAsync(
            "curl",
            [
              "-fsSL",
              "--retry",
              "2",
              "--connect-timeout",
              "15",
              "--max-time",
              "90",
              "-o",
              tmpCf,
              "https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-amd64",
            ],
            { timeout: 95_000 }
          )
            .then(() => {
              fs.chmodSync(tmpCf, 0o755);
              if (!fs.existsSync(cloudflaredBin)) fs.renameSync(tmpCf, cloudflaredBin);
              else fs.rmSync(tmpCf, { force: true });
            })
            .catch(() => {
              fs.rmSync(tmpCf, { force: true });
            });
        }
        return fs.existsSync(orcaBin);
      } catch (err) {
        console.warn(`[agentos:orca] auto-provision failed: ${err?.message || err}`);
        return false;
      } finally {
        fs.rmSync(tmpArchive, { force: true });
        fs.rmSync(tmpExtract, { recursive: true, force: true });
        if (lockFd !== null) {
          try {
            fs.closeSync(lockFd);
          } catch {
            /* ignore */
          }
          fs.rmSync(lockFile, { force: true });
        }
      }
    })();

    try {
      return await provisionPromise;
    } finally {
      provisionPromise = null;
    }
  }

  async function ensureStarted() {
    if (stopped) return false;
    ensureStartedRan = true;
    await ensureClaudeCodeInstalled();
    if (await probeAlive()) {
      ensureWatchdogLoop();
      restartAttempts = 0;
      consecutiveProbeFailures = 0;
      lastWatchdogError = null;
      clearRestartTimer();
      await ensureDefaultReposRegistered();
      ensurePersistSyncLoop();
      ensureTunnelStarted();
      return true;
    }
    if (startingPromise) return startingPromise;
    if (!fs.existsSync(orcaBin)) {
      await ensureOrcaBinaryProvisioned();
      if (!fs.existsSync(orcaBin)) {
        if (!fallbackModeLogged) {
          fallbackModeLogged = true;
          console.log(`[agentos:orca] binary not found at ${orcaBin} — using fallback mode`);
        }
        return false;
      }
    }
    ensureWatchdogLoop();

    startingPromise = (async () => {
      fs.mkdirSync(dataDir, { recursive: true, mode: 0o700 });
      restoreOrcaPersistState();
      try {
        const cjsJson = JSON.stringify({ type: "commonjs" }, null, 2);
        const parentPkg = path.join(path.dirname(orcaDir), "package.json");
        const dirPkg = path.join(orcaDir, "package.json");
        if (!fs.existsSync(parentPkg)) fs.writeFileSync(parentPkg, cjsJson);
        if (!fs.existsSync(dirPkg)) fs.writeFileSync(dirPkg, cjsJson);
      } catch {
        /* ignore */
      }
      const args = ["serve", "--bind", bind, "--port", port];
      if (allowPublic) args.push("--allow-public");
      if (ngrokDomain) args.push("--pairing-address", `wss://${ngrokDomain}`);
      console.log(
        `[agentos:orca] starting headless orcad on ws://${bind}:${port}${ngrokDomain ? ` (advertised wss://${ngrokDomain})` : allowPublic ? " (allow-public)" : ""}...`
      );
      let proc;
      if (tunnelEnabled) {
        const logFd = fs.openSync(DEFAULT_ORCAD_LOG, "w", 0o600);
        proc = spawn(orcaBin, args, {
          env: {
            ...process.env,
            ORCA_SERVE_RUNTIME: "orcad",
            ORCA_USER_DATA_PATH: dataDir,
          },
          stdio: ["ignore", logFd, logFd],
          detached: true,
        });
        fs.closeSync(logFd);
        proc.unref();
      } else {
        proc = spawn(orcaBin, args, {
          env: {
            ...process.env,
            ORCA_SERVE_RUNTIME: "orcad",
            ORCA_USER_DATA_PATH: dataDir,
          },
          stdio: ["ignore", "pipe", "pipe"],
        });
        proc.stdout?.on("data", (d) => {
          const text = d.toString("utf8").trim();
          if (text && (text.includes("orca_server_ready") || text.includes("running on orcad"))) {
            console.log(`[agentos:orca] ${text.slice(0, 200)}`);
          }
        });
        let providerFailBuf = "";
        proc.stderr?.on("data", (d) => {
          const text = d.toString("utf8").trim();
          if (!text) return;
          if (text.includes("relay offline") || text.includes("old chat journal: absent")) {
            return;
          }
          if (providerFailBuf || text.includes("provider-open-failed")) {
            providerFailBuf += (providerFailBuf ? "\n" : "") + text;
            if (text.includes("}") || providerFailBuf.length > 2000) {
              const full = providerFailBuf;
              providerFailBuf = "";
              if (full.includes("notSignedIn") || full.includes("not signed in")) {
                console.log("[agentos:orca] Agent session could not start: CLI provider is not signed in (sign in via Claude CLI or set ANTHROPIC_API_KEY).");
              } else {
                const oneLine = full.replace(/\s+/g, " ").slice(0, 240);
                console.warn(`[agentos:orca] ${oneLine}`);
              }
            }
            return;
          }
          console.warn(`[agentos:orca] ${text.slice(0, 240)}`);
        });
      }
      child = proc;
      proc.on("exit", (code, signal) => {
        if (child === proc) child = null;
        lastExitCode = code ?? signal ?? null;
        resetSocket();
        if (!stopped) {
          console.warn(`[agentos:orca] orcad exited with code=${code} signal=${signal}`);
          if (autoWatchdog && ensureStartedRan && !startingPromise) {
            scheduleRestart(`orcad exited (code=${code ?? "null"}, signal=${signal ?? "null"})`);
          }
        }
      });

      const deadline = Date.now() + 20_000;
      while (Date.now() < deadline && !stopped && child) {
        if (await probeAlive()) {
          restartAttempts = 0;
          consecutiveProbeFailures = 0;
          lastWatchdogError = null;
          clearRestartTimer();
          await ensureDefaultReposRegistered();
          console.log("[agentos:orca] connected to live orcad RPC");
          ensurePersistSyncLoop();
          ensureTunnelStarted();
          return true;
        }
        await new Promise((r) => setTimeout(r, 400));
      }
      return false;
    })();

    try {
      const ok = await startingPromise;
      startingPromise = null;
      if (!ok && !stopped && autoWatchdog) {
        scheduleRestart(lastWatchdogError || "orcad startup probe did not become ready");
      }
      return ok;
    } finally {
      startingPromise = null;
    }
  }

  async function listAllRepos() {
    const out = [];
    try {
      const localRes = await call("repo.list", {}, { timeoutMs: 4000 });
      for (const r of localRes?.repos || []) {
        out.push({ ...r, _env: null });
      }
    } catch {
      /* local unreachable */
    }
    const envs = await listEnvironments();
    const remoteResults = await Promise.all(
      envs.map(async (env) => {
        try {
          const res = await runCliJson(["repo", "list", "--environment", env.name], 6000);
          return (res?.repos || []).map((r) => ({ ...r, _env: env.name }));
        } catch {
          const cached = await fetchRemoteCached(remoteReposCache, env.name, 5000, ["repo", "list"]);
          return (cached?.repos || []).map((r) => ({ ...r, _env: env.name }));
        }
      })
    );
    for (const items of remoteResults) out.push(...items);
    return out;
  }

  const ENV_ONLINE_TTL_MS = 10_000;
  const ENV_OFFLINE_TTL_MS = 15_000;

  async function probeEnvironment(envName, force = false) {
    const now = Date.now();
    const entry = remoteAgentsCache.get(envName) || { ts: 0, promise: null, data: null };
    const health = envHealthMap.get(envName);
    const ttl = health?.online === false ? ENV_OFFLINE_TTL_MS : ENV_ONLINE_TTL_MS;
    if (!force && health && now - health.checkedAt < ttl) {
      return { online: health.online, error: health.error, res: entry.data };
    }
    if (entry.promise) {
      return entry.promise;
    }
    entry.promise = runCliJson(["agent", "list", "--environment", envName], 8000)
      .then((res) => {
        envHealthMap.set(envName, { online: true, error: null, checkedAt: Date.now() });
        entry.data = res;
        entry.ts = Date.now();
        return { online: true, error: null, res };
      })
      .catch((err) => {
        const msg = err instanceof Error ? err.message : String(err);
        envHealthMap.set(envName, { online: false, error: msg, checkedAt: Date.now() });
        entry.ts = Date.now();
        return { online: false, error: msg, res: null };
      })
      .finally(() => {
        entry.promise = null;
      });
    remoteAgentsCache.set(envName, entry);
    return entry.promise;
  }

  function getEnvironmentHealth(envName) {
    return envHealthMap.get(envName) || null;
  }

  async function listAllAgentsWithStatus() {
    const out = [];
    let localError = null;
    try {
      const localRes = await call("agent.list", {}, { timeoutMs: 4000 });
      for (const a of localRes?.agents || []) {
        out.push({ ...a, _env: null });
      }
    } catch (err) {
      localError = err instanceof Error ? err.message : String(err);
    }
    const envs = await listEnvironments();
    const offlineEnvironments = [];
    const remoteResults = await Promise.all(
      envs.map(async (env) => {
        const probe = await probeEnvironment(env.name);
        if (!probe.online) {
          offlineEnvironments.push({ name: env.name, error: probe.error || "Remote Orca unavailable" });
          return [];
        }
        return (probe.res?.agents || []).map((a) => {
          if (a?.orcaSessionId) sessionEnvMap.set(a.orcaSessionId, env.name);
          if (a?.terminalHandle) sessionEnvMap.set(a.terminalHandle, env.name);
          return { ...a, _env: env.name };
        });
      })
    );
    for (const items of remoteResults) out.push(...items);
    return { agents: out, offlineEnvironments, localError };
  }

  async function listAllAgents() {
    const { agents } = await listAllAgentsWithStatus();
    return agents;
  }

  async function listAllTerminals() {
    const out = [];
    try {
      const localRes = await call("terminal.list", {}, { timeoutMs: 4000 });
      for (const t of localRes?.terminals || []) {
        if (!t?.orphaned) out.push({ ...t, _env: null });
      }
    } catch {
      /* local unreachable */
    }
    const envs = await listEnvironments();
    const remoteResults = await Promise.all(
      envs.map(async (env) => {
        try {
          const res = await runCliJson(["terminal", "list", "--environment", env.name], 6000);
          return (res?.terminals || [])
            .filter((t) => !t?.orphaned)
            .map((t) => ({ ...t, _env: env.name }));
        } catch {
          return [];
        }
      })
    );
    for (const items of remoteResults) out.push(...items);
    return out;
  }

  async function findSessionEnv(sessionId) {
    if (sessionEnvMap.has(sessionId)) return sessionEnvMap.get(sessionId);
    try {
      const localRes = await call("agent.list", {}, { timeoutMs: 3000 });
      const localHit = (localRes?.agents || []).find(
        (a) => a.orcaSessionId === sessionId || a.workspace === sessionId
      );
      if (localHit) return null;
    } catch {
      /* ignore */
    }
    await listAllAgents();
    return sessionEnvMap.get(sessionId) ?? null;
  }

  async function readAgent(sessionId) {
    const envName = await findSessionEnv(sessionId);
    if (envName) {
      return runCliJson(["agent", "read", sessionId, "--environment", envName], 8000);
    }
    return call("agent.read", { id: sessionId }, { timeoutMs: 5000 });
  }

  async function sendAgent(sessionId, text) {
    const envName = await findSessionEnv(sessionId);
    if (envName) {
      const res = await runCliJson(
        ["agent", "send", "--id", sessionId, "--text", text, "--environment", envName],
        20_000,
      );
      remoteAgentsCache.delete(envName);
      return res;
    }
    return call("agent.send", { id: sessionId, text }, {
      timeoutMs: 10_000,
      envelopeExtra: { orchestrationRequestId: crypto.randomUUID() },
    });
  }

  async function findTerminalEnv(handle) {
    if (sessionEnvMap.has(handle)) return sessionEnvMap.get(handle);
    const terms = await listAllTerminals();
    const hit = terms.find((t) => t.handle === handle);
    if (hit?._env) {
      sessionEnvMap.set(handle, hit._env);
      return hit._env;
    }
    return null;
  }

  async function readTerminal(handle) {
    const envName = await findTerminalEnv(handle);
    if (envName) {
      return runCliJson(["terminal", "read", "--terminal", handle, "--screen", "--environment", envName], 8000);
    }
    return call("terminal.read", { terminal: handle, screen: true }, { timeoutMs: 5000 });
  }

  async function sendTerminal(handle, text) {
    const envName = await findTerminalEnv(handle);
    if (envName) {
      return runCliJson(["terminal", "send", "--terminal", handle, "--text", text, "--enter", "--environment", envName], 10_000);
    }
    return call("terminal.send", { terminal: handle, text, enter: true }, { timeoutMs: 8000 });
  }

  async function launchAgent(params) {
    const envName = params?.environment || null;
    const args = ["agent", "launch", "--agent", String(params?.agent || "claude")];
    if (envName) args.push("--environment", envName);
    if (params?.worktree) {
      const rawWt = String(params.worktree).trim();
      const selector =
        /^(id|folder|path|name|branch|identity|issue):/.test(rawWt) || rawWt === "current" || rawWt === "active"
          ? rawWt
          : rawWt.startsWith("/")
            ? `path:${rawWt}`
            : rawWt;
      args.push("--worktree", selector);
    }
    if (params?.model) args.push("--model", String(params.model));
    if (params?.effort) args.push("--effort", String(params.effort));
    if (params?.surface) args.push("--surface", String(params.surface));
    if (params?.prompt) args.push("--prompt", String(params.prompt));
    const res = await runCliJson(args, 20_000);
    if (envName) remoteAgentsCache.delete(envName);
    return res;
  }

  function invalidateOrchestrationCaches(envName) {
    if (envName) {
      remoteRunsCache.delete(envName);
      for (const k of remoteTasksCache.keys()) {
        if (k.startsWith(`${envName}:`)) remoteTasksCache.delete(k);
      }
      for (const k of remoteGatesCache.keys()) {
        if (k.startsWith(`${envName}:`)) remoteGatesCache.delete(k);
      }
      for (const k of remoteDispatchCache.keys()) {
        if (k.startsWith(`${envName}:`)) remoteDispatchCache.delete(k);
      }
    }
  }

  async function mutateLocal(method, params, timeoutMs = 10_000) {
    return call(method, params, {
      timeoutMs,
      envelopeExtra: {
        orchestrationRequestId: crypto.randomUUID(),
        orchestrationContractVersion: 1,
      },
    });
  }

  async function ensurePortalTerminal(envName = null, forceRefresh = false) {
    const key = envName || "local";
    if (!forceRefresh && portalTerminalCache.has(key)) {
      return portalTerminalCache.get(key);
    }
    const listRes = envName
      ? await runCliJson(["terminal", "list", "--environment", envName], 8000)
      : await call("terminal.list", {}, { timeoutMs: 5000 });
    const terminals = Array.isArray(listRes?.terminals) ? listRes.terminals : [];
    const existing = terminals.find((t) => t.title === "AgentOS Portal" && t.handle && !t.orphaned);
    if (existing?.handle) {
      portalTerminalCache.set(key, existing.handle);
      return existing.handle;
    }
    const created = envName
      ? await runCliJson(["terminal", "create", "--title", "AgentOS Portal", "--environment", envName], 12_000)
      : await call("terminal.create", { title: "AgentOS Portal", worktree: REPO_ROOT }, { timeoutMs: 8000 });
    const handle = created?.terminal?.handle;
    if (!handle) throw new Error("Failed to create AgentOS Portal coordinator terminal");
    portalTerminalCache.set(key, handle);
    return handle;
  }

  async function listAllRuns() {
    const out = [];
    let localMeta = { dispatches: new Map(), runCoordinators: new Map() };
    try {
      const [localRes, meta] = await Promise.all([
        call("orchestration.runList", {}, { timeoutMs: 5000 }),
        getLocalOrchestrationMeta(),
      ]);
      localMeta = meta;
      for (const r of localRes?.runs || []) {
        if (!r?.id || r.legacy) continue;
        out.push({
          ...r,
          _env: null,
          coordinatorHandle: r.coordinator_handle || localMeta.runCoordinators.get(r.id) || null,
        });
      }
    } catch {
      /* local unreachable */
    }
    const envs = await listEnvironments();
    const remoteResults = await Promise.all(
      envs.map(async (env) => {
        const res = await fetchRemoteCached(remoteRunsCache, env.name, 3000, ["orchestration", "run-list"]);
        return (res?.runs || [])
          .filter((r) => r?.id && !r.legacy)
          .map((r) => ({
            ...r,
            _env: env.name,
            coordinatorHandle: r.coordinator_handle || null,
          }));
      })
    );
    for (const items of remoteResults) out.push(...items);
    return { runs: out, localMeta };
  }

  function agentDisplayName(a) {
    if (!a) return null;
    const rawRepo = String(a.repo || a.workspace || "");
    return String(
      a.title ||
        (a.kind === "terminal" && rawRepo ? `${rawRepo} (${a.agent || "terminal"})` : a.agent) ||
        a.orcaSessionId ||
        "bot"
    );
  }

  async function getRemoteDispatch(envName, taskId, isActive) {
    const key = `${envName}:${taskId}`;
    const ttl = isActive ? 3000 : 30_000;
    const cached = remoteDispatchCache.get(key);
    if (cached && Date.now() - cached.ts < ttl) return cached.data;
    try {
      const res = await runCliJson(
        ["orchestration", "dispatch-show", "--task", taskId, "--environment", envName],
        6000
      );
      const data = res?.dispatch || null;
      remoteDispatchCache.set(key, { ts: Date.now(), data });
      return data;
    } catch {
      return cached?.data || null;
    }
  }

  async function listAllTasks({ includeCompleted = true } = {}) {
    const [{ runs, localMeta }, agents, terminals] = await Promise.all([
      listAllRuns(),
      listAllAgents(),
      listAllTerminals().catch(() => []),
    ]);
    const botsBySid = new Map();
    for (const a of agents) {
      if (a?.orcaSessionId) botsBySid.set(a.orcaSessionId, a);
    }
    const terminalHandles = new Set(
      (terminals || []).map((t) => String(t?.handle || "")).filter(Boolean)
    );

    const perRun = await mapWithConcurrency(
      runs.slice(0, maxListedRuns),
      6,
      async (run) => {
        const envName = run._env || null;
        try {
          const res = envName
            ? await fetchRemoteCached(
                remoteTasksCache,
                envName,
                2500,
                ["orchestration", "task-list", "--run", run.id, "--full"],
                `${envName}:${run.id}`
              )
            : await call("orchestration.taskList", { run: run.id, full: true }, { timeoutMs: 5000 });
          const rawTasks = Array.isArray(res?.tasks) ? res.tasks : [];
          return { run, envName, rawTasks };
        } catch {
          return { run, envName, rawTasks: [] };
        }
      }
    );

    const out = [];
    for (const { run, envName, rawTasks } of perRun) {
      const titleMap = new Map();
      for (const t of rawTasks) {
        titleMap.set(t.id, t.task_title || t.display_name || (t.spec || "").slice(0, 60));
      }
      const mappedTasks = await Promise.all(
        rawTasks.map(async (t) => {
          const status = t.status || "pending";
          if (!includeCompleted && status === "completed") return null;
          let deps = [];
          try {
            deps = typeof t.deps === "string" ? JSON.parse(t.deps || "[]") : Array.isArray(t.deps) ? t.deps : [];
          } catch {
            deps = [];
          }
          let dispatch = null;
          if (!envName) {
            dispatch = localMeta.dispatches.get(t.id) || null;
          } else {
            const active = status !== "completed" && status !== "failed";
            dispatch = await getRemoteDispatch(envName, t.id, active);
          }

          const botId = dispatch?.assignee_orca_session_id || null;
          const botAgent = botId ? botsBySid.get(botId) : null;
          const botName = botAgent ? agentDisplayName(botAgent) : null;

          let creatorSid = dispatch?.creator_orca_session_id || null;
          if (!creatorSid && typeof dispatch?.creator_handle === "string" && dispatch.creator_handle.startsWith("orca_session_id:")) {
            creatorSid = dispatch.creator_handle.slice("orca_session_id:".length);
          }
          if (!creatorSid && typeof t.created_by_terminal_handle === "string" && t.created_by_terminal_handle.startsWith("orca_session_id:")) {
            creatorSid = t.created_by_terminal_handle.slice("orca_session_id:".length);
          }
          let requestedBy = null;
          if (creatorSid && botsBySid.has(creatorSid)) {
            requestedBy = agentDisplayName(botsBySid.get(creatorSid));
          } else if (t.created_by_terminal_handle) {
            const h = String(t.created_by_terminal_handle);
            requestedBy =
              terminalHandles.has(h) || h.startsWith("term_")
                ? "AgentOS Portal"
                : h.slice(0, 28);
          } else if (creatorSid) {
            requestedBy = creatorSid.slice(0, 12);
          }

          return {
            taskId: t.id,
            title: t.task_title || t.display_name || (t.spec || "").slice(0, 80),
            spec: t.spec || "",
            status,
            deps,
            depTitles: deps.map((d) => titleMap.get(d) || d),
            botId,
            botName,
            requestedBy,
            createdAt: t.created_at || null,
            dispatchedAt: dispatch?.dispatched_at || null,
            completedAt: t.completed_at || null,
            result: t.result || null,
            dispatchStatus: dispatch?.status || status,
            lastFailure: dispatch?.last_failure || null,
            runId: run.id,
            runObjective: run.objective || null,
            environment: envName,
          };
        })
      );
      for (const item of mappedTasks) {
        if (item) out.push(item);
      }
    }

    const order = { dispatched: 0, ready: 1, pending: 2, blocked: 3, failed: 4, completed: 5 };
    out.sort((a, b) => (order[a.status] ?? 9) - (order[b.status] ?? 9) || String(b.createdAt || "").localeCompare(String(a.createdAt || "")));
    return { tasks: out, runs };
  }

  async function listAllGates() {
    const [{ runs, localMeta }, agents] = await Promise.all([listAllRuns(), listAllAgents()]);
    const botsBySid = new Map();
    for (const a of agents) {
      if (a?.orcaSessionId) botsBySid.set(a.orcaSessionId, a);
    }

    const perRun = await mapWithConcurrency(
      runs.slice(0, maxListedRuns),
      6,
      async (run) => {
        const envName = run._env || null;
        try {
          const res = envName
            ? await fetchRemoteCached(
                remoteGatesCache,
                envName,
                2500,
                ["orchestration", "gate-list", "--run", run.id],
                `${envName}:${run.id}`
              )
            : await call("orchestration.gateList", { run: run.id }, { timeoutMs: 5000 });
          const rawGates = Array.isArray(res?.gates) ? res.gates : [];
          return { run, envName, rawGates };
        } catch {
          return { run, envName, rawGates: [] };
        }
      }
    );

    const gates = [];
    for (const { run, envName, rawGates } of perRun) {
      for (const g of rawGates) {
        if (g.status !== "pending") continue;
        const taskId = g.task_id || g.taskId || null;
        let dispatch = null;
        if (taskId) {
          dispatch = !envName
            ? localMeta.dispatches.get(taskId) || null
            : await getRemoteDispatch(envName, taskId, true);
        }
        const botId = dispatch?.assignee_orca_session_id || null;
        const botAgent = botId ? botsBySid.get(botId) : null;
        let options = [];
        try {
          options = typeof g.options === "string" ? JSON.parse(g.options || "[]") : Array.isArray(g.options) ? g.options : [];
        } catch {
          options = [];
        }
        gates.push({
          gateId: g.id,
          runId: run.id,
          taskId,
          question: g.question || "",
          options,
          createdAt: g.created_at || g.createdAt || null,
          priority: g.priority ?? null,
          botId,
          botName: botAgent ? agentDisplayName(botAgent) : null,
          environment: envName,
          coordinatorHandle: run.coordinatorHandle || null,
        });
      }
    }
    return gates;
  }

  function parseGitDiffNumstat(raw) {
    const stats = new Map();
    for (const line of String(raw || "").split(/\r?\n/)) {
      if (!line.trim()) continue;
      const parts = line.split("\t");
      if (parts.length < 3) continue;
      const ins = parts[0] === "-" ? 0 : Number.parseInt(parts[0], 10) || 0;
      const del = parts[1] === "-" ? 0 : Number.parseInt(parts[1], 10) || 0;
      const filePath = parts.slice(2).join("\t").trim();
      if (filePath) stats.set(filePath, { insertions: ins, deletions: del });
    }
    return stats;
  }

  async function getGateDiffSummary({ gateId, repoPath: requestedRepoPath = "", filePath: requestedFilePath = "" } = {}) {
    const [gates, repos, agents] = await Promise.all([
      listAllGates().catch(() => []),
      listAllRepos().catch(() => []),
      listAllAgents().catch(() => []),
    ]);
    const gate = gates.find((g) => g.gateId === gateId) || null;
    if (gate?.environment) {
      return {
        available: false,
        gateId,
        repoPath: "",
        repoName: gate.botName || "",
        branch: "",
        totalFiles: 0,
        insertions: 0,
        deletions: 0,
        files: [],
        patchExcerpt: "",
        truncated: false,
        reason: `Môi trường từ xa (${gate.environment}) chưa hỗ trợ đọc diff trực tiếp.`,
      };
    }

    const allowedRoots = new Set();
    const safeReal = (p) => {
      try {
        return fs.realpathSync(path.resolve(String(p || "").trim()));
      } catch {
        return null;
      }
    };
    const rootReal = safeReal(REPO_ROOT);
    if (rootReal) allowedRoots.add(rootReal);
    for (const r of repos) {
      if (r?._env) continue;
      const rp = safeReal(r?.path);
      if (rp) allowedRoots.add(rp);
    }

    const isAllowedPath = (candidate) => {
      const real = safeReal(candidate);
      if (!real) return null;
      for (const root of allowedRoots) {
        if (real === root || real.startsWith(root + path.sep)) return real;
      }
      return null;
    };

    const botAgent = gate?.botId ? agents.find((a) => a?.orcaSessionId === gate.botId) : null;
    const candidatePaths = [
      requestedRepoPath,
      botAgent?.worktreePath,
      botAgent?.cwd,
      botAgent?.repo,
      REPO_ROOT,
    ].filter(Boolean);

    let targetDir = null;
    for (const cand of candidatePaths) {
      const checked = isAllowedPath(cand);
      if (checked) {
        targetDir = checked;
        break;
      }
    }

    if (!targetDir) {
      return {
        available: false,
        gateId,
        repoPath: "",
        repoName: "",
        branch: "",
        totalFiles: 0,
        insertions: 0,
        deletions: 0,
        files: [],
        patchExcerpt: "",
        truncated: false,
        reason: "Không tìm thấy repo hợp lệ để đọc diff.",
      };
    }

    const gitExec = async (args) => {
      const { stdout } = await execFileAsync("git", ["-C", targetDir, ...args], {
        timeout: 5000,
        maxBuffer: 2 * 1024 * 1024,
      });
      return String(stdout || "");
    };

    let topLevel = targetDir;
    try {
      topLevel = (await gitExec(["rev-parse", "--show-toplevel"])).trim() || targetDir;
    } catch {
      return {
        available: false,
        gateId,
        repoPath: targetDir,
        repoName: path.basename(targetDir),
        branch: "",
        totalFiles: 0,
        insertions: 0,
        deletions: 0,
        files: [],
        patchExcerpt: "",
        truncated: false,
        reason: "Thư mục hiện tại không phải git repository.",
      };
    }

    const [branchRaw, statusRaw] = await Promise.all([
      gitExec(["rev-parse", "--abbrev-ref", "HEAD"]).catch(() => "HEAD"),
      gitExec(["status", "--porcelain=v1"]).catch(() => ""),
    ]);

    let numstatRaw = "";
    let diffRaw = "";
    try {
      [numstatRaw, diffRaw] = await Promise.all([
        gitExec(["diff", "--numstat", "HEAD"]),
        gitExec(["diff", "--no-color", "-U2", "HEAD"]),
      ]);
    } catch {
      [numstatRaw, diffRaw] = await Promise.all([
        gitExec(["diff", "--numstat"]).catch(() => ""),
        gitExec(["diff", "--no-color", "-U2"]).catch(() => ""),
      ]);
    }

    const statsByPath = parseGitDiffNumstat(numstatRaw);
    const binaryPaths = new Set();
    for (const line of numstatRaw.split(/\r?\n/)) {
      if (!line) continue;
      const parts = line.split("\t");
      if (parts.length >= 3 && parts[0] === "-" && parts[1] === "-") {
        binaryPaths.add(parts.slice(2).join("\t").trim());
      }
    }

    const files = [];
    const seen = new Set();
    let totalIns = 0;
    let totalDel = 0;

    for (const line of statusRaw.split(/\r?\n/)) {
      if (!line || line.length < 4) continue;
      const xy = line.slice(0, 2);
      const rawFile = line.slice(3).trim();
      const fp = rawFile.includes(" -> ") ? rawFile.split(" -> ").pop().trim() : rawFile;
      if (!fp || seen.has(fp)) continue;
      seen.add(fp);
      const st = statsByPath.get(fp) || { insertions: 0, deletions: 0 };
      const status = xy === "??" ? "U" : xy.includes("D") ? "D" : xy.includes("A") ? "A" : "M";
      totalIns += st.insertions;
      totalDel += st.deletions;
      files.push({
        path: fp,
        status,
        insertions: st.insertions,
        deletions: st.deletions,
        binary: binaryPaths.has(fp),
      });
    }

    for (const [fp, st] of statsByPath.entries()) {
      if (seen.has(fp)) continue;
      seen.add(fp);
      totalIns += st.insertions;
      totalDel += st.deletions;
      files.push({
        path: fp,
        status: "M",
        insertions: st.insertions,
        deletions: st.deletions,
        binary: binaryPaths.has(fp),
      });
    }

    const safeFilePath =
      typeof requestedFilePath === "string" && requestedFilePath && !requestedFilePath.startsWith("-")
        ? requestedFilePath
        : "";
    let selectedFile = null;
    let targetDiffRaw = diffRaw;

    if (safeFilePath) {
      const matched = files.find((f) => f.path === safeFilePath);
      if (matched) {
        selectedFile = matched.path;
        if (matched.status === "U") {
          try {
            const absTarget = path.resolve(topLevel, matched.path);
            const rel = path.relative(topLevel, absTarget);
            if (rel && !rel.startsWith("..") && !path.isAbsolute(rel)) {
              const { stdout } = await execFileAsync(
                "git",
                ["-C", topLevel, "diff", "--no-color", "--no-index", "-U3", "--", "/dev/null", rel],
                { timeout: 5000, maxBuffer: 2 * 1024 * 1024 },
              );
              targetDiffRaw = String(stdout || "");
            }
          } catch (err) {
            // git diff --no-index exits 1 when files differ (normal for new files)
            if (err && typeof err.stdout === "string" && err.stdout.length > 0) {
              targetDiffRaw = err.stdout;
            } else {
              targetDiffRaw = "";
            }
          }
        } else {
          try {
            targetDiffRaw = await gitExec(["diff", "--no-color", "-U3", "HEAD", "--", matched.path]);
          } catch {
            targetDiffRaw = await gitExec(["diff", "--no-color", "-U3", "--", matched.path]).catch(() => "");
          }
        }
      }
    }

    const MAX_LINES = safeFilePath ? 1200 : 600;
    const MAX_CHARS = safeFilePath ? 96_000 : 60_000;
    const MAX_FILES = 100;
    const diffLines = targetDiffRaw ? targetDiffRaw.split(/\r?\n/) : [];
    let truncated = diffLines.length > MAX_LINES || targetDiffRaw.length > MAX_CHARS;
    let patchExcerpt = diffLines.slice(0, MAX_LINES).join("\n");
    if (patchExcerpt.length > MAX_CHARS) {
      patchExcerpt = patchExcerpt.slice(0, MAX_CHARS);
      truncated = true;
    }

    return {
      available: true,
      gateId,
      repoPath: topLevel,
      repoName: path.basename(topLevel),
      branch: branchRaw.trim() || "HEAD",
      totalFiles: files.length,
      insertions: totalIns,
      deletions: totalDel,
      files: files.slice(0, MAX_FILES),
      patchExcerpt,
      truncated: truncated || files.length > MAX_FILES,
      selectedFile,
    };
  }

  function parseGitLogWithShortstat(raw) {
    if (!raw || !raw.trim()) return [];
    const commits = [];
    const lines = raw.split(/\r?\n/);
    let current = null;
    for (const line of lines) {
      if (!line.trim()) continue;
      if (line.includes("\x1f")) {
        const parts = line.split("\x1f");
        if (parts.length < 7) continue;
        const [hash, shortHash, author, timestamp, relativeTime, refsRaw, ...subjectParts] = parts;
        const subject = subjectParts.join("\x1f").trim();
        const refs = refsRaw
          ? refsRaw
              .split(",")
              .map((r) => r.trim())
              .filter(Boolean)
              .slice(0, 3)
          : [];
        const initials = author
          .trim()
          .split(/\s+/)
          .filter(Boolean)
          .slice(0, 2)
          .map((w) => w[0]?.toUpperCase() || "")
          .join("") || "?";
        current = {
          hash: hash.trim(),
          shortHash: shortHash.trim(),
          author: author.trim(),
          authorInitials: initials,
          timestamp: timestamp.trim(),
          relativeTime: relativeTime.trim(),
          refs,
          subject,
          filesChanged: 0,
          insertions: 0,
          deletions: 0,
        };
        commits.push(current);
      } else if (current) {
        const filesM = line.match(/(\d+)\s+files?\s+changed/);
        const insM = line.match(/(\d+)\s+insertions?\(\+\)/);
        const delM = line.match(/(\d+)\s+deletions?\(-\)/);
        if (filesM) current.filesChanged = Number.parseInt(filesM[1], 10) || 0;
        if (insM) current.insertions = Number.parseInt(insM[1], 10) || 0;
        if (delM) current.deletions = Number.parseInt(delM[1], 10) || 0;
      }
    }
    return commits;
  }

  async function resolveAllowedGitRepo(requestedRepoPath = "") {
    const [repos, agents] = await Promise.all([
      listAllRepos().catch(() => []),
      listAllAgents().catch(() => []),
    ]);
    const allowedRoots = [];
    const repoOptions = [];
    const localEntries = [];
    const remoteNames = new Map();

    const addRoot = (candidate, label, kind = "repo", extra = {}) => {
      if (!candidate || typeof candidate !== "string") return;
      try {
        const real = fs.realpathSync(candidate);
        if (!allowedRoots.includes(real)) {
          allowedRoots.push(real);
          const name = label || path.basename(real);
          const entry = { name, path: real, kind, ...extra };
          repoOptions.push(entry);
          localEntries.push(entry);
        }
      } catch {
        // ignore missing paths
      }
    };

    addRoot(REPO_ROOT, path.basename(REPO_ROOT), "repo");
    for (const r of repos) {
      if (!r) continue;
      const base = r.displayName || (r.path ? path.basename(r.path) : "");
      if (r._env) {
        if (base) remoteNames.set(base.toLowerCase(), r._env);
        if (base) remoteNames.set(`${r._env} · ${base}`.toLowerCase(), r._env);
        if (r.path) remoteNames.set(String(r.path).trim().toLowerCase(), r._env);
        continue;
      }
      if (r.path) addRoot(r.path, base || path.basename(r.path), "repo");
    }
    for (const a of agents) {
      if (!a || a._env) continue;
      const wt = a.worktreePath || a.cwd;
      if (wt) {
        const label = a.title ? `${a.title} (worktree)` : a.repo ? `${a.repo} (worktree)` : path.basename(wt);
        addRoot(wt, label, "worktree", { botId: a.orcaSessionId || undefined });
      }
    }

    const isAllowed = (cand) => {
      if (!cand || typeof cand !== "string") return null;
      try {
        const real = fs.realpathSync(cand);
        return allowedRoots.some((root) => real === root || real.startsWith(root + path.sep)) ? real : null;
      } catch {
        return null;
      }
    };

    const rawHint = String(requestedRepoPath || "").trim();
    let targetDir = isAllowed(rawHint);
    let remoteEnvironment = null;

    if (!targetDir && rawHint) {
      const lowerHint = rawHint.toLowerCase();
      const bareHint = rawHint.includes(" · ") ? rawHint.split(" · ").pop().trim().toLowerCase() : lowerHint;
      const nameHit = localEntries.find(
        (e) =>
          e.name.toLowerCase() === lowerHint ||
          e.name.toLowerCase() === bareHint ||
          path.basename(e.path).toLowerCase() === bareHint,
      );
      if (nameHit) {
        targetDir = nameHit.path;
      } else if (remoteNames.has(lowerHint)) {
        remoteEnvironment = remoteNames.get(lowerHint) || null;
      }
    }

    if (!targetDir && !remoteEnvironment) {
      targetDir = isAllowed(REPO_ROOT) || allowedRoots[0] || "";
    }
    return { targetDir, repoOptions, remoteEnvironment };
  }

  async function getGitCommitFeed({ repoPath: requestedRepoPath = "", limit = 15 } = {}) {
    const safeLimit = Math.max(1, Math.min(40, Number.parseInt(String(limit || 15), 10) || 15));
    const { targetDir, repoOptions } = await resolveAllowedGitRepo(requestedRepoPath);
    if (!targetDir) {
      return {
        available: false,
        repoPath: "",
        repoName: "",
        branch: "",
        dirtyCount: 0,
        repos: repoOptions,
        commits: [],
        reason: "No valid local git repository found.",
      };
    }

    const gitExec = async (args) => {
      const { stdout } = await execFileAsync("git", ["-C", targetDir, ...args], {
        timeout: 5000,
        maxBuffer: 2 * 1024 * 1024,
      });
      return String(stdout || "");
    };

    let topLevel = targetDir;
    try {
      topLevel = (await gitExec(["rev-parse", "--show-toplevel"])).trim() || targetDir;
    } catch {
      return {
        available: false,
        repoPath: targetDir,
        repoName: path.basename(targetDir),
        branch: "",
        dirtyCount: 0,
        repos: repoOptions,
        commits: [],
        reason: "Selected directory is not a git repository.",
      };
    }

    const [branchRaw, statusRaw, logRaw] = await Promise.all([
      gitExec(["rev-parse", "--abbrev-ref", "HEAD"]).catch(() => "HEAD"),
      gitExec(["status", "--porcelain=v1"]).catch(() => ""),
      gitExec([
        "log",
        `-n`,
        String(safeLimit),
        "--date=iso-strict",
        "--pretty=format:%H%x1f%h%x1f%an%x1f%ad%x1f%ar%x1f%D%x1f%s",
        "--shortstat",
      ]).catch(() => ""),
    ]);

    const dirtyCount = statusRaw
      .split(/\r?\n/)
      .filter((l) => l.trim().length > 0).length;

    return {
      available: true,
      repoPath: topLevel,
      repoName: path.basename(topLevel),
      branch: branchRaw.trim() || "HEAD",
      dirtyCount,
      repos: repoOptions,
      commits: parseGitLogWithShortstat(logRaw),
    };
  }

  async function getGitCommitDiff({ hash, repoPath: requestedRepoPath = "" } = {}) {
    const cleanHash = String(hash || "").trim();
    if (!/^[0-9a-f]{7,40}$/i.test(cleanHash)) {
      return { available: false, hash: cleanHash, patchExcerpt: "", truncated: false, reason: "Invalid commit hash." };
    }
    const { targetDir } = await resolveAllowedGitRepo(requestedRepoPath);
    if (!targetDir) {
      return { available: false, hash: cleanHash, patchExcerpt: "", truncated: false, reason: "No valid local git repository found." };
    }
    try {
      const { stdout } = await execFileAsync(
        "git",
        ["-C", targetDir, "show", "--no-color", "--format=", "-U2", cleanHash],
        { timeout: 5000, maxBuffer: 2 * 1024 * 1024 },
      );
      const raw = String(stdout || "");
      const lines = raw ? raw.split(/\r?\n/) : [];
      const MAX_LINES = 400;
      const MAX_CHARS = 36_000;
      let truncated = lines.length > MAX_LINES || raw.length > MAX_CHARS;
      let patchExcerpt = lines.slice(0, MAX_LINES).join("\n");
      if (patchExcerpt.length > MAX_CHARS) {
        patchExcerpt = patchExcerpt.slice(0, MAX_CHARS);
        truncated = true;
      }
      return { available: true, hash: cleanHash, patchExcerpt, truncated };
    } catch (err) {
      return {
        available: false,
        hash: cleanHash,
        patchExcerpt: "",
        truncated: false,
        reason: err instanceof Error ? err.message : "Could not read commit diff.",
      };
    }
  }

  function validateGitBranchName(rawBranch) {
    const branch = String(rawBranch || "").trim();
    if (!branch || branch.length > 120) return null;
    if (
      branch.startsWith("-") ||
      branch.endsWith(".lock") ||
      branch.endsWith(".") ||
      branch.endsWith("/") ||
      branch.includes("..") ||
      branch.includes("@{") ||
      branch.includes("//") ||
      branch.includes("\\")
    ) {
      return null;
    }
    if (!/^[a-zA-Z0-9][a-zA-Z0-9._/-]{0,119}$/.test(branch)) return null;
    return branch;
  }

  async function getGitWorkingTree({ repoPath: requestedRepoPath = "", filePath: requestedFilePath = "" } = {}) {
    const { targetDir, repoOptions, remoteEnvironment } = await resolveAllowedGitRepo(requestedRepoPath);
    if (!targetDir) {
      return {
        available: false,
        repoPath: "",
        repoName: "",
        branch: "",
        detached: false,
        isWorktree: false,
        isDefaultBranch: false,
        hasRemoteOrigin: false,
        remoteOriginBranchExists: false,
        aheadCount: 0,
        behindCount: 0,
        hasConflicts: false,
        conflictFiles: [],
        remoteEnvironment: remoteEnvironment || null,
        repos: repoOptions,
        totalFiles: 0,
        insertions: 0,
        deletions: 0,
        files: [],
        patchExcerpt: "",
        truncated: false,
        selectedFile: null,
        reason: remoteEnvironment
          ? `Repo thuộc Orca environment từ xa (${remoteEnvironment}) — thao tác git working tree chỉ hỗ trợ repo/worktree cục bộ.`
          : "No valid local git repository found.",
      };
    }

    const gitExec = async (args, timeout = 6000) => {
      const { stdout } = await execFileAsync("git", ["-C", targetDir, ...args], {
        timeout,
        maxBuffer: 2 * 1024 * 1024,
      });
      return String(stdout || "");
    };

    let topLevel = targetDir;
    try {
      topLevel = (await gitExec(["rev-parse", "--show-toplevel"])).trim() || targetDir;
    } catch {
      return {
        available: false,
        repoPath: targetDir,
        repoName: path.basename(targetDir),
        branch: "",
        detached: false,
        isWorktree: false,
        isDefaultBranch: false,
        hasRemoteOrigin: false,
        remoteOriginBranchExists: false,
        aheadCount: 0,
        behindCount: 0,
        hasConflicts: false,
        conflictFiles: [],
        repos: repoOptions,
        totalFiles: 0,
        insertions: 0,
        deletions: 0,
        files: [],
        patchExcerpt: "",
        truncated: false,
        selectedFile: null,
        reason: "Selected directory is not a git repository.",
      };
    }

    const [branchRaw, statusRaw, originUrlRaw, gitDirRaw, gitCommonRaw] = await Promise.all([
      gitExec(["rev-parse", "--abbrev-ref", "HEAD"]).catch(() => "HEAD"),
      gitExec(["status", "--porcelain=v1"]).catch(() => ""),
      gitExec(["remote", "get-url", "origin"]).catch(() => ""),
      gitExec(["rev-parse", "--git-dir"]).catch(() => ".git"),
      gitExec(["rev-parse", "--git-common-dir"]).catch(() => ".git"),
    ]);

    const branch = branchRaw.trim() || "HEAD";
    const detached = branch === "HEAD";
    const isWorktree =
      Boolean(gitDirRaw.trim() && gitCommonRaw.trim()) &&
      path.resolve(topLevel, gitDirRaw.trim()) !== path.resolve(topLevel, gitCommonRaw.trim());
    const hasRemoteOrigin = Boolean(originUrlRaw.trim());
    const safeBranch = !detached ? validateGitBranchName(branch) : null;
    let remoteOriginBranchExists = false;
    let aheadCount = 0;
    let behindCount = 0;
    if (safeBranch && hasRemoteOrigin) {
      try {
        await execFileAsync("git", ["-C", topLevel, "show-ref", "--verify", "--quiet", `refs/remotes/origin/${safeBranch}`], {
          timeout: 4000,
        });
        remoteOriginBranchExists = true;
        const countsRaw = await gitExec(["rev-list", "--left-right", "--count", `HEAD...origin/${safeBranch}`]).catch(() => "");
        const parts = countsRaw.trim().split(/\s+/);
        if (parts.length >= 2) {
          aheadCount = Math.max(0, Number.parseInt(parts[0], 10) || 0);
          behindCount = Math.max(0, Number.parseInt(parts[1], 10) || 0);
        }
      } catch {
        remoteOriginBranchExists = false;
      }
    }

    let numstatRaw = "";
    let diffRaw = "";
    try {
      [numstatRaw, diffRaw] = await Promise.all([
        gitExec(["diff", "--numstat", "HEAD"]),
        gitExec(["diff", "--no-color", "-U3", "HEAD"]),
      ]);
    } catch {
      [numstatRaw, diffRaw] = await Promise.all([
        gitExec(["diff", "--numstat"]).catch(() => ""),
        gitExec(["diff", "--no-color", "-U3"]).catch(() => ""),
      ]);
    }

    const statsByPath = parseGitDiffNumstat(numstatRaw);
    const binaryPaths = new Set();
    for (const line of numstatRaw.split(/\r?\n/)) {
      if (!line) continue;
      const parts = line.split("\t");
      if (parts.length >= 3 && parts[0] === "-" && parts[1] === "-") {
        binaryPaths.add(parts.slice(2).join("\t").trim());
      }
    }

    const files = [];
    const conflictFiles = [];
    const seen = new Set();
    let totalIns = 0;
    let totalDel = 0;
    const CONFLICT_CODES = new Set(["UU", "AA", "DD", "AU", "UA", "DU", "UD"]);

    for (const line of statusRaw.split(/\r?\n/)) {
      if (!line || line.length < 4) continue;
      const xy = line.slice(0, 2);
      const rawFile = line.slice(3).trim();
      const fp = rawFile.includes(" -> ") ? rawFile.split(" -> ").pop().trim() : rawFile;
      if (!fp || seen.has(fp)) continue;
      seen.add(fp);
      const st = statsByPath.get(fp) || { insertions: 0, deletions: 0 };
      const conflicted = CONFLICT_CODES.has(xy);
      if (conflicted) conflictFiles.push(fp);
      const status = xy === "??" ? "U" : xy.includes("D") ? "D" : xy.includes("A") ? "A" : xy.includes("R") ? "R" : "M";
      const staged = xy[0] !== " " && xy[0] !== "?";
      const unstaged = xy[1] !== " ";
      totalIns += st.insertions;
      totalDel += st.deletions;
      files.push({
        path: fp,
        status,
        staged,
        unstaged,
        conflicted,
        insertions: st.insertions,
        deletions: st.deletions,
        binary: binaryPaths.has(fp),
      });
    }

    for (const [fp, st] of statsByPath.entries()) {
      if (seen.has(fp)) continue;
      seen.add(fp);
      totalIns += st.insertions;
      totalDel += st.deletions;
      files.push({
        path: fp,
        status: "M",
        staged: false,
        unstaged: true,
        insertions: st.insertions,
        deletions: st.deletions,
        binary: binaryPaths.has(fp),
      });
    }

    const untrackedDiffFor = async (relPath) => {
      try {
        const absTarget = path.resolve(topLevel, relPath);
        const rel = path.relative(topLevel, absTarget);
        if (!rel || rel.startsWith("..") || path.isAbsolute(rel)) return "";
        const { stdout } = await execFileAsync(
          "git",
          ["-C", topLevel, "diff", "--no-color", "--no-index", "-U3", "--", "/dev/null", rel],
          { timeout: 4000, maxBuffer: 512 * 1024 },
        );
        return String(stdout || "");
      } catch (err) {
        return err && typeof err.stdout === "string" ? err.stdout : "";
      }
    };

    const safeFilePath =
      typeof requestedFilePath === "string" && requestedFilePath && !requestedFilePath.startsWith("-")
        ? requestedFilePath
        : "";
    let selectedFile = null;
    let targetDiffRaw = diffRaw;

    if (safeFilePath) {
      const matched = files.find((f) => f.path === safeFilePath);
      if (matched) {
        selectedFile = matched.path;
        if (matched.status === "U") {
          targetDiffRaw = await untrackedDiffFor(matched.path);
        } else {
          try {
            targetDiffRaw = await gitExec(["diff", "--no-color", "-U3", "HEAD", "--", matched.path]);
          } catch {
            targetDiffRaw = await gitExec(["diff", "--no-color", "-U3", "--", matched.path]).catch(() => "");
          }
        }
      }
    } else {
      const untracked = files.filter((f) => f.status === "U").slice(0, 6);
      for (const uf of untracked) {
        if (targetDiffRaw.length > 70_000) break;
        const patch = await untrackedDiffFor(uf.path);
        if (patch) targetDiffRaw = targetDiffRaw ? `${targetDiffRaw}\n${patch}` : patch;
      }
    }

    const MAX_LINES = safeFilePath ? 1200 : 1000;
    const MAX_CHARS = safeFilePath ? 96_000 : 90_000;
    const MAX_FILES = 120;
    const diffLines = targetDiffRaw ? targetDiffRaw.split(/\r?\n/) : [];
    let truncated = diffLines.length > MAX_LINES || targetDiffRaw.length > MAX_CHARS;
    let patchExcerpt = diffLines.slice(0, MAX_LINES).join("\n");
    if (patchExcerpt.length > MAX_CHARS) {
      patchExcerpt = patchExcerpt.slice(0, MAX_CHARS);
      truncated = true;
    }

    return {
      available: true,
      repoPath: topLevel,
      repoName: path.basename(topLevel),
      branch,
      detached,
      isWorktree,
      isDefaultBranch: branch === "main" || branch === "master",
      hasRemoteOrigin,
      remoteOriginBranchExists,
      aheadCount,
      behindCount,
      hasConflicts: conflictFiles.length > 0,
      conflictFiles,
      remoteEnvironment: null,
      repos: repoOptions,
      totalFiles: files.length,
      insertions: totalIns,
      deletions: totalDel,
      files: files.slice(0, MAX_FILES),
      patchExcerpt,
      truncated: truncated || files.length > MAX_FILES,
      selectedFile,
    };
  }

  async function syncGitBranch({ repoPath: requestedRepoPath = "", rebase = true } = {}) {
    const { targetDir, remoteEnvironment } = await resolveAllowedGitRepo(requestedRepoPath);
    if (!targetDir) {
      throw new Error(
        remoteEnvironment
          ? `Repo thuộc Orca environment từ xa (${remoteEnvironment}) — không thể đồng bộ Git từ host cục bộ.`
          : "Không tìm thấy repository Git hợp lệ.",
      );
    }

    const gitExec = async (args, timeout = 15_000) => {
      const { stdout } = await execFileAsync("git", ["-C", targetDir, ...args], {
        timeout,
        maxBuffer: 2 * 1024 * 1024,
      });
      return String(stdout || "");
    };

    const topLevel = (await gitExec(["rev-parse", "--show-toplevel"])).trim() || targetDir;
    const branchRaw = (await gitExec(["rev-parse", "--abbrev-ref", "HEAD"])).trim() || "HEAD";
    const safeBranch = branchRaw !== "HEAD" ? validateGitBranchName(branchRaw) : null;
    if (!safeBranch) {
      throw new Error("HEAD đang detached hoặc tên nhánh không hợp lệ — không thể pull/sync.");
    }

    const originUrl = (await gitExec(["remote", "get-url", "origin"]).catch(() => "")).trim();
    if (!originUrl) {
      throw new Error("Repo chưa cấu hình remote 'origin' để đồng bộ.");
    }

    const statusBefore = await gitExec(["status", "--porcelain=v1"]).catch(() => "");
    const statusLines = statusBefore.split(/\r?\n/).filter((l) => l.length >= 4);
    const conflictCodes = new Set(["UU", "AA", "DD", "AU", "UA", "DU", "UD"]);
    const existingConflicts = statusLines
      .filter((l) => conflictCodes.has(l.slice(0, 2)))
      .map((l) => l.slice(3).trim());
    if (existingConflicts.length > 0) {
      return {
        ok: false,
        conflicted: true,
        conflictFiles: existingConflicts,
        repoPath: topLevel,
        branch: safeBranch,
        aheadCount: 0,
        behindCount: 0,
        pulled: false,
        detail: `Repo đang có ${existingConflicts.length} file conflict chưa xử lý.`,
      };
    }

    const dirtyTracked = statusLines.filter((l) => l.slice(0, 2) !== "??");
    if (dirtyTracked.length > 0) {
      throw new Error("Working tree có thay đổi chưa commit — vui lòng commit trước khi pull/sync từ origin.");
    }

    await gitExec(["fetch", "--prune", "origin"], 25_000);

    let remoteExists = false;
    try {
      await execFileAsync("git", ["-C", topLevel, "show-ref", "--verify", "--quiet", `refs/remotes/origin/${safeBranch}`], {
        timeout: 4000,
      });
      remoteExists = true;
    } catch {
      remoteExists = false;
    }

    if (!remoteExists) {
      return {
        ok: true,
        conflicted: false,
        conflictFiles: [],
        repoPath: topLevel,
        branch: safeBranch,
        aheadCount: 0,
        behindCount: 0,
        pulled: false,
        detail: `Đã fetch origin. Nhánh '${safeBranch}' chưa có trên origin.`,
      };
    }

    let pulled = false;
    try {
      const pullArgs = rebase ? ["pull", "--rebase", "origin", safeBranch] : ["pull", "--ff-only", "origin", safeBranch];
      await gitExec(pullArgs, 30_000);
      pulled = true;
    } catch (err) {
      const afterErrStatus = await gitExec(["status", "--porcelain=v1"]).catch(() => "");
      const conflictFiles = afterErrStatus
        .split(/\r?\n/)
        .filter((l) => l.length >= 4 && conflictCodes.has(l.slice(0, 2)))
        .map((l) => l.slice(3).trim());
      if (rebase) {
        await gitExec(["rebase", "--abort"]).catch(() => "");
      }
      if (conflictFiles.length > 0) {
        return {
          ok: false,
          conflicted: true,
          conflictFiles,
          repoPath: topLevel,
          branch: safeBranch,
          aheadCount: 0,
          behindCount: 0,
          pulled: false,
          detail: `Phát sinh conflict khi sync với origin/${safeBranch} (${conflictFiles.join(", ")}). Đã tự động hủy rebase để giữ repo sạch.`,
        };
      }
      const errMsg = err instanceof Error ? err.message : "Pull từ origin thất bại.";
      throw new Error(errMsg);
    }

    const countsRaw = await gitExec(["rev-list", "--left-right", "--count", `HEAD...origin/${safeBranch}`]).catch(() => "");
    const parts = countsRaw.trim().split(/\s+/);
    const aheadCount = parts.length >= 2 ? Math.max(0, Number.parseInt(parts[0], 10) || 0) : 0;
    const behindCount = parts.length >= 2 ? Math.max(0, Number.parseInt(parts[1], 10) || 0) : 0;

    return {
      ok: true,
      conflicted: false,
      conflictFiles: [],
      repoPath: topLevel,
      branch: safeBranch,
      aheadCount,
      behindCount,
      pulled,
      detail: `Đã đồng bộ nhánh '${safeBranch}' với origin/${safeBranch}.`,
    };
  }

  const ALLOWED_LOCAL_SCRIPT_NAMES = [
    { name: "lint", category: "lint" },
    { name: "check:ts", category: "typecheck" },
    { name: "typecheck", category: "typecheck" },
    { name: "check:tokens", category: "lint" },
    { name: "check:i18n", category: "lint" },
    { name: "check:conformance", category: "lint" },
    { name: "check:fe", category: "verify" },
    { name: "test", category: "test" },
    { name: "test:unit", category: "test" },
    { name: "build", category: "build" },
  ];

  async function resolveLocalCheckEntries(requestedRepoPath = "") {
    const { targetDir, remoteEnvironment } = await resolveAllowedGitRepo(requestedRepoPath);
    if (!targetDir) {
      return {
        available: false,
        repoPath: "",
        repoName: "",
        entries: [],
        reason: remoteEnvironment
          ? `Repo thuộc Orca environment từ xa (${remoteEnvironment}) — chỉ hỗ trợ chạy kiểm tra cục bộ.`
          : "Không tìm thấy repository Git hợp lệ.",
      };
    }

    let topLevel = targetDir;
    try {
      const { stdout } = await execFileAsync("git", ["-C", targetDir, "rev-parse", "--show-toplevel"], {
        timeout: 4000,
      });
      topLevel = String(stdout || "").trim() || targetDir;
    } catch {
      topLevel = targetDir;
    }

    let realTop = "";
    try {
      realTop = fs.realpathSync(topLevel);
    } catch {
      return {
        available: false,
        repoPath: targetDir,
        repoName: path.basename(targetDir),
        entries: [],
        reason: "Thư mục repository không tồn tại.",
      };
    }

    const pkgDirs = [];
    const seenDirs = new Set();
    const addPkgDir = (candidateDir) => {
      try {
        const realCand = fs.realpathSync(candidateDir);
        if (realCand !== realTop && !realCand.startsWith(realTop + path.sep)) return;
        if (seenDirs.has(realCand)) return;
        if (!fs.existsSync(path.join(realCand, "package.json"))) return;
        seenDirs.add(realCand);
        pkgDirs.push(realCand);
      } catch {
        /* ignore invalid dir */
      }
    };

    addPkgDir(realTop);

    try {
      const rootPkgPath = path.join(realTop, "package.json");
      if (fs.existsSync(rootPkgPath)) {
        const rootPkg = JSON.parse(fs.readFileSync(rootPkgPath, "utf8"));
        const rawWorkspaces = Array.isArray(rootPkg?.workspaces)
          ? rootPkg.workspaces
          : Array.isArray(rootPkg?.workspaces?.packages)
            ? rootPkg.workspaces.packages
            : [];
        for (const rawPattern of rawWorkspaces.slice(0, 12)) {
          const pattern = String(rawPattern || "").trim().replace(/\/+$/, "");
          if (!pattern || pattern.startsWith("!") || pattern.includes("..") || path.isAbsolute(pattern)) continue;
          if (pattern.endsWith("/*")) {
            const baseRel = pattern.slice(0, -2);
            const baseAbs = path.resolve(realTop, baseRel);
            try {
              const realBase = fs.realpathSync(baseAbs);
              if (realBase !== realTop && !realBase.startsWith(realTop + path.sep)) continue;
              const children = fs.readdirSync(realBase, { withFileTypes: true });
              for (const child of children.slice(0, 12)) {
                if (child.isDirectory() && !child.name.startsWith(".")) {
                  addPkgDir(path.join(realBase, child.name));
                }
              }
            } catch {
              /* ignore missing workspace root */
            }
          } else if (!pattern.includes("*")) {
            addPkgDir(path.resolve(realTop, pattern));
          }
        }
      }
    } catch {
      /* ignore malformed package.json */
    }

    const entries = [];
    for (const pkgDir of pkgDirs) {
      let pkgJson = null;
      try {
        pkgJson = JSON.parse(fs.readFileSync(path.join(pkgDir, "package.json"), "utf8"));
      } catch {
        continue;
      }
      const scripts = pkgJson?.scripts;
      if (!scripts || typeof scripts !== "object") continue;
      const relScope = path.relative(realTop, pkgDir).replace(/\\/g, "/") || ".";
      const scopeLabel = relScope === "." ? path.basename(realTop) : path.basename(pkgDir);

      for (const spec of ALLOWED_LOCAL_SCRIPT_NAMES) {
        const scriptBody = scripts[spec.name];
        if (typeof scriptBody !== "string" || !scriptBody.trim()) continue;
        const id = relScope === "." ? `root:${spec.name}` : `ws:${relScope}:${spec.name}`;
        entries.push({
          id,
          label: relScope === "." ? spec.name : `${scopeLabel} · ${spec.name}`,
          scriptName: spec.name,
          scope: relScope,
          category: spec.category,
          cmd: "npm",
          args: ["run", spec.name],
          cwd: pkgDir,
        });
      }
    }

    const pyCandidates = [realTop, path.join(realTop, "services", "api")];
    for (const pyDir of pyCandidates) {
      try {
        const realPyDir = fs.realpathSync(pyDir);
        if (realPyDir !== realTop && !realPyDir.startsWith(realTop + path.sep)) continue;
        const hasPyConfig =
          fs.existsSync(path.join(realPyDir, "pytest.ini")) ||
          fs.existsSync(path.join(realPyDir, "pyproject.toml"));
        if (!hasPyConfig) continue;
        const relScope = path.relative(realTop, realPyDir).replace(/\\/g, "/") || ".";
        entries.push({
          id: relScope === "." ? "root:pytest" : `ws:${relScope}:pytest`,
          label: relScope === "." ? "pytest" : `${path.basename(realPyDir)} · pytest`,
          scriptName: "pytest",
          scope: relScope,
          category: "test",
          cmd: "pytest",
          args: ["-q"],
          cwd: realPyDir,
        });
      } catch {
        /* ignore */
      }
    }

    return {
      available: true,
      repoPath: realTop,
      repoName: path.basename(realTop),
      entries,
    };
  }

  async function discoverLocalChecks({ repoPath: requestedRepoPath = "" } = {}) {
    const resolved = await resolveLocalCheckEntries(requestedRepoPath);
    return {
      available: resolved.available,
      repoPath: resolved.repoPath,
      repoName: resolved.repoName,
      reason: resolved.reason,
      checks: resolved.entries.map(({ id, label, scriptName, scope, category }) => ({
        id,
        label,
        scriptName,
        scope,
        category,
      })),
    };
  }

  async function runLocalRepoCheck({ repoPath: requestedRepoPath = "", checkId = "" } = {}) {
    const cleanId = String(checkId || "").trim();
    if (!cleanId) {
      throw new Error("Vui lòng chọn lệnh kiểm tra hợp lệ.");
    }
    const resolved = await resolveLocalCheckEntries(requestedRepoPath);
    if (!resolved.available) {
      throw new Error(resolved.reason || "Không tìm thấy repository Git hợp lệ.");
    }
    const entry = resolved.entries.find((e) => e.id === cleanId);
    if (!entry) {
      throw new Error("Lệnh kiểm tra không nằm trong danh sách cho phép của repository.");
    }

    const startedAt = Date.now();
    let passed = true;
    let exitCode = 0;
    let combinedOutput = "";

    try {
      const { stdout, stderr } = await execFileAsync(entry.cmd, entry.args, {
        cwd: entry.cwd,
        timeout: 90_000,
        maxBuffer: 2 * 1024 * 1024,
        env: { ...process.env, CI: "true", FORCE_COLOR: "0" },
      });
      combinedOutput = [stdout, stderr].filter(Boolean).join("\n").trim();
    } catch (err) {
      passed = false;
      exitCode = typeof err?.code === "number" ? err.code : 1;
      const out = err && typeof err.stdout === "string" ? err.stdout : "";
      const errOut = err && typeof err.stderr === "string" ? err.stderr : "";
      const fallbackMsg = err instanceof Error ? err.message : "Check execution failed";
      combinedOutput = [out, errOut].filter(Boolean).join("\n").trim() || fallbackMsg;
    }

    const MAX_LINES = 240;
    const MAX_CHARS = 18_000;
    const allLines = combinedOutput ? combinedOutput.split(/\r?\n/) : [];
    let truncated = false;
    let excerptLines = allLines;
    if (allLines.length > MAX_LINES) {
      excerptLines = allLines.slice(allLines.length - MAX_LINES);
      truncated = true;
    }
    let output = excerptLines.join("\n");
    if (output.length > MAX_CHARS) {
      output = output.slice(output.length - MAX_CHARS);
      truncated = true;
    }

    return {
      ok: true,
      passed,
      exitCode,
      durationMs: Math.max(1, Date.now() - startedAt),
      checkId: entry.id,
      label: entry.label,
      scope: entry.scope,
      repoPath: resolved.repoPath,
      output,
      truncated,
    };
  }

  async function commitAndPushGitChanges({
    repoPath: requestedRepoPath = "",
    message = "",
    branch: requestedBranch = "",
    createBranch = false,
    push = true,
    files: requestedFiles = [],
  } = {}) {
    const { targetDir, remoteEnvironment } = await resolveAllowedGitRepo(requestedRepoPath);
    if (!targetDir) {
      throw new Error(
        remoteEnvironment
          ? `Repo thuộc Orca environment từ xa (${remoteEnvironment}) — không thể commit/push trực tiếp từ host cục bộ.`
          : "Không tìm thấy repository Git hợp lệ.",
      );
    }

    const gitExec = async (args, timeout = 15_000) => {
      const { stdout } = await execFileAsync("git", ["-C", targetDir, ...args], {
        timeout,
        maxBuffer: 2 * 1024 * 1024,
      });
      return String(stdout || "");
    };

    const topLevel = (await gitExec(["rev-parse", "--show-toplevel"])).trim() || targetDir;

    const cleanMessage = String(message || "")
      .replace(/[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]/g, "")
      .trim()
      .slice(0, 500);

    let currentBranch = (await gitExec(["rev-parse", "--abbrev-ref", "HEAD"])).trim() || "HEAD";
    const rawReqBranch = String(requestedBranch || "").trim();
    if (rawReqBranch) {
      const validBranch = validateGitBranchName(rawReqBranch);
      if (!validBranch) {
        throw new Error("Tên nhánh Git không hợp lệ (chỉ dùng chữ, số, ., _, /, -).");
      }
      if (validBranch !== currentBranch) {
        let localExists = false;
        try {
          await execFileAsync("git", ["-C", topLevel, "show-ref", "--verify", "--quiet", `refs/heads/${validBranch}`], {
            timeout: 4000,
          });
          localExists = true;
        } catch {
          localExists = false;
        }
        if (localExists) {
          await gitExec(["checkout", validBranch]);
        } else if (createBranch) {
          await gitExec(["checkout", "-b", validBranch]);
        } else {
          throw new Error(`Nhánh '${validBranch}' chưa tồn tại cục bộ.`);
        }
        currentBranch = validBranch;
      }
    }

    if (currentBranch === "HEAD") {
      throw new Error("HEAD đang detached — vui lòng nhập tên nhánh mới để commit và push.");
    }

    const validatedFiles = [];
    if (Array.isArray(requestedFiles) && requestedFiles.length > 0) {
      for (const rawF of requestedFiles.slice(0, 200)) {
        const fp = String(rawF || "").trim();
        if (!fp || fp.startsWith("-")) {
          throw new Error("Đường dẫn file stage không hợp lệ.");
        }
        const abs = path.resolve(topLevel, fp);
        const rel = path.relative(topLevel, abs);
        if (!rel || rel.startsWith("..") || path.isAbsolute(rel)) {
          throw new Error("Đường dẫn file vượt ra ngoài phạm vi repo.");
        }
        validatedFiles.push(rel);
      }
    }

    const statusBefore = (await gitExec(["status", "--porcelain=v1"])).trim();
    if (statusBefore) {
      if (validatedFiles.length > 0) {
        await gitExec(["add", "--", ...validatedFiles]);
      } else {
        await gitExec(["add", "-A"]);
      }
    }

    let hasStaged = false;
    try {
      await execFileAsync("git", ["-C", topLevel, "diff", "--cached", "--quiet"], { timeout: 5000 });
      hasStaged = false;
    } catch {
      hasStaged = true;
    }

    let committed = false;
    if (hasStaged) {
      if (!cleanMessage) {
        throw new Error("Vui lòng nhập commit message trước khi commit.");
      }
      await gitExec(["commit", "-m", cleanMessage]);
      committed = true;
    } else if (!push) {
      throw new Error("Working tree sạch — không có thay đổi mới để commit.");
    }

    const commitHash = (await gitExec(["rev-parse", "--short", "HEAD"])).trim();
    let pushed = false;
    if (push) {
      const originUrl = (await gitExec(["remote", "get-url", "origin"]).catch(() => "")).trim();
      if (!originUrl) {
        throw new Error("Repo chưa cấu hình remote 'origin' để push.");
      }
      const validPushBranch = validateGitBranchName(currentBranch);
      if (!validPushBranch) {
        throw new Error("Tên nhánh hiện tại không hợp lệ để push.");
      }
      await gitExec(["push", "-u", "origin", validPushBranch], 30_000);
      pushed = true;
    }

    return {
      ok: true,
      repoPath: topLevel,
      branch: currentBranch,
      commitHash,
      committed,
      pushed,
      remoteOriginBranchExists: pushed,
    };
  }

  async function ensureWritableRun(envName, preferredRunId, objective) {
    let portalHandle = await ensurePortalTerminal(envName);
    const useRun = async (id, handle) => {
      if (envName) {
        return runCliJson(["orchestration", "run-use", "--id", id, "--from", handle, "--environment", envName], 8000);
      }
      return mutateLocal("orchestration.runUse", { id, from: handle });
    };

    if (preferredRunId) {
      try {
        await useRun(preferredRunId, portalHandle);
        return { runId: preferredRunId, portalHandle };
      } catch (err) {
        if (/not found|stable_pane/i.test(err.message)) {
          portalHandle = await ensurePortalTerminal(envName, true);
          try {
            await useRun(preferredRunId, portalHandle);
            return { runId: preferredRunId, portalHandle };
          } catch {
            /* fall through to portal run */
          }
        }
        /* preferredRunId coordinated by another agent/session -> create/reuse Portal run */
      }
    }

    const { runs } = await listAllRuns();
    const portalRun = runs.find(
      (r) =>
        (r._env || null) === (envName || null) &&
        (r.coordinatorHandle === portalHandle || (r.objective || "").startsWith("AgentOS"))
    );
    if (portalRun) {
      try {
        await useRun(portalRun.id, portalHandle);
        return { runId: portalRun.id, portalHandle };
      } catch {
        /* create a fresh run below */
      }
    }

    const objText = objective || "AgentOS Team Workspace";
    const created = envName
      ? await runCliJson(["orchestration", "run-create", "--objective", objText, "--from", portalHandle, "--environment", envName], 8000)
      : await mutateLocal("orchestration.runCreate", { objective: objText, from: portalHandle });
    const newRunId = created?.run?.id;
    if (!newRunId) throw new Error("orchestration.runCreate did not return run id");
    invalidateOrchestrationCaches(envName);
    return { runId: newRunId, portalHandle };
  }

  async function createAndDispatchTask({ spec, title, deps = [], runId = null, botId = null, environment = null, objective = null }) {
    let envName = environment || null;
    if (!envName && botId) {
      envName = await findSessionEnv(botId);
    }
    if (!envName && runId) {
      const { runs } = await listAllRuns();
      const matched = runs.find((r) => r.id === runId);
      if (matched) envName = matched._env || null;
    }

    const { runId: targetRunId, portalHandle } = await ensureWritableRun(envName, runId, objective);
    const depsList = Array.isArray(deps) ? deps.map(String).filter(Boolean) : [];
    let createdTask;
    if (envName) {
      const args = [
        "orchestration",
        "task-create",
        "--spec",
        spec,
        "--run",
        targetRunId,
        "--from",
        portalHandle,
        "--environment",
        envName,
      ];
      if (title) args.push("--task-title", title);
      if (depsList.length > 0) args.push("--deps", JSON.stringify(depsList));
      const res = await runCliJson(args, 10_000);
      createdTask = res?.task || res;
    } else {
      const params = {
        spec,
        run: targetRunId,
        callerTerminalHandle: portalHandle,
      };
      if (title) params.taskTitle = title;
      if (depsList.length > 0) params.deps = JSON.stringify(depsList);
      const res = await mutateLocal("orchestration.taskCreate", params);
      createdTask = res?.task || res;
    }

    invalidateOrchestrationCaches(envName);
    let dispatched = false;
    let queued = false;
    let dispatchError = null;

    if (botId && createdTask?.id) {
      // Only dispatch immediately when task is ready (or no blocking deps); if blocked on deps, task remains queued in DAG
      const hasDeps = depsList.length > 0 && createdTask.status !== "ready";
      if (!hasDeps) {
        try {
          if (envName) {
            await runCliJson(
              [
                "orchestration",
                "dispatch",
                "--task",
                createdTask.id,
                "--run",
                targetRunId,
                "--to",
                `orca_session_id:${botId}`,
                "--from",
                portalHandle,
                "--inject",
                "--environment",
                envName,
              ],
              12_000
            );
          } else {
            await mutateLocal("orchestration.dispatch", {
              task: createdTask.id,
              run: targetRunId,
              to: `orca_session_id:${botId}`,
              from: portalHandle,
              inject: true,
            });
          }
          dispatched = true;
        } catch (err) {
          dispatchError = err.message;
          if (/active dispatch|already dispatched|does not coordinate/i.test(err.message)) {
            queued = true;
          }
        }
        invalidateOrchestrationCaches(envName);
      }
    }

    return {
      taskId: createdTask?.id || `task-${Date.now()}`,
      title: createdTask?.task_title || createdTask?.display_name || title || spec.slice(0, 80),
      status: createdTask?.status || "ready",
      runId: createdTask?.run_id || targetRunId,
      environment: envName,
      botId,
      dispatched,
      queued,
      ...(dispatchError ? { dispatchError } : {}),
    };
  }

  async function dispatchTask({ taskId, runId = null, botId = null, environment = null }) {
    if (!taskId || !botId) {
      throw new Error("taskId and botId are required to dispatch");
    }
    let envName = environment || null;
    if (!envName && botId) {
      envName = await findSessionEnv(botId);
    }
    const { runId: targetRunId, portalHandle } = await ensureWritableRun(envName, runId);
    if (envName) {
      await runCliJson(
        [
          "orchestration",
          "dispatch",
          "--task",
          taskId,
          "--run",
          targetRunId,
          "--to",
          `orca_session_id:${botId}`,
          "--from",
          portalHandle,
          "--inject",
          "--environment",
          envName,
        ],
        12_000
      );
    } else {
      await mutateLocal("orchestration.dispatch", {
        task: taskId,
        run: targetRunId,
        to: `orca_session_id:${botId}`,
        from: portalHandle,
        inject: true,
      });
    }
    invalidateOrchestrationCaches(envName);
    return { ok: true, taskId, runId: targetRunId, botId, environment: envName, dispatched: true };
  }

  async function cancelTask({ taskId, runId = null, environment = null }) {
    if (!taskId) throw new Error("taskId is required to cancel");
    const envName = environment || null;
    const { runId: targetRunId, portalHandle } = await ensureWritableRun(envName, runId);
    try {
      if (envName) {
        await runCliJson(
          [
            "orchestration",
            "task-cancel",
            "--task",
            taskId,
            "--run",
            targetRunId,
            "--from",
            portalHandle,
            "--environment",
            envName,
          ],
          10_000
        );
      } else {
        await mutateLocal("orchestration.taskCancel", {
          task: taskId,
          run: targetRunId,
          from: portalHandle,
        });
      }
      invalidateOrchestrationCaches(envName);
      return { ok: true, taskId, runId: targetRunId, environment: envName, status: "cancelled" };
    } catch (err) {
      const msg = String(err?.message || err);
      if (/unknown method|unknown command|not found|unsupported|invalid command|method .* not/i.test(msg)) {
        const unsupportedErr = new Error(
          `Orca v${DEFAULT_ORCA_VERSION} chưa hỗ trợ hủy task trực tiếp qua RPC/CLI (${msg})`
        );
        unsupportedErr.code = "unsupported";
        throw unsupportedErr;
      }
      throw err;
    }
  }

  async function createGate({ taskId, runId = null, question, options = ["approve", "reject"], environment = null }) {
    const { runs } = await listAllRuns();
    let targetRun = runId ? runs.find((r) => r.id === runId) : null;
    let envName = environment || targetRun?._env || null;
    if (!targetRun && taskId) {
      const { tasks } = await listAllTasks({ includeCompleted: true });
      const t = tasks.find((x) => x.taskId === taskId);
      if (t) {
        envName = t.environment || null;
        targetRun = runs.find((r) => r.id === t.runId) || null;
      }
    }
    const { runId: targetRunId, portalHandle } = await ensureWritableRun(envName, targetRun?.id || runId);
    const optsArray = Array.isArray(options) && options.length > 0 ? options.map(String) : ["approve", "reject"];
    let res;
    if (envName) {
      res = await runCliJson(
        [
          "orchestration",
          "gate-create",
          "--task",
          taskId,
          "--question",
          question,
          "--options",
          JSON.stringify(optsArray),
          "--from",
          portalHandle,
          "--environment",
          envName,
        ],
        10_000
      );
    } else {
      res = await mutateLocal("orchestration.gateCreate", {
        task: taskId,
        run: targetRunId,
        question,
        options: JSON.stringify(optsArray),
        from: portalHandle,
      });
    }
    invalidateOrchestrationCaches(envName);
    return res?.gate || res;
  }

  async function resolveGateRpc({ gateId, resolution, note = "" }) {
    const gates = await listAllGates();
    const gate = gates.find((g) => g.gateId === gateId);
    if (!gate) return null;
    const envName = gate.environment || null;
    const handle = gate.coordinatorHandle;
    const cleanNote = String(note || "").trim();

    if (handle && handle.startsWith("orca_session_id:")) {
      const sid = handle.slice("orca_session_id:".length);
      const relayText =
        `[GATE] Duyệt hộ gate từ AgentOS.\n` +
        `gate: ${gateId}\n` +
        `question: ${gate.question}\n` +
        `resolution: ${resolution}\n` +
        (cleanNote ? `note: ${cleanNote}\n` : "") +
        `Chạy: orchestration gate-resolve --id ${gateId} --resolution ${JSON.stringify(resolution)}`;
      await sendAgent(sid, relayText);
      return {
        mode: "relayed",
        gateId,
        botId: sid,
        note: cleanNote || "Coordinator là chat bot — đã chuyển yêu cầu duyệt tới session bot.",
      };
    }

    const fromHandle = handle || (await ensurePortalTerminal(envName));
    if (envName) {
      await runCliJson(
        [
          "orchestration",
          "gate-resolve",
          "--id",
          gateId,
          "--resolution",
          resolution,
          "--from",
          fromHandle,
          "--environment",
          envName,
        ],
        10_000
      );
    } else {
      await mutateLocal("orchestration.gateResolve", {
        id: gateId,
        resolution,
        run: gate.runId,
        from: fromHandle,
      });
    }
    invalidateOrchestrationCaches(envName);
    return { mode: "direct", gateId, resolution, ...(cleanNote ? { note: cleanNote } : {}) };
  }

  async function addEnvironment({ name, pairingCode }) {
    const trimmedName = String(name || "").trim();
    const trimmedCode = String(pairingCode || "").trim();
    if (!trimmedName || !trimmedCode) {
      throw new Error("Tên host và pairing code là bắt buộc.");
    }
    if (trimmedName.toLowerCase() === "local") {
      throw new Error("Tên 'local' được hệ thống giữ riêng — vui lòng chọn tên khác.");
    }
    const res = await runCliJson(
      ["environment", "add", "--name", trimmedName, "--pairing-code", trimmedCode],
      20_000
    );
    envCache.ts = 0;
    remoteReposCache.delete(trimmedName);
    remoteAgentsCache.delete(trimmedName);
    remoteRunsCache.delete(trimmedName);
    syncOrcaPersistState();
    const environments = await listEnvironments(true);
    return {
      ok: true,
      environment: res?.environment || environments.find((e) => e.name === trimmedName) || null,
      updatedExisting: Boolean(res?.updatedExisting),
      environments,
    };
  }

  async function removeEnvironment(selector) {
    const trimmed = String(selector || "").trim();
    if (!trimmed) throw new Error("Thiếu tên hoặc id host cần gỡ.");
    await runCliJson(["environment", "rm", "--environment", trimmed], 10_000);
    envCache.ts = 0;
    remoteReposCache.clear();
    remoteAgentsCache.clear();
    remoteRunsCache.clear();
    syncOrcaPersistState();
    const environments = await listEnvironments(true);
    return { ok: true, environments };
  }

  async function createPairingOffer({ address = "", rotate = false, mobile = false } = {}) {
    await ensureStarted();
    const alive = await probeAlive();
    if (!alive) {
      return {
        available: false,
        reason: "orcad_not_running",
        guidance: "Orca runtime chưa sẵn sàng trên máy chủ này.",
      };
    }
    const rawAddr = String(address || "").trim();
    const effectiveAddr =
      rawAddr ||
      (ngrokDomain ? ngrokDomain : "") ||
      (tunnelUrl ? tunnelUrl.replace(/^wss:\/\//i, "").replace(/^https:\/\//i, "") : "");
    const args = ["pair"];
    if (mobile) args.push("--mobile");
    if (rotate) args.push("--rotate");
    if (effectiveAddr) args.push("--address", effectiveAddr);
    const res = await runCliJson(args, 10_000);
    return {
      available: Boolean(res?.available ?? res?.pairingUrl),
      scope: res?.scope || (mobile ? "mobile" : "runtime"),
      pairingUrl: res?.pairingUrl || null,
      endpoint: res?.endpoint || (effectiveAddr ? `wss://${effectiveAddr}` : null),
      deviceId: res?.deviceId || null,
      webClientUrl: res?.webClientUrl || null,
      reason: res?.reason || null,
      guidance: res?.guidance || null,
    };
  }

  function status() {
    const meta = readRuntimeMeta(dataDir);
    const savedTunnel = tunnelEnabled ? readTunnelState() : null;
    const activeNgrokPid = ngrokToken ? readNgrokPid() : null;
    const activeCfPid = !ngrokToken && tunnelEnabled ? readTunnelPid() : null;
    const ngrokRunning = Boolean(activeNgrokPid && isPidAlive(activeNgrokPid));
    const cfRunning = Boolean(activeCfPid && isPidAlive(activeCfPid));
    const activeTunnelUrl =
      ngrokRunning || cfRunning ? savedTunnel?.wsUrl || tunnelUrl : tunnelUrl;
    return {
      installed: Boolean(resolveCliBin()),
      running: Boolean(meta && (child || (sock && !sock.destroyed) || ngrokRunning || cfRunning)),
      recovering: Boolean(startingPromise || restartTimer),
      watchdogActive: Boolean(watchdogTimer),
      restartAttempts,
      lastRestartAt: lastRestartAt || null,
      lastHealthOkAt: lastHealthOkAt || null,
      lastExitCode,
      lastWatchdogError,
      runtimeId: meta?.runtimeId || null,
      wsEndpoint: meta?.wsEndpoint || null,
      unixEndpoint: meta?.unixEndpoint || null,
      allowPublic,
      tunnelEnabled,
      tunnelUrl: activeTunnelUrl || null,
      tunnelError: tunnelError || null,
      orcaVersion: DEFAULT_ORCA_VERSION,
      maxListedRuns,
      ngrokRunning,
      ngrokDomain: ngrokDomain || null,
      ngrokTokenConfigured: Boolean(ngrokToken),
      dataDir,
      orcaPersisted: fs.existsSync(path.join(orcaPersistDir, "orca-e2ee-keypair.json")),
    };
  }

  function stop() {
    stopped = true;
    clearRestartTimer();
    if (watchdogTimer) {
      clearInterval(watchdogTimer);
      watchdogTimer = null;
    }
    clearTunnelPoll();
    if (persistSyncTimer) {
      clearInterval(persistSyncTimer);
      persistSyncTimer = null;
    }
    syncOrcaPersistState();
    failAll(new Error("orca bridge stopped"));
    resetSocket();
    if (!tunnelEnabled) {
      if (tunnelChild) {
        try {
          tunnelChild.kill("SIGTERM");
        } catch {
          /* ignore */
        }
        tunnelChild = null;
        tunnelUrl = null;
        writeTunnelState(null);
      }
      if (child) {
        try {
          child.kill("SIGTERM");
        } catch {
          /* ignore */
        }
        child = null;
      }
    }
  }

  return {
    call,
    ensureStarted,
    probeAlive,
    checkHealthAndRecover,
    triggerRecovery,
    listEnvironments,
    addEnvironment,
    removeEnvironment,
    createPairingOffer,
    listAllRepos,
    listAllAgents,
    listAllAgentsWithStatus,
    probeEnvironment,
    getEnvironmentHealth,
    listAllTerminals,
    listTerminals: listAllTerminals,
    listAllRuns,
    listAllTasks,
    listAllGates,
    getGateDiffSummary,
    getGitCommitFeed,
    getGitCommitDiff,
    getGitWorkingTree,
    syncGitBranch,
    discoverLocalChecks,
    runLocalRepoCheck,
    commitAndPushGitChanges,
    createAndDispatchTask,
    dispatchTask,
    cancelTask,
    createGate,
    resolveGateRpc,
    readAgent,
    sendAgent,
    readTerminal,
    sendTerminal,
    launchAgent,
    status,
    stop,
    getMeta: () => readRuntimeMeta(dataDir),
  };
}
