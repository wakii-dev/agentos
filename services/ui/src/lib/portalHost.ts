/**
 * Portal login-host canonicalization — the SINGLE FE mirror of the backend
 * `_canonical_host` (services/api/routes_portal_catalog.py, spec
 * portal-catalog-self-service).
 *
 * BE derivation: `urlparse(url).hostname.lower().strip('.')` then drop a single leading
 * `www.` prefix. Every FE surface that needs "same host" semantics (Recording Studio R-7
 * unknown-host detection, the Add-portal slug preview) MUST derive it here so FE
 * recognition and BE dedup can never disagree — do NOT re-implement per component (DRY).
 */
export function canonicalHost(url: string): string {
  try {
    // lowercase + strip leading/trailing dots (mirrors Python `.strip('.')`, incl.
    // trailing-dot FQDNs like `acme.vn.`), then drop a single `www.` prefix ONLY —
    // every other subdomain is a distinct host (`hcm.x.vn` ≠ `x.vn`).
    const h = new URL(url.trim()).hostname.toLowerCase().replace(/^\.+|\.+$/g, '');
    return h.startsWith('www.') ? h.slice(4) : h;
  } catch {
    return '';
  }
}
