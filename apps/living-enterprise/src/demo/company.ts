/**
 * Real company context of the demo: FPT Retail, Ho Chi Minh City. ONE source for these facts, so
 * no panel or sign retypes a number. These are published figures, not simulated ones, and always
 * display with their as-of date. They never mix into workforce metrics, which stay DEMO.
 *
 * Source: doanhnhan.baophapluat.vn, published 2026-10-29, "FPT Retail ghi nhận doanh thu 48.273 tỷ
 * đồng sau 9 tháng". Press report, not checked against the audited statements.
 * The headquarters address and official brand colours were NOT verified, so neither appears here.
 * Logos: owner decision (2026-11-07) replaced "text signage only" with the real logo files in
 * public/brand/ (sources in public/brand/SOURCES.md); which file belongs to which chain, and which
 * mission serves which chain, lives in demo/brands.ts. The names below stay the text fallback.
 */
import { defineMessages } from "@/i18n";

export const COMPANY = {
  ticker: "FRT",
  asOf: "2026-09-30",
  sourceUrl: "https://doanhnhan.baophapluat.vn/fpt-retail-ghi-nhan-doanh-thu-48-273-ty-dong-sau-9-thang-tang-33-so-voi-cung-ky.html",
  network: { fptShopStores: 622, longChauPharmacies: 2741, vaccinationCentres: 244 },
  revenueNineMonthsBillionVnd: 48_273,
} as const;

export const COMPANY_COPY = defineMessages({
  name: { vi: "FPT Retail", en: "FPT Retail" },
  legalName: { vi: "Công ty Cổ phần Bán lẻ Kỹ thuật số FPT", en: "FPT Digital Retail JSC" },
  city: { vi: "TP. Hồ Chí Minh", en: "Ho Chi Minh City" },
  fptShop: { vi: "FPT Shop", en: "FPT Shop" },
  longChau: { vi: "Nhà thuốc FPT Long Châu", en: "FPT Long Châu pharmacies" },
  vaccine: { vi: "Trung tâm tiêm chủng FPT Long Châu", en: "FPT Long Châu vaccination centres" },
  asOf: { vi: "Số liệu công bố đến hết 9/2026", en: "Published figures to end of Sep 2026" },
});
