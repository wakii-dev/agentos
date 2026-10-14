/**
 * Shared Vietnamese-aware slug helper — the FE mirror of
 * `services/runtime/text_utils.py`. Keep the two in lock-step.
 *
 * BUG #1: the old `value.replace(/[^a-zA-Z0-9_]/g, '_')` ran on RAW Vietnamese,
 * so accented letters (e-circumflex, o-acute, d-stroke ...) — being outside
 * `[a-zA-Z0-9_]` — turned into `_`. The letter was DELETED, not transliterated:
 * "He thong bi FPTShop" (with diacritics) became "H_th_ng_b_FPTShop" with gaps
 * where the vowels were. The fix: transliterate accents to ASCII FIRST (d-stroke
 * mapped explicitly, since NFKD does not decompose it), THEN slug.
 */

// d-stroke (U+0111) / D-stroke (U+0110) are the only Vietnamese letters that do
// NOT decompose under NFKD into a base letter + combining mark, so map them by
// hand before normalising.
function mapDStroke(text: string): string {
  return text.replace(/đ/g, 'd').replace(/Đ/g, 'D');
}

// Unicode combining diacritical marks block (U+0300..U+036F) — what NFKD splits
// the accented vowels into; stripping these leaves the bare ASCII base letter.
const COMBINING_MARKS = /[\u0300-\u036f]/g;

/**
 * Transliterate Vietnamese (and any NFKD-decomposable accents) to unaccented
 * ASCII WITHOUT slugging. Letters are preserved, never dropped.
 * "He thong bi FPTShop" (accented) -> "He thong bi FPTShop";
 * "Doi soat Vi" (accented) -> "Doi soat Vi".
 */
export function stripAccentsVi(text: string): string {
  if (!text) return '';
  return mapDStroke(text).normalize('NFKD').replace(COMBINING_MARKS, '');
}

/**
 * Vietnamese-aware slug: transliterate accents -> ASCII, lowercase, then collapse
 * every run of non-[a-z0-9] to a single '_' and trim edges.
 * "Hệ thống bị FPTShop" -> "he_thong_bi_fptshop"; "Đối soát Ví" -> "doi_soat_vi".
 * Idempotent; returns `fallback` when the result would be empty.
 */
export function slugifyVi(text: string, fallback = ''): string {
  const ascii = stripAccentsVi(text).toLowerCase();
  const slug = ascii.replace(/[^a-z0-9]+/g, '_').replace(/^_+|_+$/g, '');
  return slug || fallback;
}
