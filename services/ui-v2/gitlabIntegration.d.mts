export function verifyGitLabWebhookToken(
  providedToken: string | undefined,
  expectedSecret: string | undefined,
): { ok: true } | { ok: false; reason: "not_configured" | "missing" | "invalid" };

export function sanitizeHttpUrl(raw: unknown): string | null;
export function isBlockedMetadataOrLoopbackHost(hostname: string): boolean;
export function isValidGitLabProjectRef(raw: unknown): boolean;
export function parseGitLabRemoteUrl(
  rawRemoteUrl: unknown,
): { baseUrl: string; host: string; project: string } | null;
export function resolveProjectFromRepos(
  repos: unknown[],
  repoHint?: string | null,
  preferredHost?: string | null,
): { baseUrl: string; host: string; project: string; repoName: string; repoPath: string; score: number } | null;
export function resolveEffectiveGitLabBaseUrl(
  config: { baseUrl: string; allowedHosts?: string[] },
  detectedBaseUrl: unknown,
): string;
export function sanitizeReviewScopeKey(raw: unknown): string | null;
export function sanitizeReviewStateEntry(entry: unknown): {
  viewedFiles: string[];
  drafts: unknown[];
  updatedAtMs: number;
};
export function isValidMrIid(raw: unknown): boolean;
export function isValidJobId(raw: unknown): boolean;
export function isValidDiscussionId(raw: unknown): boolean;
export function extractFailedJobExcerpt(traceText: string, maxLines?: number): string;
export function extractTicketKeys(
  knownTicketIds: string[],
  ...texts: Array<string | null | undefined>
): { matchedTicketIds: string[]; candidateKeys: string[] };

export function normalizeGitLabWebhookEvent(
  eventHeader: string,
  payload: Record<string, unknown>,
): {
  event: string;
  projectPath: string | null;
  searchTexts: string[];
  patch: Record<string, unknown>;
  title: string;
  status: string;
} | null;

export function mergeDeliveryPatch(
  prevDelivery: Record<string, unknown> | null | undefined,
  patch: Record<string, unknown>,
  nowMs?: number,
): Record<string, unknown>;
