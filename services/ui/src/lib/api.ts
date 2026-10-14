// AUTO-SPLIT from lib/api.ts (behavior-preserving; see lib/api.ts barrel).
// Public surface is UNCHANGED: `import { api } from '@/lib/api'` + every `api.<method>()`
// and every named type/const export below keep working. This file now COMPOSES the
// single `api` object from domain modules under ./api/* and re-exports all types.
export { ApiError, extractGraphInvalid, type GraphInvalidBody } from '@/lib/api-errors';
export type { PageParams } from './api/_client';
export { TeamStatus, AnalyzeStatus, TeamInputType } from './api/teams';
export type { GraphPosition, GraphOperation, GraphFullNode, GraphFullEdge, GraphOperationResult } from './api/teams';
export type { LiveCapabilityParam, LiveCapability, ReusableAgent, ReportFormatCapability } from './api/teamsAgents';
export type {
  IntakeMappedEntry, IntakeUnmappedEntry, IntakeReadinessIssueDetail, IntakeReadinessIssue,
  TeamContractValidation, IntakeReadiness, IntakeMapped, IntakeTransform, Unresolved,
  AgentInputColumnItem, IntakeBody, IntakeCapabilityRequest, IntakeResponse, IntakeConfirmBody,
  IntakeConfirmResponse, SampleColumnsResponse, SlotData, SourceSample, JoinCandidate, InferJoinResponse,
  IntakeDryRunOpResult, IntakeDryRunFrame, IntakeDryRunAgent, IntakeGoldenValueDiff,
  IntakeGoldenDiff, IntakeDryRunPreview, IntakeDryRunResult, IntakeSpecRestore,
} from './api/intakeTypes';

import { authApi } from './api/auth';
import { workflowsApi } from './api/workflows';
import { runsApi } from './api/runs';
import { adminApi } from './api/admin';
import { agentsApi } from './api/agents';
import { aiApi } from './api/ai';
import { teamsApi } from './api/teams';
import { teamsAgentsApi } from './api/teamsAgents';
import { intakeApi } from './api/intake';
import { recordingApi } from './api/recording';
import { sessionsApi } from './api/sessions';
import { metricsApi } from './api/metrics';
import { datasetsApi } from './api/datasets';
export type {
  DatasetCatalogItem, DatasetCatalogResponse, DatasetSampleValidationRequest,
  DatasetSampleValidationIssue, DatasetSampleValidationResponse,
} from './api/datasets';

export const api = {
  ...authApi,
  ...workflowsApi,
  ...runsApi,
  ...adminApi,
  ...agentsApi,
  ...aiApi,
  ...teamsApi,
  ...teamsAgentsApi,
  ...intakeApi,
  ...recordingApi,
  ...sessionsApi,
  ...metricsApi,
  ...datasetsApi,
};
