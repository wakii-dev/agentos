/**
 * Provider-specific billing rules (meta-prompt §12): price per 1M tokens, cached input billed at
 * its own rate, reasoning tokens are already inside `output`. Self-hosted models have 0 token
 * cost (consistent with services/runtime/ai/llm_cost.py::SELF_HOSTED_PROVIDER) — their cost is
 * infrastructure, accounted separately. Values are DEMO list prices, not a procurement source.
 */
import type { TokenUsage } from "./types";

export type ProviderKind = "api" | "self-hosted";

export interface ModelPricing {
  model: string;
  label: string;
  provider: string;
  kind: ProviderKind;
  inputPer1M: number;
  outputPer1M: number;
  cachedInputPer1M: number;
}

export const MODEL_PRICING: Record<string, ModelPricing> = {
  "claude-sonnet-5-5": { model: "claude-sonnet-5-5", label: "Claude Sonnet 5.5", provider: "Anthropic", kind: "api", inputPer1M: 3, outputPer1M: 15, cachedInputPer1M: 0.3 },
  "claude-haiku-5-5": { model: "claude-haiku-5-5", label: "Claude Haiku 5.5", provider: "Anthropic", kind: "api", inputPer1M: 1, outputPer1M: 5, cachedInputPer1M: 0.1 },
  "gemma-4-26b": { model: "gemma-4-26b", label: "Gemma 4 26B (H100 nội bộ)", provider: "Self-hosted vLLM", kind: "self-hosted", inputPer1M: 0, outputPer1M: 0, cachedInputPer1M: 0 },
  "gemma-4-e4b-guard": { model: "gemma-4-e4b-guard", label: "Gemma 4 E4B (guard)", provider: "Self-hosted vLLM", kind: "self-hosted", inputPer1M: 0, outputPer1M: 0, cachedInputPer1M: 0 },
};

export function pricingFor(model: string): ModelPricing {
  const p = MODEL_PRICING[model];
  if (!p) throw new Error(`pricing: unknown model "${model}" — add it to MODEL_PRICING (fail-loud, no silent $0)`);
  return p;
}

/** Billable cost of one usage record. Cached tokens are carved OUT of input (no double counting). */
export function tokenCostUsd(model: string, u: TokenUsage): number {
  const p = pricingFor(model);
  if (u.cached > u.input) throw new Error(`pricing: cached (${u.cached}) exceeds input (${u.input}) for ${model}`);
  const freshInput = u.input - u.cached;
  return (freshInput * p.inputPer1M + u.cached * p.cachedInputPer1M + u.output * p.outputPer1M) / 1_000_000;
}

/** Total tokens for "per 1K tokens" metrics: input + output (cached ⊂ input, reasoning ⊂ output). */
export function totalTokens(u: TokenUsage): number {
  return u.input + u.output;
}

export function addTokens(a: TokenUsage, b: TokenUsage): TokenUsage {
  const out: TokenUsage = { input: a.input + b.input, output: a.output + b.output, cached: a.cached + b.cached };
  const r = (a.reasoning ?? 0) + (b.reasoning ?? 0);
  if (r > 0) out.reasoning = r;
  return out;
}
