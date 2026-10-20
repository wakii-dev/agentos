import { describe, expect, it } from "vitest";

import { RECORDER_SOURCE } from "../src/record";
import {
  type FieldFeatures,
  PAGE_FIELD_SOURCE,
  SENSITIVE_THRESHOLD,
  sensitivityScore,
} from "../src/sensitive";

const field = (over: Partial<FieldFeatures> = {}): FieldFeatures => ({
  tag: "input",
  type: "text",
  autocomplete: "",
  idents: "",
  texts: "",
  maxLength: -1,
  image: null,
  passwordNearby: false,
  ...over,
});
const secret = (f: FieldFeatures) => sensitivityScore(f) >= SENSITIVE_THRESHOLD;
/** A banner-shaped picture with nothing that names it: the real portal's case. */
const picture = { text: "/img/a1b2 ", width: 120, height: 40 };

describe("a secret field is told by generic signals (R-6)", () => {
  it.each([
    ["type=password", field({ type: "password" })],
    ["autocomplete=one-time-code", field({ autocomplete: "one-time-code" })],
    ["autocomplete=current-password", field({ autocomplete: "current-password" })],
    ["name says otp", field({ idents: "sms_otp " })],
    ["id says password (shown by an eye toggle)", field({ idents: " password" })],
    ["placeholder says captcha", field({ texts: "nhập mã captcha" })],
    ["label says mã xác nhận", field({ texts: "mã xác nhận" })],
    ["label says mã kiểm tra", field({ texts: "mã kiểm tra" })],
    ["aria-label says verification code", field({ texts: "verification code" })],
    ["the picture beside it is named captcha (icon-sized or not)",
      field({ image: { text: "captcha-refresh", width: 16, height: 16 } })],
    // KB-2 F-1: `#cvalue`, no label, a picture next to it, in the sign-in dialog.
    ["neutral id + banner picture + password in the same dialog",
      field({ idents: "cvalue cvalue", texts: "nhập mã ở hình bên", image: picture,
        passwordNearby: true })],
    ["neutral id + banner picture + maxlength 6", field({ image: picture, maxLength: 6 })],
  ])("%s ⇒ sensitive", (_name, f) => {
    expect(secret(f)).toBe(true);
  });

  it.each([
    ["a plain text field", field({ idents: "q", texts: "tìm kiếm" })],
    ["the tax-id user name beside a password field", field({ idents: "username",
      texts: "mã số thuế", passwordNearby: true })],
    ["a search box with a magnifier icon, password elsewhere in the form",
      field({ image: { text: "", width: 20, height: 20 }, passwordNearby: true, maxLength: 6 })],
    ["a lone banner picture next to a field (a logo by a search box)", field({ image: picture })],
    ["an email field next to a banner + password", field({ type: "email", image: picture,
      passwordNearby: true })],
    ["a word that only contains 'otp' (footprint)", field({ idents: "footprint" })],
  ])("%s ⇒ NOT sensitive", (_name, f) => {
    expect(secret(f)).toBe(false);
  });

  it("is injected into the page verbatim, as one parseable listener", () => {
    // RED when the page stops using the tested scorer (a second copy drifts).
    expect(PAGE_FIELD_SOURCE).toContain(sensitivityScore.toString());
    expect(RECORDER_SOURCE).toContain(PAGE_FIELD_SOURCE);
    expect(() => new Function(`return ${RECORDER_SOURCE};`)).not.toThrow();
    // Self-contained: the injected copy works without this module's scope.
    const injected = new Function(`return ${sensitivityScore.toString()};`)() as
      typeof sensitivityScore;
    expect(injected(field({ image: picture, passwordNearby: true }))).toBe(
      sensitivityScore(field({ image: picture, passwordNearby: true })),
    );
  });
});
