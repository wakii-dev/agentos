import { useCallback, useEffect, useState } from "react";
import { useIntl } from "react-intl";
import { Button } from "@/components/ui/button";
import { ConfirmDialog } from "@/components/composite/ConfirmDialog";
import { useBuilderRBAC } from "@/hooks/useBuilderRBAC";
import { serializeDsl } from "@/lib/dsl-serializer";
import { STEP_TYPES, applyDagreLayout } from "@/hooks/useBuilderGraph";
import type { Node, Edge } from "@xyflow/react";
import type { UseMutationResult } from "@tanstack/react-query";

interface Props {
  nodes: Node[];
  edges: Edge[];
  setNodes: (updater: Node[] | ((nds: Node[]) => Node[])) => void;
  setEdges: (updater: Edge[] | ((eds: Edge[]) => Edge[])) => void;
  currentDraftId: string | null;
  templateId: string | undefined;
  dirty: boolean;
  showDiff: boolean;
  setShowDiff: (v: boolean) => void;
  saveDraft: UseMutationResult<unknown, Error, void>;
  validateMutation: UseMutationResult<unknown, Error, void>;
  dryRunMutation: UseMutationResult<unknown, Error, void>;
  publishMutation: UseMutationResult<unknown, Error, void>;
  autoLayout: () => void;
  fitView: () => void;
}

export function BuilderToolbar({
  nodes, edges, setNodes, setEdges,
  currentDraftId, templateId, dirty,
  showDiff, setShowDiff,
  saveDraft, validateMutation, dryRunMutation, publishMutation,
  autoLayout, fitView,
}: Props) {
  const intl = useIntl();
  const { canEdit, canPublish } = useBuilderRBAC();
  const [publishDialogOpen, setPublishDialogOpen] = useState(false);
  // M-P2-18: Navigation guard — useBlocker requires data router (createBrowserRouter),
  // but app uses BrowserRouter. Use beforeunload only until router migration.
  const [leaveDialogOpen, setLeaveDialogOpen] = useState(false);

  // M-P2-18: beforeunload guard
  useEffect(() => {
    if (!dirty) return;
    const handler = (e: BeforeUnloadEvent) => {
      e.preventDefault();
    };
    window.addEventListener("beforeunload", handler);
    return () => window.removeEventListener("beforeunload", handler);
  }, [dirty]);

  const copyFromSample = useCallback(() => {
    const sample: Node[] = STEP_TYPES.map((s, i) => ({
      id: `sample_${i + 1}`,
      type: s.type,
      position: { x: 0, y: 0 },
      data: { label: s.label, stepType: s.type },
    }));
    const sampleEdges: Edge[] = sample
      .slice(0, -1)
      .map((n, i) => ({ id: `e_sample_${i}`, source: n.id, target: sample[i + 1].id }));
    setNodes(applyDagreLayout(sample, sampleEdges));
    setEdges(sampleEdges);
    setTimeout(() => fitView(), 50);
  }, [setNodes, setEdges, fitView]);

  const downloadDsl = useCallback(() => {
    const dsl = serializeDsl(nodes, edges);
    const blob = new Blob([JSON.stringify(dsl, null, 2)], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = `workflow-${templateId ?? "draft"}-${currentDraftId ?? "new"}.json`;
    link.click();
    URL.revokeObjectURL(url);
  }, [nodes, edges, templateId, currentDraftId]);

  return (
    <>
      <div className="flex items-center gap-2 border-b px-4 py-2 flex-wrap">
        <Button size="sm" variant="outline" onClick={() => saveDraft.mutate()} disabled={saveDraft.isPending || !canEdit}>
          {intl.formatMessage({ id: "builder.toolbar.save" })}
        </Button>
        <Button size="sm" variant="outline" onClick={() => validateMutation.mutate()} disabled={validateMutation.isPending}>
          {intl.formatMessage({ id: "builder.toolbar.validate" })}
        </Button>
        {canPublish && (
          <Button size="sm" variant="outline" onClick={() => dryRunMutation.mutate()} disabled={dryRunMutation.isPending}>
            {intl.formatMessage({ id: "builder.toolbar.dryRun" })}
          </Button>
        )}
        <Button size="sm" variant="outline" onClick={autoLayout}>
          {intl.formatMessage({ id: "builder.toolbar.autoLayout" })}
        </Button>
        <Button size="sm" variant="outline" onClick={() => setShowDiff(!showDiff)}>
          {showDiff ? intl.formatMessage({ id: "builder.toolbar.hideDiff" }) : intl.formatMessage({ id: "builder.toolbar.diff" })}
        </Button>
        <Button size="sm" variant="outline" onClick={copyFromSample} disabled={!canEdit}>
          {intl.formatMessage({ id: "builder.toolbar.copyFromSample" })}
        </Button>
        <Button size="sm" variant="outline" onClick={downloadDsl}>
          {intl.formatMessage({ id: "builder.toolbar.downloadDsl" })}
        </Button>
        {canPublish && (
          <Button size="sm" onClick={() => setPublishDialogOpen(true)} disabled={publishMutation.isPending}>
            {intl.formatMessage({ id: "builder.publish.cta", defaultMessage: "Xuất bản" })}
          </Button>
        )}
        {currentDraftId && (
          <span className="ml-auto text-xs text-muted-foreground">ID: {currentDraftId}</span>
        )}
        {dirty && (
          <span className="text-xs text-status-warn ml-2">
            {intl.formatMessage({ id: "builder.toolbar.unsaved", defaultMessage: "Unsaved" })}
          </span>
        )}
      </div>

      {/* D4: Publish ConfirmDialog */}
      <ConfirmDialog
        open={publishDialogOpen}
        onOpenChange={setPublishDialogOpen}
        title={intl.formatMessage({ id: "builder.publish.confirm.title", defaultMessage: "Xuất bản template?" })}
        description={intl.formatMessage({ id: "builder.publish.confirm.body", defaultMessage: "Hành động này áp dụng ngay." })}
        confirmLabel={intl.formatMessage({ id: "builder.publish.confirm.confirm", defaultMessage: "Xuất bản" })}
        cancelLabel={intl.formatMessage({ id: "builder.publish.confirm.cancel", defaultMessage: "Hủy" })}
        onConfirm={() => publishMutation.mutate()}
      />

      {/* M-P2-18: Unsaved changes navigation guard dialog (disabled until router migration) */}
      <ConfirmDialog
        open={leaveDialogOpen}
        onOpenChange={(open) => {
          setLeaveDialogOpen(open);
        }}
        title={intl.formatMessage({ id: "builder.unsaved.title", defaultMessage: "Thay đổi chưa lưu" })}
        description={intl.formatMessage({ id: "builder.unsaved.body", defaultMessage: "Bạn có thay đổi chưa lưu. Rời khỏi trang?" })}
        confirmLabel={intl.formatMessage({ id: "builder.unsaved.confirm", defaultMessage: "Rời đi" })}
        cancelLabel={intl.formatMessage({ id: "builder.unsaved.cancel", defaultMessage: "Ở lại" })}
        variant="destructive"
        onConfirm={() => {
          setLeaveDialogOpen(false);
        }}
      />
    </>
  );
}
