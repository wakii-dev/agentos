import { existsSync, readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";
import { DEMO_MISSIONS } from "./missions";
import { BRAND_LOGOS, FPT_MARK, LONG_CHAU_BLUE, MISSION_BRAND, VACCINE_LOGO, brandOfMission, logoUrl, type LogoFile } from "./brands";

const PUBLIC = resolve(__dirname, "../../public");

/** Width/height from the file itself: PNG IHDR, or the SVG's width/height attributes. */
function intrinsic(file: string): [number, number] {
  const buf = readFileSync(resolve(PUBLIC, file));
  if (file.endsWith(".png")) return [buf.readUInt32BE(16), buf.readUInt32BE(20)];
  const head = buf.toString("utf8", 0, 300);
  const w = /width="([\d.]+)"/.exec(head);
  const h = /height="([\d.]+)"/.exec(head);
  if (!w || !h) throw new Error(`no size in ${file}`);
  return [Number(w[1]), Number(h[1])];
}

const ALL: LogoFile[] = [FPT_MARK, VACCINE_LOGO, ...Object.values(BRAND_LOGOS).flatMap((b) => [b.onDark, b.onLight])];

describe("brand logos", () => {
  it.each(ALL.map((l) => [l.file, l]))("%s exists and its aspect matches the file", (_f, logo) => {
    expect(existsSync(resolve(PUBLIC, logo.file))).toBe(true);
    const [w, h] = intrinsic(logo.file);
    expect(logo.aspect).toBeCloseTo(w / h, 3);
  });

  it("maps every demo mission, and each chain to its own logo", () => {
    for (const m of DEMO_MISSIONS) expect(Object.keys(MISSION_BRAND)).toContain(m.id);
    expect(brandOfMission("m_incident")?.onDark.file).toBe("brand/fptshop-on-dark.png");
    expect(brandOfMission("m_hr")?.onDark.file).toBe("brand/longchau-on-dark.png");
    expect(brandOfMission("m_vaccine")?.id).toBe("longChau");
    expect(brandOfMission("m_finance")).toBeNull();
    expect(brandOfMission("m_today")).toBeNull();
    expect(brandOfMission("unknown")).toBeNull();
  });

  it("uses the pharmacy site's current header logo, on its brand blue", () => {
    expect(BRAND_LOGOS.longChau.onDark.file).toBe("brand/longchau-on-dark.png");
    expect(BRAND_LOGOS.longChau.plate).toBe(LONG_CHAU_BLUE);
    // The older lockup files are gone, and nothing points at a file that is not on disk.
    expect(existsSync(resolve(PUBLIC, "brand/longchau-on-dark.svg"))).toBe(false);
    expect(existsSync(resolve(PUBLIC, "brand/longchau-on-light.svg"))).toBe(false);
  });

  it("records where every file came from", () => {
    const sources = readFileSync(resolve(PUBLIC, "brand/SOURCES.md"), "utf8");
    for (const l of ALL) expect(sources).toContain(`\`${l.file.replace("brand/", "")}\``);
  });

  it("builds the URL under the base path", () => {
    expect(logoUrl(FPT_MARK, "/")).toBe("/brand/fpt-mark.svg");
    expect(logoUrl(FPT_MARK, "/le")).toBe("/le/brand/fpt-mark.svg");
  });
});
