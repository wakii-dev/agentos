/** Thrown for a non-2xx response, so callers can branch on the status (`api.ts` re-exports it). */
export class ApiError extends Error {
  readonly status: number;

  constructor(status: number, message: string) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}
