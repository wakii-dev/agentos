import { useState } from 'react';
import { FormattedMessage, useIntl } from 'react-intl';
import { useMutation } from '@tanstack/react-query';
import { Sparkles, Send, Loader2, AlertCircle, Info } from 'lucide-react';
import { toast } from 'sonner';
import type { Node, Edge } from '@xyflow/react';
import { api } from '@/lib/api';
import { Button } from '@/components/ui/button';

interface Props {
  templateId: string | undefined;
  setNodes: (updater: (current: Node[]) => Node[]) => void;
  setEdges: (updater: (current: Edge[]) => Edge[]) => void;
  onAfterApply?: () => void;
  canEdit: boolean;
}

export function CopilotPanel({ templateId, setNodes, setEdges, onAfterApply, canEdit }: Props) {
  const intl = useIntl();
  const [description, setDescription] = useState('');
  const [lastResult, setLastResult] = useState<{ valid: boolean; errors: string[]; explanation: string; nodeCount: number; mock: boolean } | null>(null);

  const draftMutation = useMutation({
    mutationFn: () => api.aiDraftWorkflow({ description, template_id: templateId, metadata: { dataset_kind: 'synthetic' } }),
    onSuccess: (res) => {
      const aiNodes = (res.graph_dsl.nodes as Node[]).map((n) => ({
        ...n,
        data: { ...(n.data || {}), _ai_generated: true },
      }));
      const aiEdges = res.graph_dsl.edges as Edge[];
      setNodes(() => aiNodes);
      setEdges(() => aiEdges);
      setLastResult({ valid: res.validation.valid, errors: res.validation.errors, explanation: res.explanation, nodeCount: aiNodes.length, mock: res.mock === true });
      if (res.validation.valid) {
        toast.success(intl.formatMessage({ id: 'builder.copilot.toast.applied' }, { count: aiNodes.length }));
      } else {
        toast.error(intl.formatMessage({ id: 'builder.copilot.toast.invalid' }, { errors: res.validation.errors.join('; ') }));
      }
      onAfterApply?.();
    },
    onError: (e: Error) => {
      const msg = e.message.includes('503') ? intl.formatMessage({ id: 'builder.copilot.toast.unavailable' }) : e.message;
      toast.error(intl.formatMessage({ id: 'builder.copilot.toast.failed' }, { error: msg }));
    },
  });

  if (!canEdit) return null;

  return (
    <div className="flex flex-col gap-3 rounded-lg border border-line-soft bg-surface-2 p-4" data-testid="copilot-panel">
      <div className="flex items-center gap-2">
        <Sparkles className="h-4 w-4 text-accent" aria-hidden="true" />
        <span className="text-[13px] font-semibold text-ink">
          <FormattedMessage id="builder.copilot.title" defaultMessage="AI Copilot — gợi ý workflow" />
        </span>
      </div>
      <p className="text-[13px] leading-[1.5] text-muted-foreground">
        <FormattedMessage id="builder.copilot.helper" defaultMessage="Mô tả workflow tiếng Việt. AI đề xuất — bạn kiểm tra và chỉnh trước khi save." />
      </p>
      <textarea
        id="copilot-description"
        className="w-full rounded border border-line-soft bg-paper px-3 py-2 text-sm text-ink placeholder:text-muted-foreground focus:outline-none focus:ring-1 focus:ring-accent"
        value={description}
        onChange={(e) => setDescription(e.target.value)}
        placeholder={intl.formatMessage({ id: 'builder.copilot.placeholder', defaultMessage: 'Ví dụ: Đối soát thuế giữa BI và CQT, tạo báo cáo lệch, gửi approval nếu có bất thường.' })}
        rows={3}
        aria-label={intl.formatMessage({ id: 'builder.copilot.input.aria', defaultMessage: 'Mô tả workflow' })}
        disabled={draftMutation.isPending}
      />
      <Button
        size="sm"
        onClick={() => draftMutation.mutate()}
        disabled={!description.trim() || draftMutation.isPending}
      >
        {draftMutation.isPending ? (
          <><Loader2 className="h-3.5 w-3.5 mr-1.5 animate-spin" aria-hidden="true" /> <FormattedMessage id="builder.copilot.generating" defaultMessage="Đang sinh draft..." /></>
        ) : (
          <><Send className="h-3.5 w-3.5 mr-1.5" aria-hidden="true" /> <FormattedMessage id="builder.copilot.generate" defaultMessage="Sinh draft" /></>
        )}
      </Button>
      {/* F-10 / T-3.4: when the backend ran the deterministic mock assembler
          (no LLM key), say so plainly so a mock draft is never mistaken for a
          real AI answer. */}
      {lastResult?.mock && (
        <div
          data-testid="copilot-mock-banner"
          role="status"
          className="flex items-start gap-1.5 rounded border border-status-warn-border bg-status-warn-bg p-2 text-[13px] text-status-warn-text"
        >
          <Info className="h-3.5 w-3.5 mt-0.5 shrink-0" aria-hidden="true" />
          <FormattedMessage
            id="builder.copilot.mock_banner"
            defaultMessage="Trả lời tự động (chưa cấu hình AI). Bản nháp dưới đây là mẫu mặc định, không phải do AI sinh."
          />
        </div>
      )}
      {lastResult && (
        <div className={`rounded border p-2 text-[13px] ${lastResult.valid ? 'border-status-ok-fg bg-status-ok-bg text-status-ok-fg' : 'border-status-err-fg bg-status-err-bg text-status-err-fg'}`}>
          {!lastResult.valid && <AlertCircle className="h-3.5 w-3.5 inline mr-1" aria-hidden="true" />}
          <p className="font-medium">{lastResult.explanation}</p>
          {lastResult.errors.length > 0 && (
            <ul className="mt-1 list-disc pl-4">
              {lastResult.errors.map((err, i) => <li key={i}>{err}</li>)}
            </ul>
          )}
        </div>
      )}
    </div>
  );
}
