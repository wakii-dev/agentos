// Coverage for the builder canvas toolbar (src/components/builder/BuilderToolbar.tsx).
// Exercises every handler: the mutation triggers (save/validate/dry-run/publish),
// the layout/fit callbacks, the diff toggle, copyFromSample (which seeds the graph
// from STEP_TYPES + lays it out), downloadDsl (Blob → anchor click), the dirty
// beforeunload guard, the publish ConfirmDialog, and the canEdit/canPublish RBAC
// gating. The api module is mocked so useBuilderRBAC reads a deterministic user.
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { render, screen, fireEvent, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { IntlProvider } from 'react-intl';
import enMessages from '@/i18n/en.json';
import type { Node, Edge } from '@xyflow/react';

// useBuilderRBAC reads api.user().roles — return a platform.admin so every
// canEdit/canPublish-gated control renders. Individual tests can override.
let mockRoles: string[] = ['platform.admin'];
vi.mock('@/lib/api', () => ({
  api: {
    user: () => ({ name: 'tester', roles: mockRoles }),
    isAuthed: () => true,
  },
}));

import { BuilderToolbar } from '@/components/builder/BuilderToolbar';

function wrapper({ children }: { children: React.ReactNode }) {
  return (
    <IntlProvider locale="en" messages={enMessages as Record<string, string>}>
      {children}
    </IntlProvider>
  );
}

// A minimal fake mutation matching the bits the toolbar touches.
function fakeMutation() {
  return { mutate: vi.fn(), isPending: false } as unknown as Parameters<typeof BuilderToolbar>[0]['saveDraft'];
}

const NODES: Node[] = [
  { id: 'n1', type: 'transform', position: { x: 0, y: 0 }, data: { label: 'A', stepType: 'transform' } },
  { id: 'n2', type: 'rules', position: { x: 0, y: 100 }, data: { label: 'B', stepType: 'rules' } },
];
const EDGES: Edge[] = [{ id: 'e1', source: 'n1', target: 'n2' }];

function makeProps(over: Partial<Parameters<typeof BuilderToolbar>[0]> = {}) {
  return {
    nodes: NODES,
    edges: EDGES,
    setNodes: vi.fn(),
    setEdges: vi.fn(),
    currentDraftId: 'draft-7',
    templateId: 'tmpl-3',
    dirty: false,
    showDiff: false,
    setShowDiff: vi.fn(),
    saveDraft: fakeMutation(),
    validateMutation: fakeMutation(),
    dryRunMutation: fakeMutation(),
    publishMutation: fakeMutation(),
    autoLayout: vi.fn(),
    fitView: vi.fn(),
    ...over,
  } as Parameters<typeof BuilderToolbar>[0];
}

describe('BuilderToolbar', () => {
  beforeEach(() => {
    mockRoles = ['platform.admin'];
    vi.restoreAllMocks();
  });
  afterEach(() => {
    vi.useRealTimers();
  });

  it('fires save / validate / dry-run / auto-layout mutations from their buttons', async () => {
    const user = userEvent.setup();
    const props = makeProps();
    render(<BuilderToolbar {...props} />, { wrapper });

    await user.click(screen.getByText('Save Draft'));
    expect(props.saveDraft.mutate).toHaveBeenCalledTimes(1);

    await user.click(screen.getByText('Validate'));
    expect(props.validateMutation.mutate).toHaveBeenCalledTimes(1);

    // dry-run only renders for canPublish (admin) — click it.
    await user.click(screen.getByText('Dry-run'));
    expect(props.dryRunMutation.mutate).toHaveBeenCalledTimes(1);

    await user.click(screen.getByText('Auto Layout'));
    expect(props.autoLayout).toHaveBeenCalledTimes(1);
  });

  it('toggles the diff view (label flips Diff ↔ Hide Diff)', async () => {
    const user = userEvent.setup();
    const setShowDiff = vi.fn();
    const { rerender } = render(<BuilderToolbar {...makeProps({ showDiff: false, setShowDiff })} />, { wrapper });

    // showDiff=false → the button reads "Diff" and toggles to true.
    await user.click(screen.getByText('Diff'));
    expect(setShowDiff).toHaveBeenCalledWith(true);

    // showDiff=true → the button reads "Hide Diff" and toggles back to false.
    rerender(<BuilderToolbar {...makeProps({ showDiff: true, setShowDiff })} />);
    await user.click(screen.getByText('Hide Diff'));
    expect(setShowDiff).toHaveBeenCalledWith(false);
  });

  it('copyFromSample seeds nodes from STEP_TYPES and lays them out, then fits the view', async () => {
    vi.useFakeTimers();
    const setNodes = vi.fn();
    const setEdges = vi.fn();
    const fitView = vi.fn();
    const props = makeProps({ setNodes, setEdges, fitView });
    render(<BuilderToolbar {...props} />, { wrapper });

    // fireEvent (sync) so it works with fake timers.
    fireEvent.click(screen.getByText('Copy from Sample'));

    // A laid-out node array was pushed (applyDagreLayout returns positioned nodes).
    expect(setNodes).toHaveBeenCalledTimes(1);
    const seeded = setNodes.mock.calls[0][0] as Node[];
    expect(seeded.length).toBeGreaterThan(1);
    expect(seeded[0].id).toBe('sample_1');

    // The sample edges chain each node to the next (length = nodes - 1).
    expect(setEdges).toHaveBeenCalledTimes(1);
    const seededEdges = setEdges.mock.calls[0][0] as Edge[];
    expect(seededEdges).toHaveLength(seeded.length - 1);
    expect(seededEdges[0].source).toBe('sample_1');
    expect(seededEdges[0].target).toBe('sample_2');

    // fitView is scheduled after a 50ms timeout.
    expect(fitView).not.toHaveBeenCalled();
    vi.advanceTimersByTime(60);
    expect(fitView).toHaveBeenCalledTimes(1);
  });

  it('downloadDsl serializes the graph to a JSON blob and clicks a named anchor', async () => {
    const user = userEvent.setup();
    const createObjectURL = vi.fn(() => 'blob:fake');
    const revokeObjectURL = vi.fn();
    vi.stubGlobal('URL', { createObjectURL, revokeObjectURL } as unknown as typeof URL);
    const clickSpy = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {});

    render(<BuilderToolbar {...makeProps()} />, { wrapper });
    await user.click(screen.getByText('Download JSON DSL'));

    // A blob URL was created from the serialized DSL, the anchor clicked, URL revoked.
    expect(createObjectURL).toHaveBeenCalledTimes(1);
    const blobArg = (createObjectURL.mock.calls[0] as unknown as [Blob])[0];
    expect(blobArg).toBeInstanceOf(Blob);
    expect(blobArg.type).toBe('application/json');
    expect(clickSpy).toHaveBeenCalledTimes(1);
    expect(revokeObjectURL).toHaveBeenCalledWith('blob:fake');

    vi.unstubAllGlobals();
  });

  it('opens the publish ConfirmDialog and confirming fires the publish mutation', async () => {
    const user = userEvent.setup();
    const props = makeProps();
    render(<BuilderToolbar {...props} />, { wrapper });

    // The primary publish button opens the dialog (mutation not yet fired).
    // Both the toolbar CTA and the dialog's confirm render as "Publish" in EN.
    await user.click(screen.getByText('Publish'));
    expect(props.publishMutation.mutate).not.toHaveBeenCalled();

    // Confirm inside the dialog → the mutation fires.
    const dialog = await screen.findByRole('dialog');
    const confirm = within(dialog).getByText('Publish');
    await user.click(confirm);
    expect(props.publishMutation.mutate).toHaveBeenCalledTimes(1);
  });

  it('hides publish + dry-run for a user without canPublish', () => {
    mockRoles = ['builder.finance']; // can edit finance but not publish
    render(<BuilderToolbar {...makeProps()} />, { wrapper });
    expect(screen.queryByText('Dry-run')).not.toBeInTheDocument();
    expect(screen.queryByText('Publish')).not.toBeInTheDocument();
    // Validate is always shown.
    expect(screen.getByText('Validate')).toBeInTheDocument();
  });

  it('disables save + copyFromSample when the user cannot edit', () => {
    mockRoles = ['workflow.publish']; // can publish but not edit (no dept/admin)
    render(<BuilderToolbar {...makeProps()} />, { wrapper });
    expect(screen.getByText('Save Draft').closest('button')).toBeDisabled();
    expect(screen.getByText('Copy from Sample').closest('button')).toBeDisabled();
  });

  it('shows the draft id and an Unsaved badge only when dirty', () => {
    const { rerender } = render(<BuilderToolbar {...makeProps({ dirty: false })} />, { wrapper });
    expect(screen.getByText(/ID: draft-7/)).toBeInTheDocument();
    expect(screen.queryByText('Unsaved')).not.toBeInTheDocument();

    rerender(<BuilderToolbar {...makeProps({ dirty: true })} />);
    expect(screen.getByText('Unsaved')).toBeInTheDocument();
  });

  it('registers a beforeunload guard while dirty and removes it when clean', () => {
    const addSpy = vi.spyOn(window, 'addEventListener');
    const removeSpy = vi.spyOn(window, 'removeEventListener');

    const { rerender, unmount } = render(<BuilderToolbar {...makeProps({ dirty: true })} />, { wrapper });
    expect(addSpy).toHaveBeenCalledWith('beforeunload', expect.any(Function));

    // The handler calls preventDefault on the unload event (the guard body).
    const handler = addSpy.mock.calls.find((c) => c[0] === 'beforeunload')![1] as EventListener;
    const evt = new Event('beforeunload');
    const prevent = vi.spyOn(evt, 'preventDefault');
    handler(evt);
    expect(prevent).toHaveBeenCalled();

    // Going clean tears the listener down (effect cleanup).
    rerender(<BuilderToolbar {...makeProps({ dirty: false })} />);
    expect(removeSpy).toHaveBeenCalledWith('beforeunload', expect.any(Function));
    unmount();
  });
});
