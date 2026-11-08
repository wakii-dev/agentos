/**
 * The company's real logo files and which chain each mission belongs to. Owner decision
 * (2026-11-07): show the real logos, downloaded from public sources (public/brand/SOURCES.md).
 * The files are used as they are: never redrawn, recoloured, stretched or cropped, always at their
 * own aspect ratio, so every consumer sizes by height and takes the width from `aspect`.
 * FPT Retail (corporate) has no logo file: it stays text.
 *
 * Owner (2026-11-07, evening): "logo nhà thuốc Long Châu phía ngoài k đúng". The Long Châu files
 * are now the ones the pharmacy's own site shows in its header today (its CMS settings, its CDN),
 * replacing the older "FPT Retail · Nhà thuốc Long Châu" lockup from Wikimedia Commons. The site
 * shows the white version on its brand blue (`LONG_CHAU_BLUE`), which is also how its stores'
 * signs look: every on-dark use of it sits on that blue, never on navy (its navy tile would vanish).
 */
import { defineMessages, type Message } from "@/i18n";

export type BrandId = "fptShop" | "longChau";

export interface LogoFile {
  /** Path under public/, without the base URL. */
  file: string;
  /** Intrinsic width / height of the file. */
  aspect: number;
}

export interface BrandLogo {
  id: BrandId;
  /** White artwork, for dark backgrounds (Long Châu: for its brand blue, see `plate`). */
  onDark: LogoFile;
  /** Native-colour artwork, for light backgrounds. */
  onLight: LogoFile;
  alt: Message;
  /** The backlit panel colour the on-dark artwork is shown on in the 3D signs, when the brand has one. */
  plate?: string;
}

export const BRAND_COPY = defineMessages({
  fptShopAlt: { vi: "Logo FPT Shop", en: "FPT Shop logo" },
  longChauAlt: { vi: "Logo Nhà thuốc Long Châu", en: "Long Châu Pharmacy logo" },
  vaccineAlt: { vi: "Logo Tiêm chủng Long Châu", en: "Long Châu Vaccination logo" },
  fptMarkAlt: { vi: "Biểu trưng FPT", en: "FPT logo" },
});

/** The pharmacy site's header blue (its `--blue-500`), the panel behind the white Long Châu logo. */
export const LONG_CHAU_BLUE = "#1250dc";

export const BRAND_LOGOS: Record<BrandId, BrandLogo> = {
  fptShop: {
    id: "fptShop",
    onDark: { file: "brand/fptshop-on-dark.png", aspect: 300 / 80 },
    onLight: { file: "brand/fptshop-on-light.png", aspect: 550 / 152 },
    alt: BRAND_COPY.fptShopAlt,
  },
  longChau: {
    id: "longChau",
    onDark: { file: "brand/longchau-on-dark.png", aspect: 549 / 138 },
    onLight: { file: "brand/longchau-on-light.png", aspect: 384 / 96 },
    alt: BRAND_COPY.longChauAlt,
    plate: LONG_CHAU_BLUE,
  },
};

/** "Tiêm chủng Long Châu" (402×96, royal-blue text, for light backgrounds); no mission maps to it. */
export const VACCINE_LOGO: LogoFile = { file: "brand/longchau-vaccine-on-light.png", aspect: 402 / 96 };

/** The FPT group logo, as fpt.com's own header serves it (183×128, transparent, white letters on the tiles). */
export const FPT_MARK: LogoFile = { file: "brand/fpt-mark.svg", aspect: 183 / 128 };

/**
 * Which chain a demo mission serves. Missions that are company-wide (finance reconciliation, today's
 * status) have no chain and show no chain logo.
 */
export const MISSION_BRAND: Readonly<Record<string, BrandId | null>> = {
  m_incident: "fptShop",
  m_hr: "longChau",
  m_vaccine: "longChau",
  m_finance: null,
  m_today: null,
};

export function brandOfMission(missionId: string): BrandLogo | null {
  const id = MISSION_BRAND[missionId];
  return id ? BRAND_LOGOS[id] : null;
}

/** The URL to fetch a logo file from, honouring the app's base path. */
export function logoUrl(logo: LogoFile, base: string = import.meta.env.BASE_URL): string {
  return `${base.endsWith("/") ? base : `${base}/`}${logo.file}`;
}
