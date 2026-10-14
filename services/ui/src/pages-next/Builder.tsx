import { useState } from "react";
import { useIntl } from "react-intl";
import { ReactFlowProvider } from "@xyflow/react";
import { motion } from 'framer-motion';
import { Plus } from 'lucide-react';
import { Breadcrumb } from "@/components/composite/Breadcrumb";
import { AgentPicker } from "@/components/builder/AgentPicker";
import { BuilderCanvas } from "@/components/builder/BuilderCanvas";
import { BuilderToolbar } from "@/components/builder/BuilderToolbar";
import { CopilotPanel } from "@/components/builder/CopilotPanel";
import { Button } from "@/components/ui/button";
import {
  Sheet,
  SheetContent,
  SheetHeader,
  SheetTitle,
  SheetDescription,
} from "@/components/ui/sheet";
import { useBuilderGraph } from "@/hooks/useBuilderGraph";
import { useBuilderRBAC } from "@/hooks/useBuilderRBAC";
import { useIsMobile } from "@/hooks/use-mobile";
import { fadeInUp } from '@/lib/motion';

function BuilderV2Inner() {
  const intl = useIntl();
  const graph = useBuilderGraph();
  const { canEdit } = useBuilderRBAC();
  const isMobile = useIsMobile();

  const [paletteOpen, setPaletteOpen] = useState(false);
  const [inspectorOpen, setInspectorOpen] = useState(false);

  return (
    <motion.div className="flex flex-col h-[calc(100vh-4rem)] w-full" variants={fadeInUp} initial="hidden" animate="visible">
      {/* Header */}
      <div className="px-4 py-2 flex items-center justify-between border-b border-line-soft">
        <Breadcrumb items={[
          { label: intl.formatMessage({ id: "common.breadcrumb.dashboard" }), to: "/dashboard" },
          { label: intl.formatMessage({ id: "common.breadcrumb.builder" }), to: "/builder" },
          { label: graph.workflowQuery.data?.name ?? graph.templateId ?? "" },
        ]} />
        <div className="flex items-center gap-2">
          {isMobile && (
            <Button
              size="sm"
              variant="outline"
              onClick={() => setPaletteOpen(true)}
              aria-label={intl.formatMessage({ id: "builder.mobile.palette.open", defaultMessage: "Add step" })}
              className="min-w-[44px] min-h-[44px]"
            >
              <Plus className="h-4 w-4" aria-hidden="true" />
            </Button>
          )}
          {!canEdit && (
            <span className="text-xs font-medium px-2 py-0.5 rounded-full bg-paper-2 text-muted-foreground border border-line-soft">
              {intl.formatMessage({ id: "builder.badge.readOnly", defaultMessage: "Read-only" })}
            </span>
          )}
        </div>
      </div>

      {/* Toolbar */}
      <BuilderToolbar
        nodes={graph.nodes}
        edges={graph.edges}
        setNodes={graph.setNodes}
        setEdges={graph.setEdges}
        currentDraftId={graph.currentDraftId}
        templateId={graph.templateId}
        dirty={graph.dirty}
        showDiff={graph.showDiff}
        setShowDiff={graph.setShowDiff}
        saveDraft={graph.saveDraft}
        validateMutation={graph.validateMutation}
        dryRunMutation={graph.dryRunMutation}
        publishMutation={graph.publishMutation}
        autoLayout={graph.autoLayout}
        fitView={graph.fitView}
      />

      {/* 3-panel: palette / canvas / inspector */}
      <div className="flex flex-1 min-h-0">
        {/* Desktop palette sidebar */}
        <aside className="hidden md:flex md:flex-col w-56 shrink-0 overflow-y-auto border-r">
          <div className="p-3 border-b border-line-soft">
            <CopilotPanel
              templateId={graph.templateId}
              setNodes={graph.setNodes}
              setEdges={graph.setEdges}
              onAfterApply={graph.autoLayout}
              canEdit={canEdit}
            />
          </div>
          <AgentPicker agents={graph.agentsQuery.data} />
        </aside>

        <BuilderCanvas
          graph={graph}
          onNodeTapMobile={isMobile ? () => setInspectorOpen(true) : undefined}
          hideInspector={isMobile}
        />
      </div>

      {/* Mobile: palette bottom sheet */}
      {isMobile && (
        <>
          <Sheet open={paletteOpen} onOpenChange={setPaletteOpen}>
            <SheetContent side="bottom" className="max-h-[80vh] overflow-y-auto">
              <SheetHeader>
                <SheetTitle>
                  {intl.formatMessage({ id: "builder.mobile.palette.title", defaultMessage: "Agent palette" })}
                </SheetTitle>
                <SheetDescription className="sr-only">
                  {intl.formatMessage({ id: "builder.mobile.palette.title", defaultMessage: "Agent palette" })}
                </SheetDescription>
              </SheetHeader>
              <div className="mt-4">
                <CopilotPanel
                  templateId={graph.templateId}
                  setNodes={graph.setNodes}
                  setEdges={graph.setEdges}
                  onAfterApply={graph.autoLayout}
                  canEdit={canEdit}
                />
                <AgentPicker agents={graph.agentsQuery.data} />
              </div>
            </SheetContent>
          </Sheet>

          <Sheet open={inspectorOpen} onOpenChange={setInspectorOpen}>
            <SheetContent side="bottom" className="max-h-[80vh] overflow-y-auto">
              <SheetHeader>
                <SheetTitle>
                  {intl.formatMessage({ id: "builder.mobile.inspector.title", defaultMessage: "Step properties" })}
                </SheetTitle>
                <SheetDescription className="sr-only">
                  {intl.formatMessage({ id: "builder.mobile.inspector.title", defaultMessage: "Step properties" })}
                </SheetDescription>
              </SheetHeader>
              <div className="mt-4">
                <BuilderCanvas.InspectorContent graph={graph} />
              </div>
            </SheetContent>
          </Sheet>
        </>
      )}
    </motion.div>
  );
}

export default function BuilderV2() {
  return (
    <ReactFlowProvider>
      <BuilderV2Inner />
    </ReactFlowProvider>
  );
}
