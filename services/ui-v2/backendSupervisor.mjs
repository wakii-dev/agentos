/**
 * Node.js KeepAlive supervisor for the real AgentOS FastAPI control plane
 * (`services/api/app.py`) + gated Neon PostgreSQL migration (`services.runtime.migrate`).
 *
 * Inheriting `process.env` from the Vite / Node server guarantees AI Studio
 * Secrets (`AGENTOS_DB_URL`, `AGENTOS_DB_MIGRATE_URL`, `AGENTOS_AUTH_SECRET`)
 * reach Python without ever printing or persisting secret values to disk/logs.
 */

import { spawn } from "node:child_process";
import crypto from "node:crypto";
import fs from "node:fs";
import http from "node:http";
import path from "node:path";
import { fileURLToPath } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const REPO_ROOT = path.resolve(__dirname, "../..");
const VENV_PYTHON = path.join(REPO_ROOT, ".venv", "bin", "python");
const LOG_DIR = path.join(REPO_ROOT, ".orca");
const LOG_FILE = path.join(LOG_DIR, "backend.log");
const MIGRATE_STAMP = path.join(LOG_DIR, "neon-migrated.stamp");
const API_HOST = "127.0.0.1";
const API_PORT = Number(process.env.AGENTOS_API_PORT || 8090);
const API_BASE = `http://${API_HOST}:${API_PORT}`;

// Always handled by local OrcaBridge because remote paired VPS aggregation
// and tunnel state live in the Node Orca supervisor.
const ORCA_BRIDGE_ONLY_PATHS = new Set([
  "/api/orca/status",
  "/api/orca/environments",
  "/api/orca/pair",
  "/api/vr-desk/profile",
]);

function appendLog(line) {
  try {
    fs.mkdirSync(LOG_DIR, { recursive: true });
    fs.appendFileSync(LOG_FILE, `[${new Date().toISOString()}] ${line}\n`);
  } catch {
    /* ignore log write failure */
  }
}

function redactText(text) {
  return String(text || "")
    .replace(/postgres(?:ql)?:\/\/[^\s'"]+/gi, "postgresql://[REDACTED]")
    .replace(/Bearer\s+[A-Za-z0-9._-]+/gi, "Bearer [REDACTED]");
}

function checkHealthOnce(timeoutMs = 1500) {
  return new Promise((resolve) => {
    const req = http.get(`${API_BASE}/healthz`, { timeout: timeoutMs }, (res) => {
      const ct = String(res.headers["content-type"] || "");
      let body = "";
      res.on("data", (chunk) => {
        if (body.length < 512) body += chunk.toString("utf8");
      });
      res.on("end", () => {
        if (res.statusCode !== 200 || !ct.includes("application/json")) {
          resolve(false);
          return;
        }
        try {
          const parsed = JSON.parse(body);
          resolve(parsed?.status === "ok");
        } catch {
          resolve(false);
        }
      });
    });
    req.on("error", () => resolve(false));
    req.on("timeout", () => {
      req.destroy();
      resolve(false);
    });
  });
}

export function createBackendSupervisor({ orcaDataDir } = {}) {
  let child = null;
  let stopped = false;
  let started = false;
  let ready = false;
  let migrated = false;
  let lastError = null;
  let restartAttempts = 0;
  let restartTimer = null;
  let healthTimer = null;

  function buildChildEnv() {
    const env = { ...process.env };
    const migrateUrl = (env.AGENTOS_DB_MIGRATE_URL || "").trim();
    const dbUrl = (env.AGENTOS_DB_URL || "").trim();
    if (migrateUrl && !/^postgres(?:ql)?:\/\//i.test(migrateUrl) && /^postgres(?:ql)?:\/\//i.test(dbUrl)) {
      appendLog("ignoring non-DSN AGENTOS_DB_MIGRATE_URL; falling back to AGENTOS_DB_URL");
      delete env.AGENTOS_DB_MIGRATE_URL;
    }
    if (orcaDataDir && !env.ORCA_USER_DATA_PATH) {
      env.ORCA_USER_DATA_PATH = orcaDataDir;
    }
    env.PYTHONUNBUFFERED = "1";
    env.PYTHONPATH = REPO_ROOT;
    return env;
  }

  function hasRequiredConfig() {
    const dbUrl = (process.env.AGENTOS_DB_URL || process.env.AGENTOS_DB_MIGRATE_URL || "").trim();
    const authSecret = (process.env.AGENTOS_AUTH_SECRET || "").trim();
    return Boolean(
      dbUrl.startsWith("postgres") &&
        authSecret.length > 0 &&
        fs.existsSync(VENV_PYTHON),
    );
  }

  function computeDbFingerprint() {
    const raw = (process.env.AGENTOS_DB_URL || process.env.AGENTOS_DB_MIGRATE_URL || "").trim();
    if (!raw) return "";
    return crypto.createHash("sha256").update(raw).digest("hex").slice(0, 16);
  }

  function hasValidMigrateStamp() {
    try {
      const fp = computeDbFingerprint();
      if (!fp || !fs.existsSync(MIGRATE_STAMP)) return false;
      return fs.readFileSync(MIGRATE_STAMP, "utf8").trim() === fp;
    } catch {
      return false;
    }
  }

  function writeMigrateStamp() {
    try {
      const fp = computeDbFingerprint();
      if (!fp) return;
      fs.mkdirSync(LOG_DIR, { recursive: true });
      fs.writeFileSync(MIGRATE_STAMP, `${fp}\n`, "utf8");
    } catch {
      /* ignore */
    }
  }

  function runMigration() {
    return new Promise((resolve) => {
      appendLog("starting gated migration: services.runtime.migrate");
      const proc = spawn(VENV_PYTHON, ["-m", "services.runtime.migrate"], {
        cwd: REPO_ROOT,
        env: buildChildEnv(),
        stdio: ["ignore", "pipe", "pipe"],
      });
      proc.stdout.on("data", (chunk) => appendLog(`[migrate] ${redactText(chunk).trim()}`));
      proc.stderr.on("data", (chunk) => appendLog(`[migrate:err] ${redactText(chunk).trim()}`));
      proc.on("error", (err) => {
        lastError = `migrate spawn failed: ${err.message}`;
        appendLog(lastError);
        resolve(false);
      });
      proc.on("exit", (code) => {
        if (code === 0) {
          migrated = true;
          lastError = null;
          writeMigrateStamp();
          appendLog("migration succeeded");
          resolve(true);
        } else {
          lastError = `migration exited with code ${code}`;
          appendLog(lastError);
          resolve(false);
        }
      });
    });
  }

  function scheduleRestart() {
    if (stopped || restartTimer) return;
    restartAttempts += 1;
    const delayMs = Math.min(15_000, 1000 * Math.pow(2, Math.min(restartAttempts - 1, 4)));
    appendLog(`scheduling backend restart in ${delayMs}ms (attempt ${restartAttempts})`);
    restartTimer = setTimeout(() => {
      restartTimer = null;
      void spawnUvicorn();
    }, delayMs);
  }

  async function spawnUvicorn() {
    if (stopped) return;
    if (await checkHealthOnce()) {
      ready = true;
      restartAttempts = 0;
      return;
    }
    if (!migrated) {
      if (hasValidMigrateStamp()) {
        migrated = true;
        appendLog("migration stamp matches current DB — skipping re-migration");
      } else {
        const ok = await runMigration();
        if (!ok) {
          // Still try again later so transient Neon wake-up succeeds automatically
          scheduleRestart();
          return;
        }
      }
    }
    appendLog(`starting uvicorn services.api.app:app on ${API_HOST}:${API_PORT}`);
    const proc = spawn(
      VENV_PYTHON,
      [
        "-m",
        "uvicorn",
        "services.api.app:app",
        "--host",
        API_HOST,
        "--port",
        String(API_PORT),
        "--log-level",
        "warning",
      ],
      {
        cwd: REPO_ROOT,
        env: buildChildEnv(),
        stdio: ["ignore", "pipe", "pipe"],
      },
    );
    child = proc;
    proc.stdout.on("data", (chunk) => appendLog(`[api] ${redactText(chunk).trim()}`));
    proc.stderr.on("data", (chunk) => appendLog(`[api:err] ${redactText(chunk).trim()}`));
    proc.on("error", (err) => {
      ready = false;
      lastError = `uvicorn spawn failed: ${err.message}`;
      appendLog(lastError);
      child = null;
      scheduleRestart();
    });
    proc.on("exit", (code, signal) => {
      ready = false;
      child = null;
      if (!stopped) {
        lastError = `uvicorn exited code=${code} signal=${signal}`;
        appendLog(lastError);
        scheduleRestart();
      }
    });
  }

  function startHealthLoop() {
    if (healthTimer) return;
    healthTimer = setInterval(async () => {
      if (stopped) return;
      const ok = await checkHealthOnce(1500);
      ready = ok;
      if (ok) {
        restartAttempts = 0;
        lastError = null;
      }
    }, 5000);
  }

  async function ensureStarted() {
    if (started || stopped) return;
    if (!hasRequiredConfig()) {
      appendLog("backend supervisor skipped: missing DB/AUTH config or .venv");
      return;
    }
    started = true;
    startHealthLoop();
    await spawnUvicorn();
  }

  function isBridgeChatPath(pathname) {
    return /^\/api\/chat\/[^/]+$/.test(pathname) || /^\/api\/bots\/[^/]+\/chat\/history$/.test(pathname);
  }

  function getAuthenticatedUserEmail(req, timeoutMs = 2500) {
    return new Promise((resolve) => {
      const cookie = req.headers?.cookie || "";
      if (!cookie) {
        resolve(null);
        return;
      }
      const upstreamReq = http.get(
        `${API_BASE}/auth/me`,
        { timeout: timeoutMs, headers: { cookie } },
        (upstreamRes) => {
          if (upstreamRes.statusCode !== 200) {
            upstreamRes.resume();
            resolve(null);
            return;
          }
          let body = "";
          upstreamRes.on("data", (chunk) => {
            if (body.length < 8192) body += chunk.toString("utf8");
          });
          upstreamRes.on("end", () => {
            try {
              const parsed = JSON.parse(body);
              const email = typeof parsed?.email === "string" ? parsed.email.trim().toLowerCase() : "";
              resolve(email || null);
            } catch {
              resolve(null);
            }
          });
        },
      );
      upstreamReq.on("error", () => resolve(null));
      upstreamReq.on("timeout", () => {
        upstreamReq.destroy();
        resolve(null);
      });
    });
  }

  function verifySessionCookie(req, timeoutMs = 2500) {
    return getAuthenticatedUserEmail(req, timeoutMs).then((email) => Boolean(email));
  }

  function isLocalOnlyPath(pathname) {
    if (!pathname.startsWith("/api/")) return true;
    if (ORCA_BRIDGE_ONLY_PATHS.has(pathname)) return true;
    if (pathname.startsWith("/api/orca/environments/")) return true;
    if (pathname === "/api/company/live") return true;
    if (pathname === "/api/bots/registry" || pathname.startsWith("/api/bots/registry/")) return true;
    if (/^\/api\/bots\/[^/]+\/(spawn|drain|scorecard)$/.test(pathname)) return true;
    return false;
  }

  function shouldProxyPath(pathname) {
    if (!ready) return false;
    return !isLocalOnlyPath(pathname);
  }

  async function waitUntilReady(timeoutMs = 8000) {
    if (ready) return true;
    if (!hasRequiredConfig() || stopped) return false;
    const deadline = Date.now() + timeoutMs;
    while (!stopped && Date.now() < deadline) {
      if (await checkHealthOnce(800)) {
        ready = true;
        restartAttempts = 0;
        lastError = null;
        return true;
      }
      await new Promise((r) => setTimeout(r, 250));
    }
    return ready;
  }

  function proxyRequest(req, res) {
    const rawUrl = req.url || "/";
    const stripped = rawUrl.replace(/^\/api/, "") || "/";
    const upstreamUrl = new URL(stripped, API_BASE);
    const headers = { ...req.headers, host: upstreamUrl.host };
    const upstreamReq = http.request(
      upstreamUrl,
      { method: req.method, headers },
      (upstreamRes) => {
        res.writeHead(upstreamRes.statusCode || 502, upstreamRes.headers);
        upstreamRes.pipe(res);
      },
    );
    upstreamReq.on("error", (err) => {
      if (!res.headersSent) {
        res.writeHead(502, { "content-type": "application/json; charset=utf-8" });
        res.end(JSON.stringify({ detail: `backend proxy error: ${err.message}` }));
      }
    });
    req.pipe(upstreamReq);
  }

  function status() {
    return {
      configured: hasRequiredConfig(),
      started,
      ready,
      migrated,
      apiBase: API_BASE,
      lastError,
    };
  }

  function stop() {
    stopped = true;
    if (restartTimer) {
      clearTimeout(restartTimer);
      restartTimer = null;
    }
    if (healthTimer) {
      clearInterval(healthTimer);
      healthTimer = null;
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

  return {
    ensureStarted,
    isBridgeChatPath,
    isLocalOnlyPath,
    shouldProxyPath,
    verifySessionCookie,
    getAuthenticatedUserEmail,
    waitUntilReady,
    proxyRequest,
    status,
    stop,
    isReady: () => ready,
  };
}
