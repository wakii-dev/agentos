import { Globe, Settings as SettingsIcon, Wrench, Brain, Shield, Plug, User, Circle } from 'lucide-react';
import type { ReactElement } from 'react';

/**
 * Map `AgentKind` enum (string value from BE) → lucide icon.
 * Caller controls colour via className — kind alone does not imply tone.
 */
export function agentKindIcon(kind: string | undefined | null, className = 'h-4 w-4'): ReactElement {
  const k = (kind ?? '').toLowerCase();
  switch (k) {
    case 'automation_browser':
      return <Globe className={className} aria-hidden="true" />;
    case 'workflow_runtime':
      return <SettingsIcon className={className} aria-hidden="true" />;
    case 'data_transform':
      return <Wrench className={className} aria-hidden="true" />;
    case 'ai_reasoning':
      return <Brain className={className} aria-hidden="true" />;
    case 'governance_policy':
      return <Shield className={className} aria-hidden="true" />;
    case 'api_service':
      return <Plug className={className} aria-hidden="true" />;
    case 'human':
      return <User className={className} aria-hidden="true" />;
    default:
      return <Circle className={className} aria-hidden="true" />;
  }
}
