import { ReactFlowProvider } from '@xyflow/react';
import '@xyflow/react/dist/style.css';
import { NeonOrchestrationDiagramCanvas } from './NeonOrchestrationDiagramCanvas';
import type { NeonOrchestrationDiagramProps } from './NeonOrchestrationDiagramModel';
import './neon-flow.css';

export type {
  NeonOrchestrationAgent,
  OrchestrationGraphNode,
} from './NeonOrchestrationDiagramModel';

export function NeonOrchestrationDiagram(props: NeonOrchestrationDiagramProps) {
  return (
    <ReactFlowProvider>
      <NeonOrchestrationDiagramCanvas {...props} />
    </ReactFlowProvider>
  );
}
