// AUTO-SPLIT from lib/api.ts (behavior-preserving; see lib/api.ts barrel).

import { call, qs } from './_client';
import type { AssumptionsUpdateBody, ValueBreakdown, ValueDefinitions, ValueSummary, ValueTrend, ValueWindowParams } from '@/types/value-metrics';
import type { CreateObjectiveBody, DiagnosisResult, EvidenceResult, Objective, ObjectiveSeriesResult, ObjectivesResult, TrackableMetricsResult } from '@/types/insights';

export const metricsApi = {

  // Diagnostic
  diagnosticQuestions: () => call<{ axes: string[]; questions: Array<{ id: string; axis: string; text: string; guidance: string }> }>('/diagnostic/questions'),
  diagnosticScore: (body: { answers: { question_id: string; score: number }[]; organization_name: string }) =>
    call<{ organization_name: string; overall_score: number; overall_level: number; axis_scores: Array<{ axis: string; score: number; level: number; recommendation: string }>; recommendations: string[] }>('/diagnostic/score', { method: 'POST', body }),

  // Value / ROI metrics (spec: value-tracking-roi-layer)
  valueSummary: (params: ValueWindowParams = {}) =>
    call<ValueSummary>(`/metrics/value/summary${qs(params)}`),
  valueTrend: (params: { from?: string; to?: string; bucket?: string; metric?: string; workflow_id?: string } = {}) =>
    call<ValueTrend>(`/metrics/value/trend${qs(params)}`),
  valueBreakdown: (params: { from?: string; to?: string; group_by?: string } = {}) =>
    call<ValueBreakdown>(`/metrics/value/breakdown${qs(params)}`),
  valueDefinitions: () => call<ValueDefinitions>(`/metrics/value/definitions`),
  updateValueAssumptions: (body: AssumptionsUpdateBody) =>
    call<{ tenant_id: string; updated: Record<string, number> }>(`/metrics/value/assumptions`, { method: 'PUT', body }),

  // Flow bottleneck diagnosis + goals (spec: flow-bottleneck-diagnosis-goals)
  diagnosisBottlenecks: (params: { domain?: string; window_days?: number; limit?: number; scope?: string } = {}) =>
    call<DiagnosisResult>(`/diagnosis/bottlenecks${qs(params)}`),
  diagnosisEvidence: (ref: string, params: { domain?: string; window_days?: number; scope?: string } = {}) =>
    call<EvidenceResult>(`/diagnosis/bottlenecks/${encodeURIComponent(ref)}/evidence${qs(params)}`),
  diagnosisRefresh: (params: { domain?: string; window_days?: number } = {}) =>
    call<unknown>(`/diagnosis/refresh${qs(params)}`, { method: 'POST' }),
  listGoals: (params: { domain?: string } = {}) =>
    call<ObjectivesResult>(`/goals${qs(params)}`),
  goalMetrics: () => call<TrackableMetricsResult>(`/goals/metrics`),
  goalSeries: (id: string) => call<ObjectiveSeriesResult>(`/goals/${encodeURIComponent(id)}/series`),
  createGoal: (body: CreateObjectiveBody) => call<Objective>(`/goals`, { method: 'POST', body }),
  updateGoal: (id: string, body: Partial<CreateObjectiveBody>) =>
    call<Objective>(`/goals/${encodeURIComponent(id)}`, { method: 'PATCH', body }),
  createGoalFromBottleneck: (body: CreateObjectiveBody) =>
    call<Objective>(`/goals/from-bottleneck`, { method: 'POST', body }),
};
