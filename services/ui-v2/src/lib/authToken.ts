/**
 * Auth-token accessor — single source of truth cho bearer của UI-V2.
 * Key riêng của v2 (không đụng key của v1) để hai app chạy song song không giẫm token.
 * Zero import — leaf module cả api client (.ts) và context (.tsx) đều import được.
 */
export const AUTH_TOKEN_KEY = "agentops-v2.token";
export const AUTH_USER_KEY = "agentops-v2.user";
export const LOCALE_KEY = "agentops-v2.locale";

export function authToken(): string | null {
  return localStorage.getItem(AUTH_TOKEN_KEY);
}

export function setAuthToken(t: string): void {
  localStorage.setItem(AUTH_TOKEN_KEY, t);
}

export function clearAuthToken(): void {
  localStorage.removeItem(AUTH_TOKEN_KEY);
  localStorage.removeItem(AUTH_USER_KEY);
}
