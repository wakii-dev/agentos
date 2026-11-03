import { describe, expect, it } from "vitest";
import safeIdCases from "./__fixtures__/safe-id-cases.json";
import { REDACTED, SAFE_ID, SAFE_ID_PREFIXES, redactText, redactUrl } from "./redact";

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

// R-17 / AD-31: id hệ thống trong path giữ nguyên, phần còn lại vẫn che. Dữ liệu giả ghép lúc chạy.
describe("redactUrl — id hệ thống trong path (R-17)", () => {
  const UUID = "550e8400-e29b-41d4-a716-" + "446655440000";
  const CCCD = "0791" + "23456789";
  const MST = "0312" + "345678";
  const PHONE_HEX_UUID = "550e8400-e29b-41d4-a716-a" + FAKE_PHONE + "b"; // SĐT khớp bên trong nhóm hex
  const EMAIL = "nv.a" + "@" + "example.vn";

  it.each([
    `/runs/${UUID}`,
    `/runs/${UUID.toUpperCase()}/audit`,
    "/workflows/wf_0123456789ab",
    "/workflows/wf_0a1b2c3d",
    "https://h/x/fb_0123456789abcdef/attachments",
    `https://portal.example:8443/runs/${UUID}?tab=steps#log`,
  ])("giữ nguyên %s", (u) => {
    expect(redactUrl(u)).toBe(u);
  });

  it("không che SĐT nằm trong id hex (đỏ khi bỏ luật giữ id)", () => {
    expect(redactUrl(`/runs/${PHONE_HEX_UUID}`)).toBe(`/runs/${PHONE_HEX_UUID}`);
    expect(redactUrl(`/workflows/wf_${FAKE_PHONE}ab`)).toBe(`/workflows/wf_${FAKE_PHONE}ab`);
  });

  it.each([
    [`/x/abc_${FAKE_PHONE}`, `/x/abc_${REDACTED}`],
    [`/x/run_${FAKE_PHONE}`, `/x/run_${REDACTED}`],
    [`/hr/${FAKE_PHONE}/${UUID}`, `/hr/${REDACTED}/${UUID}`],
  ])("đoạn không phải id an toàn vẫn che: %s", (input, expected) => {
    expect(redactUrl(input)).toBe(expected);
  });

  it("email/tham số nhạy cảm trong query + fragment vẫn che cạnh id an toàn", () => {
    expect(redactUrl(`https://h/runs/${UUID}?owner=${EMAIL}&code=x#to=${EMAIL}`)).toBe(
      `https://h/runs/${UUID}?owner=${REDACTED}&code=${REDACTED}#to=${REDACTED}`,
    );
  });

  it("dạng id an toàn trong query không được giữ chỗ", () => {
    expect(redactUrl(`/a?x=wf_${FAKE_PHONE}ab`)).toBe(`/a?x=wf_${REDACTED}ab`);
  });

  it("chuỗi có sẵn ký tự private-use ⇒ không giữ chỗ (không giả mạo được)", () => {
    expect(redactUrl(`/workflows/wf_${FAKE_PHONE}ab/\ue000`)).toBe(`/workflows/wf_${REDACTED}ab/\ue000`);
  });

  it("SAFE_ID chỉ nhận hex — không chứa được email/tên/dãy toàn số", () => {
    for (const bad of [
      EMAIL, `wf_${EMAIL}`, "wf_nguyenvana", "run_0123456789ag", `${UUID.slice(0, -1)}g`, `${UUID}0`,
      "run_ab12", `x${UUID}`, `wf_${"a".repeat(65)}`, "workflow_0123456789ab", `run_${CCCD}`, MST,
      `00000000-0000-0000-0000-${CCCD}`,
    ]) {
      expect(SAFE_ID.test(bad), bad).toBe(false);
    }
    for (const good of [UUID, ...SAFE_ID_PREFIXES.map((p) => `${p}_0123456789ab`)]) {
      expect(SAFE_ID.test(good), good).toBe(true);
      expect(good).toMatch(/^[0-9a-z_-]+$/);
    }
  });
});

// Review 1b #4: cùng fixture với test_feedback_redaction_paths.py (parity Python ⇄ TS).
describe("SAFE_ID — parity với server (fixture chung)", () => {
  it("danh sách tiền tố trùng fixture", () => {
    expect([...SAFE_ID_PREFIXES]).toEqual(safeIdCases.prefixes);
  });

  it.each(safeIdCases.keep)("giữ %s", (seg) => {
    expect(SAFE_ID.test(seg)).toBe(true);
  });

  it.each(safeIdCases.mask)("không giữ %j", (seg) => {
    expect(SAFE_ID.test(seg)).toBe(false);
  });

  it("mọi tiền tố: hex có chữ ⇒ giữ, toàn số ⇒ không (sinh lúc chạy)", () => {
    const digits = "0".repeat(6);
    for (const p of safeIdCases.prefixes) {
      expect(SAFE_ID.test(`${p}_${digits}a`)).toBe(true);
      expect(SAFE_ID.test(`${p}_${digits}`)).toBe(false);
    }
    expect(SAFE_ID.test([8, 4, 4, 4, 12].map((n) => "0".repeat(n)).join("-"))).toBe(false);
  });
});
