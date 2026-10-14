import { useState } from 'react';
import { useIntl } from 'react-intl';
import { Sparkles, LayoutGrid } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { AgentWorkDAG } from './AgentWorkDAG';
import { NeonAgentWorkDAG } from '@/components/neon-flow';
import type { AgentWorkResponse, AgentWorkNode } from '@/types/agent-work';

type View = 'neon' | 'classic';
const STORAGE_KEY = 'agentops.dagView';

interface Props {
  data: AgentWorkResponse;
  onSelectAgent: (taskId: string, node: AgentWorkNode) => void;
  selectedTaskId?: string | null;
}

function readPref(): View {
  try {
    return localStorage.getItem(STORAGE_KEY) === 'classic' ? 'classic' : 'neon';
  } catch {
    return 'neon';
  }
}

/**
 * Bọc DAG runtime với toggle Neon / Cổ điển (nhớ lựa chọn vào localStorage).
 * Mặc định Neon; bản cổ điển giữ nguyên để không phá visual-snapshot cũ.
 */
export function AgentWorkDAGView(props: Props) {
  const intl = useIntl();
  const [view, setView] = useState<View>(readPref);

  const choose = (v: View) => {
    setView(v);
    try {
      localStorage.setItem(STORAGE_KEY, v);
    } catch {
      /* ignore persistence failure */
    }
  };

  return (
    <div className="space-y-2">
      <div
        className="flex justify-end gap-1"
        role="group"
        aria-label={intl.formatMessage({ id: 'run.dag.view.label', defaultMessage: 'Kiểu hiển thị sơ đồ' })}
      >
        <Button
          size="sm"
          variant={view === 'neon' ? 'secondary' : 'ghost'}
          onClick={() => choose('neon')}
          aria-pressed={view === 'neon'}
        >
          <Sparkles size={14} aria-hidden="true" />
          {intl.formatMessage({ id: 'run.dag.view.neon', defaultMessage: 'Neon' })}
        </Button>
        <Button
          size="sm"
          variant={view === 'classic' ? 'secondary' : 'ghost'}
          onClick={() => choose('classic')}
          aria-pressed={view === 'classic'}
        >
          <LayoutGrid size={14} aria-hidden="true" />
          {intl.formatMessage({ id: 'run.dag.view.classic', defaultMessage: 'Cổ điển' })}
        </Button>
      </div>
      {view === 'neon' ? <NeonAgentWorkDAG {...props} /> : <AgentWorkDAG {...props} />}
    </div>
  );
}
