import { describe, expect, it } from "vitest";
import { REDACTED, redactText, redactUrl } from "./redact";

// Dữ liệu giả ghép lúc chạy để không lọt secret-scan (handoff platform-feedback CONSTRAINTS).
const FAKE_JWT = ["eyJ" + "hbGciOiJIUzI1NiJ9", "eyJ" + "zdWIiOiIxIn0", "c2lnbmF0dXJl"].join(".");
const FAKE_PHONE = "09" + "00000000";

describe("redactText", () => {
  it("che JWT", () => {
    expect(redactText(`token ${FAKE_JWT} end`)).toBe(`token ${REDACTED} end`);
  });

  it("che Bearer token, giữ chữ Bearer", () => {
    expect(redactText("got Bearer abc.DEF-123_x/y+z== ok")).toBe(`got Bearer ${REDACTED} ok`);
  });

  it.each([
    ["cookie: a=1; b=2", `cookie: ${REDACTED}`],
    ["Set-Cookie=sid=abc; Path=/", `Set-Cookie=${REDACTED}`],
    ["Authorization: Bearer xyz", `Authorization: ${REDACTED}`],
    ['{"authorization": "Basic Zm9v"}', `{"authorization": ${REDACTED}`],
  ])("che giá trị header %s", (input, expected) => {
    expect(redactText(input)).toBe(expected);
  });

  it("chỉ che tới hết dòng của header", () => {
    expect(redactText("cookie: x\nnext line")).toBe(`cookie: ${REDACTED}\nnext line`);
  });

  it("che email", () => {
    expect(redactText("mail user@example.com now")).toBe(`mail ${REDACTED} now`);
  });

  it.each([FAKE_PHONE, "+84" + "900000000", "84" + "900000000"])("che SĐT VN %s", (phone) => {
    expect(redactText(`call ${phone}.`)).toBe(`call ${REDACTED}.`);
  });

  it("không che dãy số dài hơn hoặc đầu số không phải di động", () => {
    expect(redactText(`id 1${FAKE_PHONE}2`)).toBe(`id 1${FAKE_PHONE}2`);
    expect(redactText("tel 0" + "200000000")).toBe("tel 0200000000");
  });

  it("idempotent và để nguyên chuỗi thường", () => {
    const once = redactText(`x ${FAKE_JWT} user@example.com ${FAKE_PHONE}`);
    expect(redactText(once)).toBe(once);
    expect(redactText("TypeError: x is undefined")).toBe("TypeError: x is undefined");
    expect(redactText("")).toBe("");
  });
});

describe("redactUrl", () => {
  it("che giá trị mọi tham số nhạy cảm, giữ tham số khác", () => {
    const u =
      "https://h.example.com/p?token=a&access_token=b&id_token=c&refresh_token=d&code=e&state=f&session=g&sid=h&page=2";
    const out = redactUrl(u);
    for (const k of ["token", "access_token", "id_token", "refresh_token", "code", "state", "session", "sid"]) {
      expect(out).toContain(`${k}=${REDACTED}`);
    }
    expect(out).toContain("page=2");
    expect(out).not.toMatch(/=[a-h](&|$)/);
  });

  it("che trong fragment và không phân biệt hoa thường", () => {
    expect(redactUrl("https://h/cb#Access_Token=zzz&x=1")).toBe(`https://h/cb#Access_Token=${REDACTED}&x=1`);
  });

  it("không che tham số chỉ chứa tên nhạy cảm như một phần", () => {
    expect(redactUrl("https://h/p?postcode=70000&mytoken=1")).toBe("https://h/p?postcode=70000&mytoken=1");
  });

  it("che email/JWT trong path và chuỗi không phải URL hợp lệ", () => {
    expect(redactUrl("/users/user@example.com/x")).toBe(`/users/${REDACTED}/x`);
    expect(redactUrl(`not a url ?code=1 ${FAKE_JWT}`)).toBe(`not a url ?code=${REDACTED} ${REDACTED}`);
  });
});
