import fs from "node:fs";
import http from "node:http";
import https from "node:https";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { createMockApiMiddleware } from "./services/ui-v2/mockApi.mjs";
import { createOrcaBridge, DEFAULT_DATA_DIR } from "./services/ui-v2/orcaBridge.mjs";
import { createBackendSupervisor } from "./services/ui-v2/backendSupervisor.mjs";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const DIST_DIR = path.join(__dirname, "services", "ui-v2", "dist");
const PORT = Number(process.env.PORT || 3000);
const HOST = process.env.HOST || "0.0.0.0";
const PROXY_TARGET = process.env.API_PROXY_TARGET || "";

const MIME_TYPES = {
  ".html": "text/html; charset=utf-8",
  ".js": "application/javascript; charset=utf-8",
  ".mjs": "application/javascript; charset=utf-8",
  ".css": "text/css; charset=utf-8",
  ".json": "application/json; charset=utf-8",
  ".svg": "image/svg+xml",
  ".png": "image/png",
  ".jpg": "image/jpeg",
  ".jpeg": "image/jpeg",
  ".webp": "image/webp",
  ".ico": "image/x-icon",
  ".woff": "font/woff",
  ".woff2": "font/woff2",
  ".glb": "model/gltf-binary",
  ".txt": "text/plain; charset=utf-8",
};

if (!PROXY_TARGET && !process.env.ORCA_AUTO_PROVISION) {
  process.env.ORCA_AUTO_PROVISION = "0";
}
const orca = PROXY_TARGET ? null : createOrcaBridge();
const backend = PROXY_TARGET ? null : createBackendSupervisor({ orcaDataDir: DEFAULT_DATA_DIR });
if (orca) {
  void orca.ensureStarted();
}
if (backend) {
  void backend.ensureStarted();
}
const apiMiddleware = PROXY_TARGET ? null : createMockApiMiddleware(orca, backend);

function proxyApiRequest(req, res) {
  const target = new URL(PROXY_TARGET);
  const strippedPath = (req.url || "/").replace(/^\/api/, "") || "/";
  const upstreamUrl = new URL(strippedPath, target);
  const client = upstreamUrl.protocol === "https:" ? https : http;
  const headers = { ...req.headers, host: upstreamUrl.host };
  const upstreamReq = client.request(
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
      res.end(JSON.stringify({ detail: `API proxy error: ${err.message}` }));
    }
  });
  req.pipe(upstreamReq);
}

function sendFile(res, filePath) {
  const ext = path.extname(filePath).toLowerCase();
  const contentType = MIME_TYPES[ext] || "application/octet-stream";
  const isImmutableAsset = filePath.includes(`${path.sep}assets${path.sep}`);
  res.writeHead(200, {
    "content-type": contentType,
    "cache-control": isImmutableAsset ? "public, max-age=31536000, immutable" : "no-cache",
  });
  fs.createReadStream(filePath).pipe(res);
}

function serveStatic(req, res) {
  const reqPath = decodeURIComponent((req.url || "/").split("?")[0]);
  const safeRel = path.posix.normalize(reqPath).replace(/^\/+/, "");
  const candidate = path.resolve(DIST_DIR, safeRel);
  if (!candidate.startsWith(DIST_DIR)) {
    res.writeHead(403);
    res.end("Forbidden");
    return;
  }

  let targetFile = candidate;
  if (fs.existsSync(targetFile) && fs.statSync(targetFile).isDirectory()) {
    targetFile = path.join(targetFile, "index.html");
  }

  if (fs.existsSync(targetFile) && fs.statSync(targetFile).isFile()) {
    sendFile(res, targetFile);
    return;
  }

  if (path.extname(safeRel)) {
    res.writeHead(404);
    res.end("Not found");
    return;
  }

  const indexFile = path.join(DIST_DIR, "index.html");
  if (fs.existsSync(indexFile)) {
    sendFile(res, indexFile);
    return;
  }

  res.writeHead(503, { "content-type": "text/plain; charset=utf-8" });
  res.end("Build output missing: run npm run build first.");
}

const server = http.createServer(async (req, res) => {
  const urlPath = req.url || "/";
  if (urlPath === "/healthz" || urlPath.startsWith("/healthz?")) {
    const orcaAlive = orca ? await orca.probeAlive().catch(() => false) : false;
    if (orca && !orcaAlive) {
      orca.triggerRecovery?.();
    }
    const orcaStatus = orca ? orca.status() : null;
    res.writeHead(200, {
      "content-type": "application/json; charset=utf-8",
      "cache-control": "no-store",
    });
    res.end(
      JSON.stringify({
        status: "ok",
        uptimeSec: Math.round(process.uptime()),
        orca: orcaStatus
          ? {
              alive: orcaAlive,
              installed: orcaStatus.installed,
              running: orcaStatus.running,
              recovering: orcaStatus.recovering,
              watchdogActive: orcaStatus.watchdogActive,
              restartAttempts: orcaStatus.restartAttempts,
              lastWatchdogError: orcaStatus.lastWatchdogError,
            }
          : null,
        backend: backend ? backend.status() : null,
      }),
    );
    return;
  }
  if (urlPath.startsWith("/api/") || urlPath === "/api") {
    if (PROXY_TARGET) {
      proxyApiRequest(req, res);
      return;
    }
    const pathname = urlPath.split("?")[0];
    if (backend?.shouldProxyPath(pathname)) {
      backend.proxyRequest(req, res);
      return;
    }
    if (apiMiddleware) {
      void apiMiddleware(req, res, () => serveStatic(req, res));
      return;
    }
  }
  serveStatic(req, res);
});

server.listen(PORT, HOST, () => {
  console.log(`[agentos] listening on http://${HOST}:${PORT}`);
});

function shutdown() {
  backend?.stop();
  orca?.stop();
  server.closeAllConnections?.();
  server.close(() => process.exit(0));
}

process.on("SIGINT", shutdown);
process.on("SIGTERM", shutdown);
