/**
 * The company's official logo files and which chain each mission belongs to. Owner decisions: show the real logos (2026-11-07); use
 * the files the owner supplied from the company's website (2026-11-09, public/brand/SOURCES.md). The files are used as they are:
 * never redrawn, recoloured or stretched, always at their own aspect ratio, so every consumer sizes by height and takes the width
 * from `aspect`. Cropped files (leaves of FPT Retail, the Long Châu navy's margin) say so in SOURCES.md.
 *
 * A file may carry its own ground (`ownGround`: Long Châu on its navy, Tiêm chủng on its pale teal): it then fills its plate, edge to
 * edge. Every other file sits on a white plate with clear space round it, on a dark ground too: FPT Retail and FPT Shop are drawn for white.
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
  logo: LogoFile;
  /** The colour of the panel the logo is shown on. */
  plate: string;
  /** The file has its own ground, the colour of `plate`, and fills the panel. */
  ownGround: boolean;
  alt: Message;
}

export const BRAND_COPY = defineMessages({
  fptShopAlt: { vi: "Logo FPT Shop", en: "FPT Shop logo" },
  longChauAlt: { vi: "Logo Nhà thuốc Long Châu", en: "Long Châu Pharmacy logo" },
  vaccineAlt: { vi: "Logo Tiêm chủng Long Châu", en: "Long Châu Vaccination logo" },
  companyMarkAlt: { vi: "Biểu trưng FPT Retail", en: "FPT Retail logo" },
});

/** The ground of the official Long Châu file, sampled from it. */
export const LONG_CHAU_NAVY = "#072c96";
/** The ground of a plate behind a logo drawn for white. */
export const PLATE_WHITE = "#ffffff";

export const BRAND_LOGOS: Record<BrandId, BrandLogo> = {
  fptShop: {
    id: "fptShop",
    logo: { file: "brand/fptshop-on-light.png", aspect: 550 / 152 },
    plate: PLATE_WHITE,
    ownGround: false,
    alt: BRAND_COPY.fptShopAlt,
  },
  longChau: {
    id: "longChau",
    logo: { file: "brand/longchau-pharmacy-official.png", aspect: 1078 / 349 },
    plate: LONG_CHAU_NAVY,
    ownGround: true,
    alt: BRAND_COPY.longChauAlt,
  },
};

/** "Tiêm chủng Long Châu", stacked, on its own pale teal gradient; no mission maps to it. */
export const VACCINE_LOGO: LogoFile = { file: "brand/longchau-vaccine-official.png", aspect: 1200 / 630 };

/** FPT Retail, the company: the leaves and its name in blue, drawn for white. Everything that stands for the company uses it. */
export const COMPANY_LOGO: LogoFile = { file: "brand/fpt-retail-official.png", aspect: 1177 / 367 };

/** The leaves alone, cropped from COMPANY_LOGO, for where the name stands beside them in type (the header). */
export const COMPANY_MARK: LogoFile = { file: "brand/fpt-retail-leaves.png", aspect: 612 / 367 };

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
