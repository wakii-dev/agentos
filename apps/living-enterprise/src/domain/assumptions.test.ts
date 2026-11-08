import { describe, expect, it } from "vitest";
import {
  ASSUMPTIONS_KEY, ASSUMPTIONS_MAX, ROLE_MAX, applyAssumptions, assumedFields, draftOf, formOf, nextAssumptionSet, parseMoneyInput,
  parseSlaInput, parseStoredAssumptions, provenanceOf, serializeAssumptions, vnDate, type AssumptionDraft, type AssumptionForm,
} from "./assumptions";
import { ASSUMABLE_FIELDS, FEED_FIELDS, type AssumptionSet, type WorkFeed } from "./types";

const SET: AssumptionSet = {
  version: 1,
  savedAt: "2026-11-08",
  enteredByRole: "Giám đốc vận hành",
  slaTarget: { finance: "17:30" },
  delayRatePerHourUsd: { finance: 42.5 },
  teamCostUsdPerMonth: {},
  setupCostUsdPerWorker: null,
};

const raw = (v: unknown) => JSON.stringify(v);

describe("parseStoredAssumptions", () => {
  it("uses the key and the size the spec fixes", () => {
    expect(ASSUMPTIONS_KEY).toBe("le.assumptions.v1");
    expect(ASSUMPTIONS_MAX).toBe(10);
  });

  it.each<[string, string | null]>([["nothing stored", null], ["an empty string", ""], ["an empty list", "[]"]])(
    "%s ⇒ no table, not corrupt", (_label, input) => {
      expect(parseStoredAssumptions(input)).toEqual({ history: [], corrupt: false });
    },
  );

  it("reads a valid table back unchanged", () => {
    expect(parseStoredAssumptions(raw([SET]))).toEqual({ history: [SET], corrupt: false });
  });

  it("a null cell is an empty cell (N/A), and a missing setup cost is null", () => {
    const noSetup: Partial<AssumptionSet> = { ...SET };
    delete noSetup.setupCostUsdPerWorker;
    const out = parseStoredAssumptions(raw([{ ...noSetup, slaTarget: { finance: "17:30", hr: null } }]));
    expect(out.corrupt).toBe(false);
    expect(out.history[0]?.slaTarget).toEqual({ finance: "17:30" });
    expect(out.history[0]?.setupCostUsdPerWorker).toBeNull();
  });

  it.each<[string, unknown]>([
    ["bad JSON", "{not json"],
    ["not a list", { ...SET }],
    ["negative money", [{ ...SET, delayRatePerHourUsd: { finance: -1 } }]],
    ["money that is not finite", raw([{ ...SET, teamCostUsdPerMonth: { finance: 0 } }]).replace('"finance":0', '"finance":1e999')],
    ["money as text", [{ ...SET, delayRatePerHourUsd: { finance: "42" } }]],
    ["negative setup cost", [{ ...SET, setupCostUsdPerWorker: -5 }]],
    ["an SLA that is not HH:mm", [{ ...SET, slaTarget: { finance: "5:30 PM" } }]],
    ["an SLA hour past 23", [{ ...SET, slaTarget: { finance: "24:00" } }]],
    ["an unknown department", [{ ...SET, slaTarget: { accounting: "17:30" } }]],
    ["no role", [{ ...SET, enteredByRole: "  " }]],
    ["a bad date", [{ ...SET, savedAt: "08/11/2026" }]],
    ["version 0", [{ ...SET, version: 0 }]],
    ["a fractional version", [{ ...SET, version: 1.5 }]],
    ["versions not rising", [{ ...SET, version: 2 }, { ...SET, version: 2 }]],
  ])("%s ⇒ the whole table is dropped and flagged", (_label, value) => {
    const input = typeof value === "string" ? value : raw(value);
    expect(parseStoredAssumptions(input)).toEqual({ history: [], corrupt: true });
  });

  it("keeps the 10 newest, newest last", () => {
    const many = Array.from({ length: 12 }, (_, i) => ({ ...SET, version: i + 1 }));
    const { history } = parseStoredAssumptions(raw(many));
    expect(history.map((s) => s.version)).toEqual([3, 4, 5, 6, 7, 8, 9, 10, 11, 12]);
  });

  it("round-trips through serializeAssumptions", () => {
    const history = [SET, { ...SET, version: 2, setupCostUsdPerWorker: 1200 }];
    expect(parseStoredAssumptions(serializeAssumptions(history)).history).toEqual(history);
  });
});

describe("nextAssumptionSet", () => {
  const draft: AssumptionDraft = { enteredByRole: "Giám đốc tài chính", slaTarget: {}, delayRatePerHourUsd: { hr: 10 }, teamCostUsdPerMonth: {}, setupCostUsdPerWorker: 900 };
  // 2026-11-08 18:30 UTC is already 2026-11-09 01:30 in Vietnam (UTC+7).
  const lateUtc = Date.UTC(2026, 10, 8, 18, 30);

  it("is version 1 on an empty history, last + 1 after, dated in Vietnam time", () => {
    expect(nextAssumptionSet([], draft, lateUtc)).toMatchObject({ version: 1, savedAt: "2026-11-09" });
    expect(nextAssumptionSet([SET, { ...SET, version: 4 }], draft, lateUtc)?.version).toBe(5);
    expect(vnDate(lateUtc)).toBe("2026-11-09");
  });

  it("refuses a draft with no role or a bad cell", () => {
    expect(nextAssumptionSet([], { ...draft, enteredByRole: "" }, lateUtc)).toBeNull();
    expect(nextAssumptionSet([], { ...draft, slaTarget: { hr: "25:00" } }, lateUtc)).toBeNull();
  });
});

describe("applyAssumptions", () => {
  const live: WorkFeed = { mode: "live", asOf: 1, items: [], missing: new Set(FEED_FIELDS), historyFrom: null, assumptions: null };

  it("Demo: the feed is returned as it is, the table is never read", () => {
    const demo: WorkFeed = { ...live, mode: "demo", missing: new Set() };
    expect(applyAssumptions(demo, SET)).toBe(demo);
  });

  it("Live, no table: every assumable field stays missing", () => {
    const out = applyAssumptions(live, null);
    for (const f of ASSUMABLE_FIELDS) expect(out.missing.has(f)).toBe(true);
    expect(out.assumptions).toBeNull();
  });

  it("Live: only the fields with a number leave missing; the input is not mutated", () => {
    const out = applyAssumptions(live, SET);
    expect([...assumedFields(SET)].sort()).toEqual(["delayRates", "slaTargets"]);
    expect(out.missing.has("slaTargets")).toBe(false);
    expect(out.missing.has("delayRates")).toBe(false);
    expect(out.missing.has("teamCost")).toBe(true);
    expect(out.missing.has("setupCost")).toBe(true);
    expect(out.missing.has("runs")).toBe(true);
    expect(out.assumptions).toBe(SET);
    expect(live.missing.size).toBe(FEED_FIELDS.length);
  });

  it("never fills a platform field (runs, approvals, waitData …)", () => {
    const full: AssumptionSet = { ...SET, teamCostUsdPerMonth: { finance: 3000 }, setupCostUsdPerWorker: 500 };
    const out = applyAssumptions(live, full);
    expect([...out.missing].sort()).toEqual(["approvals", "runs", "stream", "summary", "waitData"]);
  });
});

describe("provenanceOf", () => {
  it("Demo is simulated; Live with a table input is assumed, never measured", () => {
    expect(provenanceOf("demo", true)).toBe("simulated");
    expect(provenanceOf("demo", false)).toBe("simulated");
    expect(provenanceOf("live", true)).toBe("assumed");
    expect(provenanceOf("live", false)).toBe("measured");
  });
});

describe("the Settings form (T-11)", () => {
  describe("parseMoneyInput", () => {
    it.each<[string, number | null]>([
      ["", null], ["   ", null], ["0", 0], ["42", 42], ["42.5", 42.5], ["42.50", 42.5], [" 1250.00 ", 1250], ["999999999999.99", 999_999_999_999.99],
    ])("%j ⇒ %s", (raw, expected) => {
      expect(parseMoneyInput(raw)).toBe(expected);
    });

    it.each<[string, string]>([
      ["a comma decimal", "42,5"], ["thousands with a dot (3 decimals)", "1.000"], ["thousands with a comma", "1,000"],
      ["three decimals", "1.234"], ["a sign", "-5"], ["a plus", "+5"], ["a currency sign", "$40"], ["an exponent", "1e3"],
      ["text", "forty"], ["a trailing dot", "42."], ["a leading dot", ".5"], ["too many digits", "1234567890123"],
    ])("%s (%j) ⇒ invalid, never saved", (_label, raw) => {
      expect(parseMoneyInput(raw)).toBe("invalid");
    });
  });

  describe("parseSlaInput", () => {
    it("HH:mm ⇒ itself; empty ⇒ null; anything else ⇒ invalid", () => {
      expect(parseSlaInput("17:30")).toBe("17:30");
      expect(parseSlaInput(" 08:05 ")).toBe("08:05");
      expect(parseSlaInput("")).toBeNull();
      for (const bad of ["24:00", "7:30", "17:60", "17h30", "5:30 PM"]) expect(parseSlaInput(bad)).toBe("invalid");
    });
  });

  const emptyForm = (): AssumptionForm => formOf(null);

  it("formOf(null) is an empty form; formOf(set) shows the set's cells as text", () => {
    expect(emptyForm()).toEqual({ enteredByRole: "", cells: { slaTarget: {}, delayRatePerHourUsd: {}, teamCostUsdPerMonth: {} }, setupCostUsdPerWorker: "" });
    const full: AssumptionSet = { ...SET, teamCostUsdPerMonth: { hr: 3000 }, setupCostUsdPerWorker: 1200.5 };
    expect(formOf(full)).toEqual({
      enteredByRole: "Giám đốc vận hành",
      cells: { slaTarget: { finance: "17:30" }, delayRatePerHourUsd: { finance: "42.5" }, teamCostUsdPerMonth: { hr: "3000" } },
      setupCostUsdPerWorker: "1200.5",
    });
  });

  it("draftOf(formOf(set)) gives back the set's numbers (the form loses nothing)", () => {
    const full: AssumptionSet = { ...SET, teamCostUsdPerMonth: { hr: 3000 }, setupCostUsdPerWorker: 1200.5 };
    const { draft, invalid } = draftOf(formOf(full));
    expect(invalid).toEqual([]);
    expect(draft).toEqual({
      enteredByRole: full.enteredByRole, slaTarget: full.slaTarget, delayRatePerHourUsd: full.delayRatePerHourUsd,
      teamCostUsdPerMonth: full.teamCostUsdPerMonth, setupCostUsdPerWorker: 1200.5,
    });
  });

  it("empty cells are dropped (N/A for that department); an empty setup cost is null", () => {
    const form = emptyForm();
    form.enteredByRole = "  Trưởng phòng nhân sự ";
    form.cells.delayRatePerHourUsd = { hr: "10", finance: "" };
    form.cells.slaTarget = { hr: "" };
    expect(draftOf(form)).toEqual({
      draft: { enteredByRole: "Trưởng phòng nhân sự", slaTarget: {}, delayRatePerHourUsd: { hr: 10 }, teamCostUsdPerMonth: {}, setupCostUsdPerWorker: null },
      invalid: [],
    });
  });

  it("lists every invalid cell and gives no draft", () => {
    const form = emptyForm();
    form.cells.slaTarget = { finance: "25:00" };
    form.cells.delayRatePerHourUsd = { hr: "1.000" };
    form.cells.teamCostUsdPerMonth = { legal: "abc", finance: "12" };
    form.setupCostUsdPerWorker = "-1";
    expect(draftOf(form)).toEqual({
      draft: null,
      invalid: ["enteredByRole", "slaTarget.finance", "delayRatePerHourUsd.hr", "teamCostUsdPerMonth.legal", "setupCostUsdPerWorker"],
    });
  });

  it("the role is required and capped", () => {
    const form = emptyForm();
    form.enteredByRole = "   ";
    expect(draftOf(form).invalid).toEqual(["enteredByRole"]);
    form.enteredByRole = "x".repeat(ROLE_MAX);
    expect(draftOf(form).draft?.enteredByRole).toHaveLength(ROLE_MAX);
    form.enteredByRole = "x".repeat(ROLE_MAX + 1);
    expect(draftOf(form).invalid).toEqual(["enteredByRole"]);
  });

  it("ignores a key that is not a department (never stored)", () => {
    const form = emptyForm();
    form.enteredByRole = "CFO";
    (form.cells.slaTarget as Record<string, string>).accounting = "17:30";
    expect(draftOf(form).draft?.slaTarget).toEqual({});
  });

  it("a valid draft is saveable as the next version", () => {
    const form = emptyForm();
    form.enteredByRole = "CFO";
    form.cells.slaTarget = { finance: "17:30" };
    const { draft } = draftOf(form);
    expect(nextAssumptionSet([SET], draft!, Date.UTC(2026, 10, 8, 3))).toMatchObject({ version: 2, savedAt: "2026-11-08", slaTarget: { finance: "17:30" } });
  });
});
