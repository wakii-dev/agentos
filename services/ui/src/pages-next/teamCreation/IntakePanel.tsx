// Structured-intake host. State transitions and API callbacks live in the adjacent
// owner-specific controller; rendering is split into controlled presentation modules.
// DraftState remains the only durable writer through the callback props below.
import { IntakePanelView } from './IntakePanelView';
import {
  useIntakePanelController,
  type IntakePanelProps,
} from './useIntakePanelController';

// Preserve the existing public helper imports used by characterization tests/consumers.
export { confidenceLevel, overallConfidence } from './IntakePanelHelpers';

export function IntakePanel(props: IntakePanelProps) {
  const controller = useIntakePanelController(props);
  return <IntakePanelView {...controller} />;
}
