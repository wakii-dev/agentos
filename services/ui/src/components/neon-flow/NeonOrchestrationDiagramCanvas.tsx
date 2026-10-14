import {
  ReactFlow,
  Background,
  BackgroundVariant,
  Controls,
  MiniMap,
  Panel,
  type NodeTypes,
  type EdgeTypes,
} from '@xyflow/react';
import { useIntl } from 'react-intl';
import { AlertTriangle, X } from 'lucide-react';
import { NeonStepNode } from './NeonStepNode';
import { NeonFlowEdge } from './NeonFlowEdge';
import { archetypeColorVar, archetypeGroupLabel } from './statusVisual';
import { useNeonOrchestrationDiagram } from './useNeonOrchestrationDiagram';
import type { NeonOrchestrationDiagramProps } from './NeonOrchestrationDiagramModel';

const nodeTypes: NodeTypes = {
  neonStep: NeonStepNode as unknown as NodeTypes[string],
};
const edgeTypes: EdgeTypes = {
  neonFlow: NeonFlowEdge as unknown as EdgeTypes[string],
};

export function NeonOrchestrationDiagramCanvas(props: NeonOrchestrationDiagramProps) {
  const intl = useIntl();
  const {
    containerRef, nodes, edges, editable, forceMountAll,
    graphInvalidErrors, setGraphInvalidErrors, addMenuOpen, setAddMenuOpen,
    addNodeArchetypes, legendArchetypes, needsSpecCount, isFullscreen,
    isVirtualized, lite, onNodesChange, onEdgesChangeRaw, onNodeDragStop,
    onConnect, isValidConnection, onDelete, onNodeClickInternal, addNode,
    toggleFullscreen, onExport,
  } = useNeonOrchestrationDiagram(props);
  return (
    <div
      ref={containerRef}
      className={`neon-flow${lite ? ' nf-lite' : ''}`}
      data-testid="neon-orchestration"
    >
      <ReactFlow
        nodes={nodes}
        edges={edges}
        nodeTypes={nodeTypes}
        edgeTypes={edgeTypes}
        fitView
        fitViewOptions={{ padding: 0.15 }}
        nodesDraggable={editable}
        nodesConnectable={editable}
        elementsSelectable
        deleteKeyCode={editable ? ['Backspace', 'Delete'] : null}
        onlyRenderVisibleElements={isVirtualized && !forceMountAll}
        proOptions={{ hideAttribution: true }}
        onNodesChange={onNodesChange}
        onEdgesChange={onEdgesChangeRaw}
        onNodeDragStop={onNodeDragStop}
        onConnect={onConnect}
        isValidConnection={isValidConnection}
        onDelete={onDelete}
        onNodeClick={onNodeClickInternal}
      >
        <Background variant={BackgroundVariant.Dots} gap={20} size={1} />
        <MiniMap
          pannable
          zoomable
          position="bottom-left"
          bgColor="var(--paper-2)"
          nodeColor={(n) =>
            archetypeColorVar((n.data as { archetype?: string })?.archetype ?? '') ||
            'var(--status-neutral)'
          }
        />
        <Controls showInteractive={false} position="bottom-right" />

        {/* Toolbar: add-node (editor only) + export + fullscreen. */}
        <Panel position="top-left" className="neon-toolbar">
          {editable && addNodeArchetypes && addNodeArchetypes.length > 0 && (
            <div className="neon-addnode" style={{ position: 'relative', display: 'inline-block' }}>
              <button
                type="button"
                className="neon-toolbar__btn"
                data-testid="neon-add-node"
                aria-haspopup="menu"
                aria-expanded={addMenuOpen}
                onClick={() => setAddMenuOpen((v) => !v)}
              >
                {intl.formatMessage({ id: 'orchestration.addNode', defaultMessage: '+ Thêm bước' })}
              </button>
              {addMenuOpen && (
                <ul
                  role="menu"
                  data-testid="neon-add-node-menu"
                  className="neon-addnode__menu"
                  style={{
                    position: 'absolute', top: '100%', left: 0, zIndex: 20, marginTop: 4,
                    background: 'var(--paper)', border: '1px solid var(--line-soft)', borderRadius: 8,
                    padding: 4, minWidth: 160, maxHeight: 240, overflow: 'auto',
                  }}
                >
                  {addNodeArchetypes.map((a) => (
                    <li key={a} role="none">
                      <button
                        type="button"
                        role="menuitem"
                        data-testid={`neon-add-node-${a}`}
                        className="neon-toolbar__btn"
                        style={{ display: 'block', width: '100%', textAlign: 'left' }}
                        onClick={() => addNode(a)}
                      >
                        {archetypeGroupLabel(a, intl)}
                      </button>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          )}
          <button
            type="button"
            className="neon-toolbar__btn"
            onClick={() => void onExport('png')}
            aria-label={intl.formatMessage({ id: 'orchestration.export.png', defaultMessage: 'Export PNG' })}
          >
            PNG
          </button>
          <button
            type="button"
            className="neon-toolbar__btn"
            onClick={() => void onExport('svg')}
            aria-label={intl.formatMessage({ id: 'orchestration.export.svg', defaultMessage: 'Export SVG' })}
          >
            SVG
          </button>
          <button
            type="button"
            className="neon-toolbar__btn"
            onClick={toggleFullscreen}
            aria-pressed={isFullscreen}
            aria-label={
              isFullscreen
                ? intl.formatMessage({ id: 'orchestration.fullscreen.exit', defaultMessage: 'Exit fullscreen' })
                : intl.formatMessage({ id: 'orchestration.fullscreen.enter', defaultMessage: 'Fullscreen' })
            }
          >
            {isFullscreen
              ? intl.formatMessage({ id: 'orchestration.fullscreen.exit', defaultMessage: 'Exit fullscreen' })
              : intl.formatMessage({ id: 'orchestration.fullscreen.enter', defaultMessage: 'Fullscreen' })}
          </button>
        </Panel>

        {/* Archetype legend. */}
        {legendArchetypes.length > 0 && (
          <Panel position="top-right" className="neon-legend" data-testid="neon-legend">
            <span className="neon-legend__title">
              {intl.formatMessage({ id: 'orchestration.legend.title', defaultMessage: 'Legend' })}
            </span>
            <ul className="neon-legend__list">
              {legendArchetypes.map((a) => (
                <li key={a} className="neon-legend__item" data-archetype={a}>
                  <span
                    className="neon-legend__swatch"
                    style={{ background: archetypeColorVar(a) }}
                    aria-hidden="true"
                  />
                  <span className="neon-legend__label">{archetypeGroupLabel(a, intl)}</span>
                </li>
              ))}
            </ul>
          </Panel>
        )}

        {/* needs-spec warning: an editor-added node has no executable spec yet →
            surface it so activation cannot silently no-op (spec-gap handling). */}
        {needsSpecCount > 0 && (
          <Panel position="bottom-center" className="neon-needs-spec" data-testid="neon-needs-spec-warning">
            <div role="status" className="neon-needs-spec__content">
              <AlertTriangle size={14} aria-hidden="true" />
              <span>
                {intl.formatMessage(
                  { id: 'orchestration.needsSpec.warning', defaultMessage: '{count} bước mới chưa có đặc tả — hãy huấn luyện trước khi kích hoạt.' },
                  { count: needsSpecCount },
                )}
              </span>
            </div>
          </Panel>
        )}

        {/* 422 GRAPH_INVALID inline error (mirror DirectivePanel). */}
        {graphInvalidErrors !== null && (
          <Panel position="top-center" className="neon-graph-invalid">
            <div
              role="alert"
              data-testid="neon-graph-invalid"
              className="neon-graph-invalid__content"
            >
              <div className="neon-graph-invalid__header">
                <AlertTriangle size={14} aria-hidden="true" />
                {intl.formatMessage({ id: 'team_creation.directive.graph_invalid_title', defaultMessage: 'Thay đổi không hợp lệ' })}
                <button
                  type="button"
                  aria-label={intl.formatMessage({ id: 'directive_panel.discard', defaultMessage: 'Bỏ qua' })}
                  data-testid="neon-graph-invalid-dismiss"
                  onClick={() => setGraphInvalidErrors(null)}
                  className="neon-graph-invalid__dismiss"
                >
                  <X size={14} aria-hidden="true" />
                </button>
              </div>
              {graphInvalidErrors.length > 0 && (
                <ul className="neon-graph-invalid__list">
                  {graphInvalidErrors.map((err, i) => <li key={i}>{err}</li>)}
                </ul>
              )}
            </div>
          </Panel>
        )}
      </ReactFlow>
    </div>
  );
}
