/** "Hỏi là bay tới" (spec R-19): the catalogue, the router, the deterministic answers and the store side. */
export { ASK_INTENTS, CATALOG, QUICK_QUESTIONS, QUESTION_WORDS, UNKNOWN_SUGGESTIONS } from "./catalog";
export { isQuestion, routeText, type AskRoute } from "./route";
export { normalizeText } from "./normalize";
export { answerQuestion, askAnswerOf, intentOf, sampleQuestion, unknownAnswer } from "./answer";
export { ask, askContextOf, askNow, askOnlyHere, closeAnswer, flyTo, routeOf, showAnswer, targetKey } from "./session";
export { assumedTagMessage } from "./provenance";
export type { AskAnswer, AskContext } from "./types";
