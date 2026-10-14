import { getApiBase, buildWsUrl } from "@/lib/runtimeConfig";

/** Only BFF-relative resource paths may reach browser network APIs. */
export function requireV2Path(value: string): string {
  const rawPath = value.split("?", 1)[0];
  const canonical = new URL(value, "https://portal.invalid");
  if (!value.startsWith("/v2/") || canonical.origin !== "https://portal.invalid"
    || canonical.pathname !== rawPath || value.includes("\\") || value.includes("#")
    || /%(?:25|2e|2f|5c)/i.test(rawPath) || /[\r\n]/.test(value)) {
    throw new Error("Invalid Portal v2 resource URL");
  }
  return value;
}

export function v2WebSocketUrl(value: string): string {
  return buildWsUrl(requireV2Path(value));
}

export function v2DownloadUrl(value: string, token: string | null): string {
  const path = requireV2Path(value);
  const separator = path.includes("?") ? "&" : "?";
  return `${getApiBase()}${path}${token ? `${separator}t=${encodeURIComponent(token)}` : ""}`;
}

export function safeV2DownloadUrl(value: string | null | undefined, token: string | null): string | null {
  if (!value) return null;
  try {
    return v2DownloadUrl(value, token);
  } catch {
    return null;
  }
}
