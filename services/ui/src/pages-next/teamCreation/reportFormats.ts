import type { ReportFormatCapability } from '@/lib/api';
import type { AgentData } from './draftReducer';

export interface UnsupportedReportFormat {
  agentId: string;
  agentName: string;
  requestedFormat: string;
}

function requestedFormats(params: Record<string, unknown>): string[] {
  if (Array.isArray(params.deliverables)) {
    return params.deliverables.flatMap((item) => {
      if (!item || typeof item !== 'object') return [];
      const format = (item as Record<string, unknown>).format;
      return typeof format === 'string' && format.trim() ? [format.trim()] : [];
    });
  }
  return typeof params.format === 'string' && params.format.trim() ? [params.format.trim()] : [];
}

/** Pure proposal/trial gate derived only from DraftState agents + the runtime registry. */
export function unsupportedReportFormats(
  agents: AgentData[], formats: ReportFormatCapability[] | undefined,
): UnsupportedReportFormat[] {
  if (!formats) return [];
  const supported = new Set(formats.map((format) => format.id));
  return agents.flatMap((agent) => (agent.agent_spec?.operations ?? []).flatMap((operation) => {
    if (operation.kind !== 'report') return [];
    return requestedFormats(operation.params ?? {})
      .filter((format) => !supported.has(format))
      .map((requestedFormat) => ({ agentId: agent.id, agentName: agent.name, requestedFormat }));
  }));
}
