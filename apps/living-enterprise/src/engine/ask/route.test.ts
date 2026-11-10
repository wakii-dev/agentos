/**
 * The catalogue and the router (R-19): each of the ten intents is reached from its sample question in
 * Vietnamese with diacritics, Vietnamese without them, and English; a mission stays a mission; a scripted
 * prompt typed exactly stays a mission even when it reads like a question.
 */
import { describe, expect, it } from "vitest";
import type { AskIntent } from "@/domain/types";
import { DEMO_WORKERS } from "@/demo/workers";
import { DEMO_MISSIONS } from "@/demo/missions";
import { ASK_INTENTS, CATALOG, QUICK_QUESTIONS, UNKNOWN_SUGGESTIONS } from "./catalog";
import { intentScore, isQuestion, namedWorker, routeText } from "./route";
import { normalizeText, wordLine } from "./normalize";
import { sampleQuestion } from "./answer";

/** Vietnamese typed without diacritics, case kept. */
const bare = (s: string) => s.normalize("NFD").replace(/\p{M}/gu, "").replace(/đ/g, "d").replace(/Đ/g, "D");
const templates = DEMO_MISSIONS.flatMap((m) => [m.prompt.vi, m.prompt.en]);
const worker = DEMO_WORKERS[0];
const workerName = worker.baseName ?? worker.name;

describe("the catalogue", () => {
  it("has the ten intents of §Design, each with keywords, a sample in both languages and two follow-ups", () => {
    expect([...ASK_INTENTS].sort()).toEqual(["busiest", "cost", "done-today", "failures", "hours-saved", "longest-approval", "sla-risk", "slow", "waiting-cost", "worker-status"]);
    for (const i of ASK_INTENTS) {
      const spec = CATALOG[i];
      expect(spec.keywords.length, i).toBeGreaterThan(0);
      for (const k of spec.keywords) expect(k, `${i}: keywords are folded`).toBe(normalizeText(k));
      expect(spec.sample.vi && spec.sample.en, i).toBeTruthy();
      expect(spec.follow).toHaveLength(2);
      expect(spec.follow, i).not.toContain(i);
    }
    expect(UNKNOWN_SUGGESTIONS).toHaveLength(3);
    expect(QUICK_QUESTIONS.length).toBeGreaterThanOrEqual(4);
  });

  const cases = ASK_INTENTS.flatMap((intent) => {
    const q = sampleQuestion(intent, DEMO_WORKERS);
    return [
      { intent, lang: "vi", text: q.vi },
      { intent, lang: "vi, no diacritics", text: bare(q.vi) },
      { intent, lang: "en", text: q.en },
    ];
  });
  it.each(cases)("$intent ($lang): \"$text\"", ({ intent, text }) => {
    const r = routeText(text, DEMO_WORKERS, templates);
    expect(r.kind).toBe("question");
    if (r.kind !== "question") return;
    expect(r.intent).toBe(intent as AskIntent);
    if (intent === "worker-status") expect(r.workerId).toBe(worker.id);
    else expect(r.workerId).toBeNull();
  });

  it("other words for the same questions", () => {
    const ask = (s: string) => { const r = routeText(s, DEMO_WORKERS); return r.kind === "question" ? r.intent : "mission"; };
    expect(ask("Đội nào quá tải?")).toBe("busiest");
    expect(ask("which approvals are pending?")).toBe("longest-approval");
    expect(ask("Có khối nào trễ hạn chốt hôm nay không?")).toBe("sla-risk");
    expect(ask("bao nhieu viec da hoan thanh?")).toBe("done-today");
    expect(ask("How much is the delay costing?")).toBe("waiting-cost");
    expect(ask("Thời tiết Sài Gòn thế nào?")).toBeNull();
  });
});

describe("the router", () => {
  it("a question ends with ?, has a question word, or two keywords of one intent", () => {
    expect(isQuestion("hom nay on khong?")).toBe(true);
    expect(isQuestion("cho toi biet viec gi dang cham")).toBe(true);
    expect(isQuestion("chi phi van hanh thang nay")).toBe(true); // "chi phi van hanh" + "thang nay"
    expect(isQuestion("chi phi")).toBe(false); // one keyword only
    expect(isQuestion("")).toBe(false);
    // A phrase inside a longer matched phrase counts once: "phe duyet" holds "duyet".
    expect(intentScore(wordLine("trinh phe duyet"), "longest-approval")).toBe(1);
  });
  it("missions stay missions: free words, and the scripted prompts typed exactly", () => {
    expect(routeText("xyzzy qwerty", DEMO_WORKERS, templates)).toEqual({ kind: "mission" });
    expect(routeText("Đối soát giao dịch thu hộ rồi trình phê duyệt", DEMO_WORKERS, templates)).toEqual({ kind: "mission" });
    for (const p of templates) expect(routeText(p, DEMO_WORKERS, templates), p).toEqual({ kind: "mission" });
  });
  it("names a digital worker by its name, its base name, or the name without its first word", () => {
    const line = (s: string) => wordLine(s);
    expect(namedWorker(line(`${workerName} đang làm gì?`), DEMO_WORKERS)).toBe(worker.id);
    expect(namedWorker(line(`${bare(workerName).toLowerCase()} dang lam gi`), DEMO_WORKERS)).toBe(worker.id);
    const rest = workerName.split(" ").slice(1).join(" ");
    if (rest.split(" ").length >= 2) expect(namedWorker(line(`${rest} đang làm gì?`), DEMO_WORKERS)).toBe(worker.id);
    expect(namedWorker(line("ai đang làm gì?"), DEMO_WORKERS)).toBeNull();
  });
});
