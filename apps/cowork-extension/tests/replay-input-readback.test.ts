/**
 * An `input` step is clear → type → read back → verify (TD-2211): a date
 * picker that keeps its pre-filled default, or a field that appends, fails
 * the step loudly instead of letting the replay go on with the wrong value.
 */
import { describe, expect, it } from "vitest";

import { inputCandidates, parseDate, parseDateAs, readbackIsDate, renderDate, DATE_PARSE_FORMATS } from "../src/dates";
import { replay } from "../src/replay";
import type { Step } from "../src/steps";
import { fakeCdp, page } from "./fake-cdp";

const field = (value: string, extra: Partial<Step> = {}): Step => ({
  seq: 3,
  action: "input",
  value,
  selectors: [{ strategy: "css", value: "#tu_ngay" }],
  ...extra,
});

const typed = (session: ReturnType<typeof fakeCdp>) =>
  session.sent.filter((call) => call.method === "Input.insertText").map((call) => call.params?.text);

describe("an input step reads its value back", () => {
  it("fails loud when a date picker keeps its pre-filled default date", async () => {
    // RED without the read-back: the replay typed and reported success while
    // the field still showed 01/10/2026 — the wrong date range downloaded.
    const session = fakeCdp({ evaluate: page({ field: { keeps: "01/10/2026" } }) });
    const outcome = await replay(session, { steps: [field("30/06/2026")] });
    expect(outcome).toEqual({ status: "failed", reason: "step_3_date_readback_mismatch", failed_step_seq: 3 });
    // Every format was tried before giving up, as given first, ISO next.
    expect(typed(session)).toEqual(["30/06/2026", "2026-06-30", "30-06-2026", "2026/06/30"]);
    // …and the field was cleared on the way out, not left holding a rejected value.
    const last = session.sent.filter((call) => call.method === "Runtime.evaluate").at(-1);
    expect(String(last?.params?.expression)).toContain("input-fill:clear");
  });

  it("passes the same date shown in another format", async () => {
    const show = (held: string) => (held === "2026-06-30" ? "30/06/2026" : held);
    const session = fakeCdp({ evaluate: page({ field: { shows: show } }) });
    const outcome = await replay(session, { steps: [field("2026-06-30")] });
    expect(outcome.status).toBe("success");
    expect(typed(session)).toEqual(["2026-06-30"]);
  });

  it("ignores a datetime picker's trailing time", async () => {
    const session = fakeCdp({ evaluate: page({ field: { shows: (held) => `${held} 00:00` } }) });
    expect((await replay(session, { steps: [field("30/06/2026")] })).status).toBe("success");
  });

  it("retries the same date in another format when the picker refuses the one given", async () => {
    // An ISO-only picker: anything else does not commit, the box reads empty.
    const isoOnly = (held: string) => (/^\d{4}-\d{2}-\d{2}$/.test(held) ? held : "");
    const session = fakeCdp({ evaluate: page({ field: { shows: isoOnly } }) });
    const outcome = await replay(session, { steps: [field("30/06/2026")] });
    expect(outcome.status).toBe("success");
    expect(typed(session)).toEqual(["30/06/2026", "2026-06-30"]);
  });

  it("clears the field before typing, so nothing is appended to a default", async () => {
    // RED without the clear: the field reads 01/10/202630/06/2026.
    const session = fakeCdp({ evaluate: page({}) });
    session.field.value = "01/10/2026";
    const outcome = await replay(session, { steps: [field("30/06/2026")] });
    expect(outcome.status).toBe("success");
    expect(session.field.value).toBe("30/06/2026");
    const order = session.sent
      .map((call) =>
        call.method === "Input.insertText"
          ? "type"
          : String(call.params?.expression ?? "").includes("input-fill:clear")
            ? "clear"
            : null,
      )
      .filter(Boolean);
    expect(order).toEqual(["clear", "type"]);
  });

  it("fails free text that does not read back as typed, without retrying or echoing it", async () => {
    // A field with maxlength=5: the typed text is cut.
    const session = fakeCdp({ evaluate: page({ field: { shows: (held) => held.slice(0, 5) } }) });
    const outcome = await replay(session, { steps: [field("an.nguyen", { sensitive: true })] });
    expect(outcome).toEqual({ status: "failed", reason: "step_3_input_readback_mismatch", failed_step_seq: 3 });
    expect(typed(session)).toEqual(["an.nguyen"]);
    expect(JSON.stringify(outcome)).not.toContain("an.ng");
  });

  it("accepts free text that differs only by surrounding whitespace", async () => {
    const session = fakeCdp({ evaluate: page({ field: { shows: (held) => ` ${held} ` } }) });
    expect((await replay(session, { steps: [field("10/2026")] })).status).toBe("success");
  });

  it("fails a field that cannot be read back at all", async () => {
    const session = fakeCdp({
      evaluate: (expression, held) =>
        expression.includes("input-fill:readback") ? null : page({})(expression, held),
    });
    const outcome = await replay(session, { steps: [field("abc")] });
    expect(outcome).toEqual({ status: "failed", reason: "step_3_input_readback_mismatch", failed_step_seq: 3 });
  });
});

describe("reading a date the way the server replayer does (dates.py)", () => {
  it("parses the platform's formats, dd/mm first, and refuses a day that does not exist", () => {
    expect(parseDate("30/06/2026")?.date).toEqual({ y: 2026, m: 6, d: 30 });
    expect(parseDate("2026-06-30")?.format.name).toBe("yyyy-mm-dd");
    expect(parseDate("5/6/2026")?.date).toEqual({ y: 2026, m: 6, d: 5 });
    expect(parseDate("31/02/2026")).toBeNull();
    expect(parseDate("10/2026")).toBeNull();
    expect(parseDate("13/25/2026")).toBeNull();
    expect(parseDate("06/30/2026")?.format.name).toBe("mm/dd/yyyy");
  });

  it("decides dd/mm vs mm/dd by the format that was typed", () => {
    const june5 = { y: 2026, m: 6, d: 5 };
    const ddmm = DATE_PARSE_FORMATS[0];
    expect(readbackIsDate("05/06/2026", june5, ddmm)).toBe(true);
    expect(readbackIsDate("06/05/2026", june5, ddmm)).toBe(false);
    expect(readbackIsDate("2026-06-05", june5, ddmm)).toBe(true);
    expect(readbackIsDate("", june5, ddmm)).toBe(false);
    expect(readbackIsDate("Chọn ngày", june5, null)).toBe(false);
  });

  it("orders candidates as given, then ISO, dd/mm, dd-mm, yyyy/mm — without repeats", () => {
    expect(inputCandidates("2026-06-30").candidates.map((c) => c.text)).toEqual([
      "2026-06-30",
      "30/06/2026",
      "30-06-2026",
      "2026/06/30",
    ]);
    expect(inputCandidates("Nguyễn Văn An")).toEqual({
      requested: null,
      candidates: [{ text: "Nguyễn Văn An", format: null }],
    });
    expect(renderDate({ y: 2026, m: 1, d: 2 }, DATE_PARSE_FORMATS[0])).toBe("02/01/2026");
    expect(parseDateAs("2026-1-2", DATE_PARSE_FORMATS[1])).toEqual({ y: 2026, m: 1, d: 2 });
  });
});
