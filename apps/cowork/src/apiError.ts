/** Thrown for a non-2xx response, so callers can branch on the status (`api.ts` re-exports it). */
export class ApiError extends Error {
  readonly status: number;
  /** `message` is the server's own sentence for a person (problem `detail`), not ours. */
  readonly fromServer: boolean;

  constructor(status: number, message: string, fromServer = false) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.fromServer = fromServer;
  }
}

/**
 * An [`ApiError`] carrying the user-facing line of a non-2xx `application/problem+json`
 * response (`fromServer`), else `fallback`.
 *
 * Same allowlist as the desktop host (`src-tauri/src/http_problem.rs::problem_summary`):
 * only `detail` and `resolution.detail` — the fields the server wrote for a person —
 * never the raw body.
 */
export async function problemError(response: Response, fallback: string): Promise<ApiError> {
  try {
    const body = (await response.json()) as {
      detail?: unknown;
      resolution?: { detail?: unknown };
    };
    const parts = [body.detail, body.resolution?.detail]
      .filter((x): x is string => typeof x === "string" && x.trim() !== "")
      .map((x) => x.trim());
    if (parts.length > 0) return new ApiError(response.status, parts.join(" "), true);
  } catch {
    // not a problem body — the caller's own sentence below
  }
  return new ApiError(response.status, fallback);
}
