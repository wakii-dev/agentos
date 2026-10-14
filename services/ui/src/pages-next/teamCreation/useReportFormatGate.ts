import { useCallback, useMemo } from 'react';
import { useQuery } from '@tanstack/react-query';
import { useIntl } from 'react-intl';
import { toast } from 'sonner';
import { api } from '@/lib/api';
import { PHASES, type AgentData, type Phase } from './draftReducer';
import { unsupportedReportFormats } from './reportFormats';

/** Registry-backed proposal validation. Agents remain the DraftState-owned source; this
 * hook only derives transient capability state and the shared forward-navigation guard. */
export function useReportFormatGate(agents: AgentData[]) {
  const intl = useIntl();
  const { data } = useQuery({
    queryKey: ['report-formats'],
    queryFn: () => api.listReportFormats(),
    staleTime: 5 * 60_000,
  });
  const issues = useMemo(
    () => unsupportedReportFormats(agents, data?.formats),
    [agents, data?.formats],
  );
  const blockTarget = useCallback((target: Phase): boolean => {
    if (PHASES.indexOf(target) < PHASES.indexOf('trial') || issues.length === 0) return false;
    const issue = issues[0];
    toast.error(intl.formatMessage(
      { id: 'team_creation.report.trial_blocked', defaultMessage: 'Định dạng đầu ra “{format}” hiện chưa được hỗ trợ. Vui lòng sửa cấu hình output tại {agentName}.' },
      { format: issue.requestedFormat, agentName: issue.agentName },
    ));
    return true;
  }, [issues, intl]);
  return { formats: data?.formats, issues, blockTarget };
}
