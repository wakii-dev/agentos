/**
 * The question catalogue of "Hỏi là bay tới" (spec R-19, §Design "Danh mục câu hỏi"): ten intents, each with
 * the words that point to it (folded: lowercase, no diacritics, see normalize.ts), a sample question in both
 * languages and two follow-up questions. Deterministic: no model reads the words, the router counts them.
 *
 * Keywords are whole-word phrases. A phrase inside a longer matched phrase of the same intent counts once
 * ("phe duyet" holds "duyet"), so the "≥ 2 keywords ⇒ question" rule needs two different clues.
 */
import type { AskIntent } from "@/domain/types";
import type { Message } from "@/i18n";

export interface IntentSpec {
  /** Folded phrases, Vietnamese and English. */
  keywords: readonly string[];
  /** The sample question; worker-status writes `{name}` for a digital worker's name. */
  sample: Message;
  /** The two questions offered after this answer. */
  follow: readonly [AskIntent, AskIntent];
}

/** Order breaks ties between intents with the same score: the more specific one first. */
export const ASK_INTENTS: readonly AskIntent[] = [
  "worker-status", "longest-approval", "waiting-cost", "sla-risk", "slow", "failures", "busiest", "done-today", "hours-saved", "cost",
];

export const CATALOG: Record<AskIntent, IntentSpec> = {
  slow: {
    keywords: ["cham", "cham tre", "lau hon binh thuong", "slow", "slowest", "running slow", "taking long", "lagging"],
    sample: { vi: "Hôm nay việc gì đang chậm?", en: "What work is running slow today?" },
    follow: ["busiest", "longest-approval"],
  },
  "longest-approval": {
    keywords: ["cho duyet", "phe duyet", "duyet", "nguoi duyet", "approval", "approvals", "approve", "approver", "sign off"],
    sample: { vi: "Ai đang chờ duyệt lâu nhất?", en: "Who has waited longest for approval?" },
    follow: ["waiting-cost", "sla-risk"],
  },
  busiest: {
    // Not "ban" alone: "bạn" and "bản" fold to the same word.
    keywords: ["ban nhat", "ban ron", "dang ban", "doi nao", "qua tai", "nhieu viec nhat", "busy", "busiest", "overloaded", "most work"],
    sample: { vi: "Đội nào đang bận nhất?", en: "Which team is busiest?" },
    follow: ["sla-risk", "slow"],
  },
  "done-today": {
    keywords: ["xong", "hoan thanh", "hoan tat", "da lam", "done", "completed", "finished", "tasks done"],
    sample: { vi: "Hôm nay xong bao nhiêu việc?", en: "How many tasks are done today?" },
    follow: ["hours-saved", "failures"],
  },
  "hours-saved": {
    keywords: ["gio cong", "tiet kiem", "tiet kiem gio", "hours", "hours saved", "saved", "time saved"],
    sample: { vi: "Tiết kiệm được bao nhiêu giờ công?", en: "How many hours have we saved?" },
    follow: ["cost", "done-today"],
  },
  failures: {
    keywords: ["loi", "bi loi", "that bai", "hong", "su co", "failed", "fail", "fails", "failure", "failures", "error", "errors"],
    sample: { vi: "Việc nào bị lỗi, vì sao?", en: "Which work failed, and why?" },
    follow: ["slow", "done-today"],
  },
  cost: {
    keywords: ["chi phi", "chi phi van hanh", "van hanh", "thang nay", "cost", "costs", "running cost", "spend", "spending", "this month"],
    sample: { vi: "Chi phí vận hành tháng này bao nhiêu?", en: "What does running cost this month?" },
    follow: ["hours-saved", "waiting-cost"],
  },
  "sla-risk": {
    keywords: ["tre han", "sap tre", "tre", "han", "han chot", "sla", "deadline", "deadlines", "late", "miss", "overdue", "on time"],
    sample: { vi: "Có việc nào sắp trễ hạn không?", en: "Is any work about to miss its deadline?" },
    follow: ["busiest", "waiting-cost"],
  },
  "waiting-cost": {
    keywords: ["cho doi", "gia cua cho doi", "ton", "dang ton", "waiting", "costing", "cost of waiting", "delay", "delays"],
    sample: { vi: "Chờ đợi đang tốn bao nhiêu?", en: "What is waiting costing us?" },
    follow: ["longest-approval", "sla-risk"],
  },
  "worker-status": {
    keywords: ["dang lam gi", "lam gi", "doing", "working on"],
    sample: { vi: "{name} đang làm gì?", en: "What is {name} doing?" },
    follow: ["slow", "busiest"],
  },
};

/** Question words of the router (§Design "Định tuyến"), folded. */
export const QUESTION_WORDS: readonly string[] = [
  "gi", "nao", "ai", "bao nhieu", "bao lau", "dau", "sao", "what", "which", "who", "how many", "how much", "where", "why",
];

/** Three suggestions when a question is not understood. */
export const UNKNOWN_SUGGESTIONS: readonly AskIntent[] = ["slow", "longest-approval", "sla-risk"];

/** Quick questions offered in the composer, one click each. */
export const QUICK_QUESTIONS: readonly AskIntent[] = ["slow", "longest-approval", "busiest", "sla-risk", "waiting-cost", "done-today"];
