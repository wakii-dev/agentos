import type { ComponentProps } from 'react';
import { OpChainEditorCore } from './OpChainEditorCore';

// Pure forwarding view: the shared OpChainEditorCore remains the only edit surface.
export function IntakeOpChainContainerView(
  props: ComponentProps<typeof OpChainEditorCore>,
) {
  return <OpChainEditorCore {...props} />;
}
