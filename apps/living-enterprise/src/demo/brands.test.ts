import { existsSync, readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";
import { DEMO_MISSIONS } from "./missions";
import { BRAND_LOGOS, COMPANY_LOGO, COMPANY_MARK, LONG_CHAU_NAVY, MISSION_BRAND, PLATE_WHITE, VACCINE_LOGO, brandOfMission, logoUrl, type LogoFile } from "./brands";

const PUBLIC = resolve(__dirname, "../../public");

/** Width/height from the file itself: PNG IHDR. */
function intrinsic(file: string): [number, number] {
  const buf = readFileSync(resolve(PUBLIC, file));
  return [buf.readUInt32BE(16), buf.readUInt32BE(20)];
}

const ALL: LogoFile[] = [COMPANY_LOGO, COMPANY_MARK, VACCINE_LOGO, ...Object.values(BRAND_LOGOS).map((b) => b.logo)];

describe("brand logos", () => {
  it.each(ALL.map((l) => [l.file, l]))("%s exists and its aspect matches the file", (_f, logo) => {
    expect(existsSync(resolve(PUBLIC, logo.file))).toBe(true);
    const [w, h] = intrinsic(logo.file);
    expect(logo.aspect).toBeCloseTo(w / h, 3);
  });

  it("maps every demo mission, and each chain to its own logo", () => {
    for (const m of DEMO_MISSIONS) expect(Object.keys(MISSION_BRAND)).toContain(m.id);
    expect(brandOfMission("m_incident")?.logo.file).toBe("brand/fptshop-on-light.png");
    expect(brandOfMission("m_hr")?.logo.file).toBe("brand/longchau-pharmacy-official.png");
    expect(brandOfMission("m_vaccine")?.id).toBe("longChau");
    expect(brandOfMission("m_finance")).toBeNull();
    expect(brandOfMission("m_today")).toBeNull();
    expect(brandOfMission("unknown")).toBeNull();
  });

  it("uses the official files: Long Châu on its own navy, FPT Shop on white", () => {
    expect(BRAND_LOGOS.longChau.plate).toBe(LONG_CHAU_NAVY);
    expect(BRAND_LOGOS.longChau.ownGround).toBe(true);
    expect(BRAND_LOGOS.fptShop.plate).toBe(PLATE_WHITE);
    expect(BRAND_LOGOS.fptShop.ownGround).toBe(false);
    // The FPT group's mark and the files the owner's replaced are gone.
    for (const old of ["fpt-mark.svg", "fptshop-on-dark.png", "longchau-on-dark.png", "longchau-on-light.png", "longchau-vaccine-on-light.png"]) {
      expect(existsSync(resolve(PUBLIC, "brand", old)), old).toBe(false);
    }
  });

  it("records where every file came from", () => {
    const sources = readFileSync(resolve(PUBLIC, "brand/SOURCES.md"), "utf8");
    for (const l of ALL) expect(sources).toContain(`\`${l.file.replace("brand/", "")}\``);
  });

  it("builds the URL under the base path", () => {
    expect(logoUrl(COMPANY_LOGO, "/")).toBe("/brand/fpt-retail-official.png");
    expect(logoUrl(COMPANY_LOGO, "/le")).toBe("/le/brand/fpt-retail-official.png");
  });
});
