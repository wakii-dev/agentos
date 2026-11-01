import { afterEach, describe, expect, it } from "vitest";
import { byUnit, pct, secs, usd } from "@/components/insights/format";
import { setLocale } from "@/lib/i18n";

afterEach(async () => { await setLocale("vi"); });

describe("định dạng số của Giá trị & điểm nghẽn theo ngôn ngữ (#1706)", () => {
  it("vi ⇒ dấu phẩy thập phân: 0,0% · 5,5 giây · 142,8 giờ · 0,00 USD", () => {
    expect(pct(0)).toBe("0,0%");
    expect(pct(1)).toBe("100,0%");
    expect(secs(5.5)).toBe("5,5 giây");
    expect(secs(142.8 * 3600)).toBe("142,8 giờ");
    expect(usd(0)).toBe("0,00 USD");
    expect(byUnit("hours", 3.25)).toBe("3,3 giờ");
    expect(secs(540)).toBe("9 phút");
  });

  it("en ⇒ dấu chấm thập phân, phẩy hàng nghìn", async () => {
    await setLocale("en");
    expect(pct(0.805)).toBe("80.5%");
    expect(secs(5.5)).toBe("5.5 s");
    expect(usd(1234.5)).toBe("1,234.50 USD");
  });

  it("null / NaN ⇒ —, không bịa 0", () => {
    expect(pct(null)).toBe("—");
    expect(secs(Number.NaN)).toBe("—");
    expect(usd(undefined)).toBe("—");
  });
});
