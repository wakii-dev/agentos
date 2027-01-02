import crypto from "node:crypto";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const ORCA_DATA_DIR = path.resolve(__dirname, "../../.orca");
const DELIVERIES_FILE = path.resolve(ORCA_DATA_DIR, "ticket-deliveries.json");
const GITLAB_EVENTS_FILE = path.resolve(ORCA_DATA_DIR, "gitlab-events.json");
const REVIEW_STATE_FILE = path.resolve(ORCA_DATA_DIR, "review-state.json");

const MAX_RECENT_EVENTS = 25;
const MAX_FETCH_TIMEOUT_MS = 8000;
const TICKET_KEY_RE = /\b([A-Z][A-Z0-9]{1,11}-\d{1,6})\b/gi;
const TEST_JOB_RE = /(?:^|[\s:_-])(test|tests|spec|unit|e2e|integration|jest|vitest|pytest|qa|check)(?:$|[\s:_-])/i;
const BUILD_JOB_RE = /(?:^|[\s:_-])(build|compile|bundle|package|docker|image|typecheck|lint|deploy)(?:$|[\s:_-])/i;

function isInsideDir(targetPath, baseDir) {
  const resolvedBase = path.resolve(baseDir);
  const resolvedTarget = path.resolve(targetPath);
  return resolvedTarget.startsWith(resolvedBase + path.sep);
}

export function sanitizeHttpUrl(raw) {
  if (raw === null || raw === undefined || raw === "") return null;
  const trimmed = String(raw).trim();
  if (!trimmed || trimmed.length > 2048) return null;
  try {
    const parsed = new URL(trimmed);
    if (parsed.protocol !== "https:" && parsed.protocol !== "http:") return null;
    if (parsed.username || parsed.password) return null;
    return parsed.toString();
  } catch {
    return null;
  }
}

export function isBlockedMetadataOrLoopbackHost(hostname) {
  const host = String(hostname || "").toLowerCase().replace(/^\[|\]$/g, "");
  if (!host) return true;
  if (host === "localhost" || host === "127.0.0.1" || host === "::1" || host === "0.0.0.0") {
    return true;
  }
  if (host === "169.254.169.254" || host.startsWith("169.254.") || host.endsWith(".local")) {
    return true;
  }
  if (host === "metadata.google.internal") return true;
  return false;
}

export function getGitLabConfig(env = process.env) {
  const rawBaseUrl = String(env.GITLAB_BASE_URL || "").trim();
  const normalizedBaseUrl = rawBaseUrl ? rawBaseUrl.replace(/\/+$/, "") : "https://gitlab.com";
  const safeBaseUrl = sanitizeHttpUrl(normalizedBaseUrl);
  let validBaseUrl = null;
  if (safeBaseUrl) {
    try {
      const parsed = new URL(safeBaseUrl);
      if (!isBlockedMetadataOrLoopbackHost(parsed.hostname)) {
        validBaseUrl = parsed.origin + parsed.pathname.replace(/\/+$/, "");
      }
    } catch {
      validBaseUrl = null;
    }
  }
  const token = String(env.GITLAB_TOKEN || "").trim();
  const webhookSecret = String(env.GITLAB_WEBHOOK_SECRET || "").trim();
  const defaultProject = String(env.GITLAB_DEFAULT_PROJECT || "").trim().replace(/^\/+|\/+$/g, "");
  const effectiveBaseUrl = validBaseUrl || "https://gitlab.com";
  const allowedHostsSet = new Set();
  try {
    allowedHostsSet.add(new URL(effectiveBaseUrl).hostname.toLowerCase());
  } catch {
    /* ignore */
  }
  const extraHosts = String(env.GITLAB_ALLOWED_HOSTS || "")
    .split(",")
    .map((h) => h.trim().toLowerCase())
    .filter((h) => h && !isBlockedMetadataOrLoopbackHost(h) && /^[a-z0-9.-]+$/.test(h));
  for (const h of extraHosts) allowedHostsSet.add(h);

  return {
    baseUrl: effectiveBaseUrl,
    baseUrlConfigured: Boolean(validBaseUrl),
    allowedHosts: Array.from(allowedHostsSet),
    tokenSet: token.length > 0,
    webhookSecretSet: webhookSecret.length > 0,
    defaultProject: defaultProject || null,
    configured: Boolean(validBaseUrl && (token.length > 0 || webhookSecret.length > 0)),
    // Internal server-only fields (strip before returning to client)
    _token: token,
    _webhookSecret: webhookSecret,
  };
}

export function resolveEffectiveGitLabBaseUrl(config, detectedBaseUrl) {
  const safe = sanitizeHttpUrl(detectedBaseUrl);
  if (!safe) return config.baseUrl;
  try {
    const parsed = new URL(safe);
    const host = parsed.hostname.toLowerCase();
    if (isBlockedMetadataOrLoopbackHost(host)) return config.baseUrl;
    const allowlist = Array.isArray(config.allowedHosts) ? config.allowedHosts : [];
    if (!allowlist.includes(host)) return config.baseUrl;
    return parsed.origin + parsed.pathname.replace(/\/+$/, "");
  } catch {
    return config.baseUrl;
  }
}

export function publicGitLabStatus(config, recentEvents = []) {
  const latest = recentEvents[0] || null;
  return {
    configured: config.configured,
    baseUrl: config.baseUrl,
    allowedHosts: config.allowedHosts || [],
    defaultProject: config.defaultProject,
    tokenSet: config.tokenSet,
    webhookSecretSet: config.webhookSecretSet,
    webhookPath: "/api/integrations/gitlab/webhook",
    lastWebhookAtMs: latest ? latest.tsMs : null,
    lastWebhookEvent: latest ? latest.event : null,
    recentEvents: recentEvents.slice(0, MAX_RECENT_EVENTS),
  };
}

export function verifyGitLabWebhookToken(providedToken, expectedSecret) {
  const expected = String(expectedSecret || "").trim();
  if (!expected) return { ok: false, reason: "not_configured" };
  const provided = String(providedToken || "");
  if (!provided) return { ok: false, reason: "missing" };
  const hashA = crypto.createHash("sha256").update(provided, "utf8").digest();
  const hashB = crypto.createHash("sha256").update(expected, "utf8").digest();
  const matches = crypto.timingSafeEqual(hashA, hashB);
  return matches ? { ok: true } : { ok: false, reason: "invalid" };
}

export function extractTicketKeys(knownTicketIds, ...texts) {
  const knownByUpper = new Map();
  for (const id of knownTicketIds || []) {
    if (typeof id === "string" && id.trim()) {
      knownByUpper.set(id.trim().toUpperCase(), id.trim());
    }
  }
  const matched = new Set();
  const candidateKeys = new Set();

  for (const raw of texts) {
    if (!raw) continue;
    const text = String(raw);
    const upper = text.toUpperCase();
    for (const [keyUpper, original] of knownByUpper.entries()) {
      if (keyUpper.length >= 2 && upper.includes(keyUpper)) {
        matched.add(original);
      }
    }
    TICKET_KEY_RE.lastIndex = 0;
    let m;
    while ((m = TICKET_KEY_RE.exec(text)) !== null) {
      const k = m[1].toUpperCase();
      candidateKeys.add(k);
      if (knownByUpper.has(k)) matched.add(knownByUpper.get(k));
    }
  }

  return {
    matchedTicketIds: Array.from(matched),
    candidateKeys: Array.from(candidateKeys),
  };
}

function mapGitLabPipelineStatus(rawStatus) {
  const s = String(rawStatus || "").toLowerCase();
  if (s === "success") return "passing";
  if (s === "failed" || s === "canceled" || s === "cancelled") return "failing";
  if (
    s === "created" ||
    s === "waiting_for_resource" ||
    s === "preparing" ||
    s === "pending" ||
    s === "running" ||
    s === "scheduled"
  ) {
    return "pending";
  }
  return "unknown";
}

function mapGitLabMrState(attrs) {
  const state = String(attrs?.state || "").toLowerCase();
  const action = String(attrs?.action || "").toLowerCase();
  const title = String(attrs?.title || "");
  const isDraft = Boolean(
    attrs?.draft ||
      attrs?.work_in_progress ||
      /^(?:draft|wip)\s*:/i.test(title.trim()),
  );
  if (action === "merge" || state === "merged") return "merged";
  if (action === "close" || state === "closed") return "closed";
  if (isDraft) return "draft";
  if (action === "open" || action === "reopen" || state === "opened" || action === "update") {
    return "open";
  }
  return null;
}

function aggregateCheckStatuses(statuses) {
  if (!statuses.length) return null;
  if (statuses.includes("failing")) return "failing";
  if (statuses.includes("pending")) return "pending";
  if (statuses.includes("passing")) return "passing";
  return null;
}

export function normalizeGitLabWebhookEvent(eventHeader, payload) {
  if (!payload || typeof payload !== "object") return null;
  const kind = String(payload.object_kind || payload.event_type || "").toLowerCase();
  const header = String(eventHeader || "").toLowerCase();
  const projectPath = String(payload.project?.path_with_namespace || payload.project?.name || "").trim() || null;

  if (kind === "merge_request" || header.includes("merge request")) {
    const attrs = payload.object_attributes || {};
    const prNumber = Number.isFinite(Number(attrs.iid)) && Number(attrs.iid) > 0
      ? Math.floor(Number(attrs.iid))
      : null;
    const prState = mapGitLabMrState(attrs);
    const branch = String(attrs.source_branch || "").trim() || null;
    const prTitle = String(attrs.title || "").trim().slice(0, 160) || null;
    const prUrl = sanitizeHttpUrl(attrs.url || attrs.web_url);
    const description = String(attrs.description || "").slice(0, 1000);
    const summaryParts = [
      prNumber ? `MR !${prNumber}` : "Merge Request",
      prState ? `(${prState})` : null,
      prTitle ? `— ${prTitle}` : null,
    ].filter(Boolean);
    return {
      event: "merge_request",
      projectPath,
      searchTexts: [branch, prTitle, description].filter(Boolean),
      patch: {
        ...(branch ? { branch } : {}),
        ...(prNumber ? { prNumber } : {}),
        ...(prTitle ? { prTitle } : {}),
        ...(prUrl ? { prUrl } : {}),
        ...(prState ? { prState } : {}),
        summary: summaryParts.join(" ").slice(0, 300),
      },
      title: `GitLab MR${prNumber ? ` !${prNumber}` : ""}`,
      status: prState === "merged" ? "ok" : prState === "closed" ? "warn" : "info",
    };
  }

  if (kind === "pipeline" || header.includes("pipeline")) {
    const attrs = payload.object_attributes || {};
    const pipelineStatus = mapGitLabPipelineStatus(attrs.status);
    const branch = String(attrs.ref || "").trim() || null;
    const ciUrl = sanitizeHttpUrl(
      attrs.url ||
        (payload.project?.web_url && attrs.id
          ? `${String(payload.project.web_url).replace(/\/+$/, "")}/-/pipelines/${attrs.id}`
          : null),
    );
    const commitMsg = String(payload.commit?.message || "").slice(0, 500);
    const mrTitle = String(payload.merge_request?.title || "");
    const mrBranch = String(payload.merge_request?.source_branch || "");
    const builds = Array.isArray(payload.builds) ? payload.builds : [];
    const testStatuses = [];
    const buildStatuses = [];
    for (const b of builds) {
      const label = `${b?.stage || ""} ${b?.name || ""}`;
      const mapped = mapGitLabPipelineStatus(b?.status);
      if (mapped === "unknown") continue;
      if (TEST_JOB_RE.test(label)) testStatuses.push(mapped);
      if (BUILD_JOB_RE.test(label)) buildStatuses.push(mapped);
    }
    const buildStatus = aggregateCheckStatuses(buildStatuses) || pipelineStatus;
    const testStatus = aggregateCheckStatuses(testStatuses) || (builds.length === 0 ? pipelineStatus : null);
    const pipelineId = attrs.id ? `#${attrs.id}` : "";
    return {
      event: "pipeline",
      projectPath,
      searchTexts: [branch, mrBranch, mrTitle, commitMsg].filter(Boolean),
      patch: {
        ...(mrBranch || branch ? { branch: mrBranch || branch } : {}),
        ...(buildStatus ? { buildStatus } : {}),
        ...(testStatus ? { testStatus } : {}),
        ...(ciUrl ? { ciUrl } : {}),
        summary: `GitLab Pipeline ${pipelineId}: ${String(attrs.status || "unknown")}`.trim().slice(0, 300),
      },
      title: `GitLab Pipeline ${pipelineId}`.trim(),
      status: pipelineStatus === "passing" ? "ok" : pipelineStatus === "failing" ? "err" : "info",
    };
  }

  if (kind === "build" || kind === "job" || header.includes("job")) {
    const stage = String(payload.build_stage || "").trim();
    const name = String(payload.build_name || "").trim();
    const label = `${stage} ${name}`;
    const jobStatus = mapGitLabPipelineStatus(payload.build_status);
    const branch = String(payload.ref || "").trim() || null;
    const commitMsg = String(payload.commit?.message || "").slice(0, 500);
    const webUrl = String(payload.repository?.homepage || payload.project?.web_url || "").replace(/\/+$/, "");
    const ciUrl = sanitizeHttpUrl(
      payload.build_id && webUrl ? `${webUrl}/-/jobs/${payload.build_id}` : null,
    );
    const isTest = TEST_JOB_RE.test(label);
    const isBuild = BUILD_JOB_RE.test(label) || !isTest;
    return {
      event: "job",
      projectPath,
      searchTexts: [branch, commitMsg].filter(Boolean),
      patch: {
        ...(branch ? { branch } : {}),
        ...(isBuild ? { buildStatus: jobStatus } : {}),
        ...(isTest ? { testStatus: jobStatus } : {}),
        ...(ciUrl ? { ciUrl } : {}),
        summary: `GitLab Job ${name || stage}: ${String(payload.build_status || "unknown")}`.slice(0, 300),
      },
      title: `GitLab Job ${name || stage}`.trim(),
      status: jobStatus === "passing" ? "ok" : jobStatus === "failing" ? "err" : "info",
    };
  }

  return null;
}

export function mergeDeliveryPatch(prevDelivery, patch, nowMs = Date.now()) {
  const prev = prevDelivery && typeof prevDelivery === "object" ? prevDelivery : {};
  const validPrStates = new Set(["draft", "open", "merged", "closed"]);
  const validCheckStatuses = new Set(["unknown", "pending", "passing", "failing"]);
  const nextPrState = patch.prState !== undefined
    ? (validPrStates.has(patch.prState) ? patch.prState : null)
    : (prev.prState || null);
  const nextBuild = patch.buildStatus !== undefined && validCheckStatuses.has(patch.buildStatus)
    ? patch.buildStatus
    : (prev.buildStatus || "unknown");
  const nextTest = patch.testStatus !== undefined && validCheckStatuses.has(patch.testStatus)
    ? patch.testStatus
    : (prev.testStatus || "unknown");

  return {
    branch: patch.branch !== undefined ? (String(patch.branch || "").trim().slice(0, 120) || null) : (prev.branch || null),
    prNumber: patch.prNumber !== undefined
      ? (Number.isFinite(Number(patch.prNumber)) && Number(patch.prNumber) > 0 ? Math.floor(Number(patch.prNumber)) : null)
      : (prev.prNumber || null),
    prTitle: patch.prTitle !== undefined ? (String(patch.prTitle || "").trim().slice(0, 160) || null) : (prev.prTitle || null),
    prUrl: patch.prUrl !== undefined ? sanitizeHttpUrl(patch.prUrl) : (prev.prUrl || null),
    prState: nextPrState,
    buildStatus: nextBuild,
    testStatus: nextTest,
    testsPassed: patch.testsPassed !== undefined ? patch.testsPassed : (prev.testsPassed ?? null),
    testsTotal: patch.testsTotal !== undefined ? patch.testsTotal : (prev.testsTotal ?? null),
    ciUrl: patch.ciUrl !== undefined ? sanitizeHttpUrl(patch.ciUrl) : (prev.ciUrl || null),
    summary: patch.summary !== undefined ? (String(patch.summary || "").trim().slice(0, 300) || null) : (prev.summary || null),
    updatedAtMs: nowMs,
  };
}

export function loadPersistedDeliveries() {
  try {
    if (!isInsideDir(DELIVERIES_FILE, ORCA_DATA_DIR) || !fs.existsSync(DELIVERIES_FILE)) {
      return {};
    }
    const parsed = JSON.parse(fs.readFileSync(DELIVERIES_FILE, "utf8"));
    return parsed && typeof parsed === "object" && !Array.isArray(parsed) ? parsed : {};
  } catch {
    return {};
  }
}

export function savePersistedDeliveries(tickets) {
  try {
    if (!isInsideDir(DELIVERIES_FILE, ORCA_DATA_DIR)) return;
    fs.mkdirSync(ORCA_DATA_DIR, { recursive: true });
    const map = {};
    for (const tk of tickets || []) {
      if (tk?.id && tk?.delivery && typeof tk.delivery === "object") {
        map[tk.id] = tk.delivery;
      }
    }
    const tmp = `${DELIVERIES_FILE}.tmp-${process.pid}`;
    fs.writeFileSync(tmp, JSON.stringify(map, null, 2), "utf8");
    fs.renameSync(tmp, DELIVERIES_FILE);
  } catch {
    /* ignore disk persistence errors in read-only environments */
  }
}

export function loadPersistedGitLabEvents() {
  try {
    if (!isInsideDir(GITLAB_EVENTS_FILE, ORCA_DATA_DIR) || !fs.existsSync(GITLAB_EVENTS_FILE)) {
      return [];
    }
    const parsed = JSON.parse(fs.readFileSync(GITLAB_EVENTS_FILE, "utf8"));
    return Array.isArray(parsed) ? parsed.slice(0, MAX_RECENT_EVENTS) : [];
  } catch {
    return [];
  }
}

export function savePersistedGitLabEvents(events) {
  try {
    if (!isInsideDir(GITLAB_EVENTS_FILE, ORCA_DATA_DIR)) return;
    fs.mkdirSync(ORCA_DATA_DIR, { recursive: true });
    const tmp = `${GITLAB_EVENTS_FILE}.tmp-${process.pid}`;
    fs.writeFileSync(tmp, JSON.stringify((events || []).slice(0, MAX_RECENT_EVENTS), null, 2), "utf8");
    fs.renameSync(tmp, GITLAB_EVENTS_FILE);
  } catch {
    /* ignore disk persistence errors in read-only environments */
  }
}

export function sanitizeReviewScopeKey(raw) {
  const s = String(raw || "").trim().toLowerCase();
  if (!s || s.length > 120) return null;
  return /^[a-z0-9._:/-]+$/.test(s) ? s : null;
}

export function sanitizeReviewStateEntry(entry) {
  const src = entry && typeof entry === "object" ? entry : {};
  const viewedFiles = Array.isArray(src.viewedFiles)
    ? Array.from(
        new Set(
          src.viewedFiles
            .filter((p) => typeof p === "string" && p.trim().length > 0 && p.length <= 320)
            .map((p) => p.trim()),
        ),
      ).slice(0, 300)
    : [];
  const validKinds = new Set(["fix", "question", "suggestion"]);
  const drafts = Array.isArray(src.drafts)
    ? src.drafts
        .filter((d) => d && typeof d === "object" && typeof d.id === "string" && typeof d.body === "string")
        .slice(0, 150)
        .map((d) => ({
          id: String(d.id).slice(0, 64),
          panelId: String(d.panelId || "").slice(0, 80),
          sourceRef: String(d.sourceRef || "").slice(0, 80),
          filePath: String(d.filePath || "changes").slice(0, 320),
          side: d.side === "old" ? "old" : "new",
          lineNo: typeof d.lineNo === "number" && Number.isFinite(d.lineNo) ? Math.floor(d.lineNo) : null,
          codeLine: String(d.codeLine || "").slice(0, 400),
          kind: validKinds.has(d.kind) ? d.kind : "fix",
          body: String(d.body).trim().slice(0, 1000),
          status: d.status === "sent" ? "sent" : "draft",
          createdAt: typeof d.createdAt === "number" && Number.isFinite(d.createdAt) ? d.createdAt : Date.now(),
        }))
    : [];
  return {
    viewedFiles,
    drafts,
    updatedAtMs: Date.now(),
  };
}

export function loadPersistedReviewState() {
  try {
    if (!isInsideDir(REVIEW_STATE_FILE, ORCA_DATA_DIR) || !fs.existsSync(REVIEW_STATE_FILE)) {
      return {};
    }
    const parsed = JSON.parse(fs.readFileSync(REVIEW_STATE_FILE, "utf8"));
    return parsed && typeof parsed === "object" && !Array.isArray(parsed) ? parsed : {};
  } catch {
    return {};
  }
}

export function savePersistedReviewState(stateMap) {
  try {
    if (!isInsideDir(REVIEW_STATE_FILE, ORCA_DATA_DIR)) return;
    fs.mkdirSync(ORCA_DATA_DIR, { recursive: true });
    const tmp = `${REVIEW_STATE_FILE}.tmp-${process.pid}`;
    fs.writeFileSync(tmp, JSON.stringify(stateMap || {}, null, 2), "utf8");
    fs.renameSync(tmp, REVIEW_STATE_FILE);
  } catch {
    /* ignore disk persistence errors in read-only environments */
  }
}

export function isValidGitLabProjectRef(raw) {
  const ref = String(raw || "").trim().replace(/^\/+|\/+$/g, "");
  if (!ref || ref.length > 200) return false;
  if (!/^[a-zA-Z0-9._-]+(?:\/[a-zA-Z0-9._-]+)*$/.test(ref)) return false;
  const parts = ref.split("/");
  return parts.every((seg) => seg !== "." && seg !== "..");
}

export function parseGitLabRemoteUrl(rawRemoteUrl) {
  const raw = String(rawRemoteUrl || "").trim();
  if (!raw || raw.length > 1024) return null;

  // SCP-style SSH remote: git@gitlab.example.com:group/sub/repo.git
  const scpMatch = raw.match(/^(?:[^@\s/:]+@)?([a-zA-Z0-9.-]+):(.+)$/);
  if (scpMatch && !raw.includes("://")) {
    const host = scpMatch[1].toLowerCase();
    if (isBlockedMetadataOrLoopbackHost(host)) return null;
    const project = scpMatch[2].replace(/\.git$/i, "").replace(/^\/+|\/+$/g, "");
    if (!isValidGitLabProjectRef(project)) return null;
    return { baseUrl: `https://${host}`, host, project };
  }

  try {
    const parsed = new URL(raw);
    if (parsed.protocol !== "https:" && parsed.protocol !== "http:" && parsed.protocol !== "ssh:") {
      return null;
    }
    const host = parsed.hostname.toLowerCase();
    if (isBlockedMetadataOrLoopbackHost(host)) return null;
    const project = decodeURIComponent(parsed.pathname)
      .replace(/\.git$/i, "")
      .replace(/^\/+|\/+$/g, "");
    if (!isValidGitLabProjectRef(project)) return null;
    const scheme = parsed.protocol === "http:" ? "http:" : "https:";
    const portPart = parsed.protocol !== "ssh:" && parsed.port ? `:${parsed.port}` : "";
    return { baseUrl: `${scheme}//${host}${portPart}`, host, project };
  } catch {
    return null;
  }
}

export function resolveProjectFromRepos(repos, repoHint, preferredHost) {
  const list = Array.isArray(repos) ? repos : [];
  const hint = String(repoHint || "").trim().toLowerCase();
  const hostFilter = String(preferredHost || "").trim().toLowerCase();

  const candidates = [];
  for (const r of list) {
    const remoteUrl = r?.gitRemoteIdentity?.remoteUrl || r?.url || "";
    const parsed = parseGitLabRemoteUrl(remoteUrl);
    if (!parsed) continue;
    const pathLower = String(r?.path || "").trim().toLowerCase();
    const nameLower = String(r?.name || r?.displayName || "").trim().toLowerCase();
    const idLower = String(r?.id || r?.orcaRepoId || "").trim().toLowerCase();
    const exactMatch = Boolean(
      hint && (pathLower === hint || nameLower === hint || idLower === hint || pathLower.endsWith(`/${hint}`)),
    );
    const partialMatch = Boolean(hint && !exactMatch && (pathLower.includes(hint) || nameLower.includes(hint)));
    const hostMatch = Boolean(hostFilter && parsed.host === hostFilter);
    const score = (exactMatch ? 100 : partialMatch ? 50 : 0) + (hostMatch ? 10 : 0);
    candidates.push({
      ...parsed,
      repoName: String(r?.displayName || r?.name || pathLower.split("/").pop() || parsed.project),
      repoPath: String(r?.path || ""),
      score,
    });
  }

  if (candidates.length === 0) return null;
  candidates.sort((a, b) => b.score - a.score);
  return candidates[0];
}

export async function fetchGitLabProjectStatus(config, projectOverride) {
  if (!config._token) {
    throw new Error("Thiếu biến môi trường GITLAB_TOKEN trên máy chủ.");
  }
  const rawProject = String(projectOverride || config.defaultProject || "").trim().replace(/^\/+|\/+$/g, "");
  if (!rawProject) {
    throw new Error("Vui lòng nhập đường dẫn project GitLab (vd: group/repo) hoặc đặt GITLAB_DEFAULT_PROJECT.");
  }
  if (!isValidGitLabProjectRef(rawProject)) {
    throw new Error("Đường dẫn project GitLab không hợp lệ.");
  }

  const encodedProject = encodeURIComponent(rawProject);
  const headers = {
    "PRIVATE-TOKEN": config._token,
    accept: "application/json",
  };
  const mrUrl = `${config.baseUrl}/api/v4/projects/${encodedProject}/merge_requests?state=all&order_by=updated_at&sort=desc&per_page=15`;
  const pipeUrl = `${config.baseUrl}/api/v4/projects/${encodedProject}/pipelines?per_page=15`;

  const [mrRes, pipeRes] = await Promise.all([
    fetch(mrUrl, { headers, signal: AbortSignal.timeout(MAX_FETCH_TIMEOUT_MS) }),
    fetch(pipeUrl, { headers, signal: AbortSignal.timeout(MAX_FETCH_TIMEOUT_MS) }),
  ]);

  if (!mrRes.ok) {
    throw new Error(`GitLab MR API trả về HTTP ${mrRes.status}`);
  }
  if (!pipeRes.ok) {
    throw new Error(`GitLab Pipelines API trả về HTTP ${pipeRes.status}`);
  }

  const [rawMrs, rawPipes] = await Promise.all([mrRes.json(), pipeRes.json()]);
  const mergeRequests = Array.isArray(rawMrs)
    ? rawMrs.map((mr) => ({
        iid: Number(mr.iid) || 0,
        title: String(mr.title || "").slice(0, 160),
        state: mapGitLabMrState(mr) || "open",
        sourceBranch: String(mr.source_branch || "").trim(),
        webUrl: sanitizeHttpUrl(mr.web_url),
        updatedAt: mr.updated_at || null,
      }))
    : [];

  const pipelines = Array.isArray(rawPipes)
    ? rawPipes.map((pl) => ({
        id: Number(pl.id) || 0,
        status: mapGitLabPipelineStatus(pl.status),
        rawStatus: String(pl.status || "unknown"),
        ref: String(pl.ref || "").trim(),
        webUrl: sanitizeHttpUrl(pl.web_url),
        updatedAt: pl.updated_at || null,
      }))
    : [];

  return {
    project: rawProject,
    mergeRequests,
    pipelines,
  };
}

export function isValidMrIid(raw) {
  const num = Number(raw);
  return Number.isInteger(num) && num > 0 && num <= 10_000_000;
}

export function isValidJobId(raw) {
  const num = Number(raw);
  return Number.isInteger(num) && num > 0 && num <= 100_000_000_000;
}

export function isValidDiscussionId(raw) {
  const s = String(raw || "").trim();
  return /^[a-zA-Z0-9_-]{4,128}$/.test(s);
}

// Strip ANSI escape sequences and return the tail lines most relevant to failures.
export function extractFailedJobExcerpt(traceText, maxLines = 100) {
  if (!traceText || typeof traceText !== "string") return "";
  // eslint-disable-next-line no-control-regex
  const clean = traceText.replace(/\u001b\[[0-9;]*[A-Za-z]/g, "").replace(/\r/g, "");
  const lines = clean
    .split("\n")
    .map((l) => l.trimEnd())
    .filter((l) => l.length > 0 && !l.startsWith("section_start:") && !l.startsWith("section_end:"));
  const cap = Math.max(10, Math.min(200, Number(maxLines) || 100));
  return lines.slice(-cap).join("\n").slice(-8000);
}

function requireGitLabTokenAndProject(config, projectOverride) {
  if (!config._token) {
    throw new Error("Thiếu biến môi trường GITLAB_TOKEN trên máy chủ.");
  }
  const rawProject = String(projectOverride || config.defaultProject || "").trim().replace(/^\/+|\/+$/g, "");
  if (!rawProject) {
    throw new Error("Vui lòng nhập đường dẫn project GitLab (vd: group/repo) hoặc đặt GITLAB_DEFAULT_PROJECT.");
  }
  if (!isValidGitLabProjectRef(rawProject)) {
    throw new Error("Đường dẫn project GitLab không hợp lệ.");
  }
  return {
    project: rawProject,
    encodedProject: encodeURIComponent(rawProject),
    headers: {
      "PRIVATE-TOKEN": config._token,
      accept: "application/json",
    },
  };
}

export async function fetchGitLabCurrentUser(config) {
  if (!config._token) {
    throw new Error("Thiếu biến môi trường GITLAB_TOKEN trên máy chủ.");
  }
  const res = await fetch(`${config.baseUrl}/api/v4/user`, {
    headers: { "PRIVATE-TOKEN": config._token, accept: "application/json" },
    signal: AbortSignal.timeout(MAX_FETCH_TIMEOUT_MS),
  });
  if (!res.ok) {
    throw new Error(`GitLab User API trả về HTTP ${res.status}`);
  }
  const u = await res.json();
  return {
    username: String(u?.username || "").slice(0, 80),
    name: String(u?.name || u?.username || "").slice(0, 120),
    webUrl: sanitizeHttpUrl(u?.web_url),
  };
}

export async function fetchGitLabMergeRequests(config, projectOverride, options = {}) {
  const { project, encodedProject, headers } = requireGitLabTokenAndProject(config, projectOverride);
  const state = ["opened", "closed", "merged", "all"].includes(String(options.state || ""))
    ? String(options.state)
    : "opened";
  const params = new URLSearchParams({
    state,
    order_by: "updated_at",
    sort: "desc",
    per_page: "25",
  });
  if (options.search && String(options.search).trim()) {
    params.set("search", String(options.search).trim().slice(0, 100));
  }
  const res = await fetch(`${config.baseUrl}/api/v4/projects/${encodedProject}/merge_requests?${params.toString()}`, {
    headers,
    signal: AbortSignal.timeout(MAX_FETCH_TIMEOUT_MS),
  });
  if (!res.ok) {
    throw new Error(`GitLab MR list API trả về HTTP ${res.status}`);
  }
  const raw = await res.json();
  const items = Array.isArray(raw)
    ? raw.map((mr) => ({
        iid: Number(mr.iid) || 0,
        title: String(mr.title || "").slice(0, 160),
        state: mapGitLabMrState(mr) || "open",
        draft: Boolean(mr.draft || mr.work_in_progress),
        sourceBranch: String(mr.source_branch || "").trim(),
        targetBranch: String(mr.target_branch || "").trim(),
        authorName: String(mr.author?.name || mr.author?.username || "").slice(0, 80),
        hasConflicts: Boolean(mr.has_conflicts),
        webUrl: sanitizeHttpUrl(mr.web_url),
        updatedAt: mr.updated_at || null,
      }))
    : [];
  return { project, mergeRequests: items };
}

function normalizeGitLabDiscussion(d) {
  const notes = Array.isArray(d?.notes)
    ? d.notes
        .filter((n) => !n?.system)
        .map((n) => ({
          id: Number(n.id) || 0,
          body: String(n.body || "").slice(0, 4000),
          authorName: String(n.author?.name || n.author?.username || "unknown").slice(0, 80),
          authorUsername: String(n.author?.username || "").slice(0, 80),
          createdAt: n.created_at || null,
          resolvable: Boolean(n.resolvable),
          resolved: Boolean(n.resolved),
          position: n.position
            ? {
                oldPath: String(n.position.old_path || ""),
                newPath: String(n.position.new_path || ""),
                oldLine: Number.isFinite(Number(n.position.old_line)) ? Number(n.position.old_line) : null,
                newLine: Number.isFinite(Number(n.position.new_line)) ? Number(n.position.new_line) : null,
              }
            : null,
        }))
    : [];
  if (notes.length === 0) return null;
  const firstPos = notes.find((n) => n.position)?.position || null;
  const resolvable = notes.some((n) => n.resolvable);
  const resolved = resolvable && notes.filter((n) => n.resolvable).every((n) => n.resolved);
  return {
    id: String(d.id || ""),
    resolvable,
    resolved,
    position: firstPos,
    notes,
  };
}

export async function fetchGitLabMergeRequestDetail(config, projectOverride, iid) {
  if (!isValidMrIid(iid)) {
    throw new Error("Mã Merge Request (IID) không hợp lệ.");
  }
  const { project, encodedProject, headers } = requireGitLabTokenAndProject(config, projectOverride);
  const baseMr = `${config.baseUrl}/api/v4/projects/${encodedProject}/merge_requests/${Number(iid)}`;

  const [mrRes, changesRes, discRes, approvalsRes] = await Promise.all([
    fetch(baseMr, { headers, signal: AbortSignal.timeout(MAX_FETCH_TIMEOUT_MS) }),
    fetch(`${baseMr}/changes?access_raw_diffs=false`, { headers, signal: AbortSignal.timeout(MAX_FETCH_TIMEOUT_MS) }),
    fetch(`${baseMr}/discussions?per_page=50`, { headers, signal: AbortSignal.timeout(MAX_FETCH_TIMEOUT_MS) }),
    fetch(`${baseMr}/approvals`, { headers, signal: AbortSignal.timeout(MAX_FETCH_TIMEOUT_MS) }).catch(() => null),
  ]);

  if (!mrRes.ok) {
    throw new Error(`GitLab MR !${iid} trả về HTTP ${mrRes.status}`);
  }
  const mr = await mrRes.json();
  const changesPayload = changesRes.ok ? await changesRes.json() : {};
  const rawDiscussions = discRes.ok ? await discRes.json() : [];
  const approvalsPayload = approvalsRes && approvalsRes.ok ? await approvalsRes.json() : null;

  const headPipelineRaw = mr.head_pipeline || mr.pipeline || null;
  let failedJobs = [];
  let pipelineStatus = headPipelineRaw ? mapGitLabPipelineStatus(headPipelineRaw.status) : "unknown";
  if (headPipelineRaw?.id && pipelineStatus === "failing") {
    try {
      const jobsRes = await fetch(
        `${config.baseUrl}/api/v4/projects/${encodedProject}/pipelines/${Number(headPipelineRaw.id)}/jobs?scope[]=failed&per_page=10`,
        { headers, signal: AbortSignal.timeout(MAX_FETCH_TIMEOUT_MS) },
      );
      if (jobsRes.ok) {
        const rawJobs = await jobsRes.json();
        const list = Array.isArray(rawJobs) ? rawJobs : [];
        failedJobs = await Promise.all(
          list.slice(0, 5).map(async (j, idx) => {
            let logExcerpt = "";
            if (idx === 0 && isValidJobId(j.id)) {
              try {
                const traceRes = await fetch(
                  `${config.baseUrl}/api/v4/projects/${encodedProject}/jobs/${Number(j.id)}/trace`,
                  {
                    headers: { "PRIVATE-TOKEN": config._token },
                    signal: AbortSignal.timeout(MAX_FETCH_TIMEOUT_MS),
                  },
                );
                if (traceRes.ok) {
                  logExcerpt = extractFailedJobExcerpt(await traceRes.text(), 90);
                }
              } catch {
                logExcerpt = "";
              }
            }
            return {
              id: Number(j.id) || 0,
              name: String(j.name || "job").slice(0, 120),
              stage: String(j.stage || "").slice(0, 60),
              status: String(j.status || "failed"),
              webUrl: sanitizeHttpUrl(j.web_url),
              logExcerpt,
            };
          }),
        );
      }
    } catch {
      failedJobs = [];
    }
  }

  const rawChanges = Array.isArray(changesPayload?.changes) ? changesPayload.changes : [];
  const files = rawChanges.map((ch) => ({
    oldPath: String(ch.old_path || ""),
    newPath: String(ch.new_path || ch.old_path || ""),
    newFile: Boolean(ch.new_file),
    deletedFile: Boolean(ch.deleted_file),
    renamedFile: Boolean(ch.renamed_file),
    diff: String(ch.diff || ""),
  }));

  const discussions = Array.isArray(rawDiscussions)
    ? rawDiscussions.map(normalizeGitLabDiscussion).filter(Boolean)
    : [];

  return {
    project,
    iid: Number(mr.iid) || Number(iid),
    title: String(mr.title || "").slice(0, 200),
    description: String(mr.description || "").slice(0, 8000),
    state: mapGitLabMrState(mr) || "open",
    draft: Boolean(mr.draft || mr.work_in_progress),
    sourceBranch: String(mr.source_branch || ""),
    targetBranch: String(mr.target_branch || ""),
    authorName: String(mr.author?.name || mr.author?.username || "").slice(0, 80),
    webUrl: sanitizeHttpUrl(mr.web_url),
    hasConflicts: Boolean(mr.has_conflicts),
    mergeStatus: String(mr.detailed_merge_status || mr.merge_status || "unknown"),
    overflow: Boolean(changesPayload?.overflow),
    diffRefs: mr.diff_refs
      ? {
          baseSha: String(mr.diff_refs.base_sha || ""),
          startSha: String(mr.diff_refs.start_sha || ""),
          headSha: String(mr.diff_refs.head_sha || ""),
        }
      : null,
    approvals: approvalsPayload
      ? {
          approved: Boolean(approvalsPayload.approved),
          approvalsRequired: Number(approvalsPayload.approvals_required ?? 0),
          approvalsLeft: Number(approvalsPayload.approvals_left ?? 0),
          approvedBy: Array.isArray(approvalsPayload.approved_by)
            ? approvalsPayload.approved_by
                .map((x) => String(x?.user?.name || x?.user?.username || "").slice(0, 80))
                .filter(Boolean)
            : [],
        }
      : null,
    pipeline: headPipelineRaw
      ? {
          id: Number(headPipelineRaw.id) || 0,
          status: pipelineStatus,
          rawStatus: String(headPipelineRaw.status || "unknown"),
          webUrl: sanitizeHttpUrl(headPipelineRaw.web_url),
          failedJobs,
        }
      : null,
    files,
    discussions,
  };
}

export async function postGitLabMrComment(config, projectOverride, iid, input) {
  if (!isValidMrIid(iid)) {
    throw new Error("Mã Merge Request (IID) không hợp lệ.");
  }
  const cleanBody = String(input?.body || "").trim().slice(0, 4000);
  if (!cleanBody) {
    throw new Error("Nội dung nhận xét không được để trống.");
  }
  const { encodedProject, headers } = requireGitLabTokenAndProject(config, projectOverride);
  const discUrl = `${config.baseUrl}/api/v4/projects/${encodedProject}/merge_requests/${Number(iid)}/discussions`;

  const hasDiffRefs = Boolean(
    input?.diffRefs?.baseSha && input?.diffRefs?.startSha && input?.diffRefs?.headSha && input?.filePath,
  );
  if (hasDiffRefs) {
    const position = {
      position_type: "text",
      base_sha: String(input.diffRefs.baseSha),
      start_sha: String(input.diffRefs.startSha),
      head_sha: String(input.diffRefs.headSha),
      old_path: String(input.oldPath || input.filePath),
      new_path: String(input.filePath),
    };
    if (input.side === "old" && Number.isInteger(Number(input.lineNo)) && Number(input.lineNo) > 0) {
      position.old_line = Number(input.lineNo);
    } else if (Number.isInteger(Number(input.lineNo)) && Number(input.lineNo) > 0) {
      position.new_line = Number(input.lineNo);
    }
    const inlineRes = await fetch(discUrl, {
      method: "POST",
      headers: { ...headers, "content-type": "application/json" },
      body: JSON.stringify({ body: cleanBody, position }),
      signal: AbortSignal.timeout(MAX_FETCH_TIMEOUT_MS),
    });
    if (inlineRes.ok) {
      const created = await inlineRes.json();
      return { ok: true, fallbackNote: false, discussion: normalizeGitLabDiscussion(created) };
    }
    // If line is outside diff hunk context, gracefully post a referenced general discussion.
    if (inlineRes.status !== 400 && inlineRes.status !== 422) {
      throw new Error(`GitLab Discussion API trả về HTTP ${inlineRes.status}`);
    }
  }

  const prefix = input?.filePath
    ? `\`${String(input.filePath).slice(0, 260)}${input.lineNo ? `:${Number(input.lineNo)}` : ""}\`\n\n`
    : "";
  const fallbackRes = await fetch(discUrl, {
    method: "POST",
    headers: { ...headers, "content-type": "application/json" },
    body: JSON.stringify({ body: `${prefix}${cleanBody}`.slice(0, 4000) }),
    signal: AbortSignal.timeout(MAX_FETCH_TIMEOUT_MS),
  });
  if (!fallbackRes.ok) {
    throw new Error(`GitLab Note API trả về HTTP ${fallbackRes.status}`);
  }
  const created = await fallbackRes.json();
  return { ok: true, fallbackNote: Boolean(hasDiffRefs), discussion: normalizeGitLabDiscussion(created) };
}

export async function replyGitLabMrDiscussion(config, projectOverride, iid, discussionId, body) {
  if (!isValidMrIid(iid) || !isValidDiscussionId(discussionId)) {
    throw new Error("Thông tin discussion GitLab không hợp lệ.");
  }
  const cleanBody = String(body || "").trim().slice(0, 4000);
  if (!cleanBody) {
    throw new Error("Nội dung trả lời không được để trống.");
  }
  const { encodedProject, headers } = requireGitLabTokenAndProject(config, projectOverride);
  const url = `${config.baseUrl}/api/v4/projects/${encodedProject}/merge_requests/${Number(iid)}/discussions/${encodeURIComponent(discussionId)}/notes`;
  const res = await fetch(url, {
    method: "POST",
    headers: { ...headers, "content-type": "application/json" },
    body: JSON.stringify({ body: cleanBody }),
    signal: AbortSignal.timeout(MAX_FETCH_TIMEOUT_MS),
  });
  if (!res.ok) {
    throw new Error(`GitLab Reply API trả về HTTP ${res.status}`);
  }
  return { ok: true, note: await res.json() };
}

export async function resolveGitLabMrDiscussion(config, projectOverride, iid, discussionId, resolved) {
  if (!isValidMrIid(iid) || !isValidDiscussionId(discussionId)) {
    throw new Error("Thông tin discussion GitLab không hợp lệ.");
  }
  const { encodedProject, headers } = requireGitLabTokenAndProject(config, projectOverride);
  const url = `${config.baseUrl}/api/v4/projects/${encodedProject}/merge_requests/${Number(iid)}/discussions/${encodeURIComponent(discussionId)}`;
  const res = await fetch(url, {
    method: "PUT",
    headers: { ...headers, "content-type": "application/json" },
    body: JSON.stringify({ resolved: Boolean(resolved) }),
    signal: AbortSignal.timeout(MAX_FETCH_TIMEOUT_MS),
  });
  if (!res.ok) {
    throw new Error(`GitLab Resolve API trả về HTTP ${res.status}`);
  }
  return { ok: true, resolved: Boolean(resolved) };
}

export async function setGitLabMrApproval(config, projectOverride, iid, approved) {
  if (!isValidMrIid(iid)) {
    throw new Error("Mã Merge Request (IID) không hợp lệ.");
  }
  const { encodedProject, headers } = requireGitLabTokenAndProject(config, projectOverride);
  const action = approved ? "approve" : "unapprove";
  const res = await fetch(
    `${config.baseUrl}/api/v4/projects/${encodedProject}/merge_requests/${Number(iid)}/${action}`,
    {
      method: "POST",
      headers,
      signal: AbortSignal.timeout(MAX_FETCH_TIMEOUT_MS),
    },
  );
  if (!res.ok) {
    throw new Error(`GitLab ${action} API trả về HTTP ${res.status}`);
  }
  return { ok: true, approved: Boolean(approved) };
}

export async function mergeGitLabMr(config, projectOverride, iid, options = {}) {
  if (!isValidMrIid(iid)) {
    throw new Error("Mã Merge Request (IID) không hợp lệ.");
  }
  const { encodedProject, headers } = requireGitLabTokenAndProject(config, projectOverride);
  const res = await fetch(
    `${config.baseUrl}/api/v4/projects/${encodedProject}/merge_requests/${Number(iid)}/merge`,
    {
      method: "PUT",
      headers: { ...headers, "content-type": "application/json" },
      body: JSON.stringify({
        squash: Boolean(options.squash),
        should_remove_source_branch: Boolean(options.removeSourceBranch),
      }),
      signal: AbortSignal.timeout(MAX_FETCH_TIMEOUT_MS),
    },
  );
  if (!res.ok) {
    throw new Error(`GitLab Merge API trả về HTTP ${res.status}`);
  }
  const merged = await res.json();
  return {
    ok: true,
    state: mapGitLabMrState(merged) || "merged",
    webUrl: sanitizeHttpUrl(merged?.web_url),
  };
}

export async function createGitLabMr(config, projectOverride, input) {
  const { encodedProject, headers } = requireGitLabTokenAndProject(config, projectOverride);
  const sourceBranch = String(input?.sourceBranch || "").trim().slice(0, 160);
  const targetBranch = String(input?.targetBranch || "main").trim().slice(0, 160);
  const rawTitle = String(input?.title || "").trim().slice(0, 200);
  if (!sourceBranch || !rawTitle) {
    throw new Error("Cần nhập nhánh nguồn và tiêu đề Merge Request.");
  }
  const title = input?.draft && !/^draft:/i.test(rawTitle) ? `Draft: ${rawTitle}` : rawTitle;
  const res = await fetch(`${config.baseUrl}/api/v4/projects/${encodedProject}/merge_requests`, {
    method: "POST",
    headers: { ...headers, "content-type": "application/json" },
    body: JSON.stringify({
      source_branch: sourceBranch,
      target_branch: targetBranch,
      title,
      description: String(input?.description || "").slice(0, 8000),
      remove_source_branch: true,
    }),
    signal: AbortSignal.timeout(MAX_FETCH_TIMEOUT_MS),
  });
  if (!res.ok) {
    throw new Error(`GitLab Create MR API trả về HTTP ${res.status}`);
  }
  const mr = await res.json();
  return {
    ok: true,
    iid: Number(mr.iid) || 0,
    title: String(mr.title || "").slice(0, 200),
    state: mapGitLabMrState(mr) || "open",
    sourceBranch: String(mr.source_branch || sourceBranch),
    webUrl: sanitizeHttpUrl(mr.web_url),
  };
}

export async function retryGitLabPipelineJob(config, projectOverride, jobId) {
  if (!isValidJobId(jobId)) {
    throw new Error("Mã job CI không hợp lệ.");
  }
  const { encodedProject, headers } = requireGitLabTokenAndProject(config, projectOverride);
  const res = await fetch(
    `${config.baseUrl}/api/v4/projects/${encodedProject}/jobs/${Number(jobId)}/retry`,
    {
      method: "POST",
      headers,
      signal: AbortSignal.timeout(MAX_FETCH_TIMEOUT_MS),
    },
  );
  if (!res.ok) {
    throw new Error(`GitLab Retry Job API trả về HTTP ${res.status}`);
  }
  const job = await res.json();
  return {
    ok: true,
    id: Number(job.id) || Number(jobId),
    status: String(job.status || "pending"),
    webUrl: sanitizeHttpUrl(job.web_url),
  };
}

