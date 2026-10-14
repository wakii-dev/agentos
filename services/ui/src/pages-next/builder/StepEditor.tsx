import { useState, useCallback } from 'react';
import { useNavigate, useParams, useSearchParams } from 'react-router-dom';
import { FormattedMessage, useIntl } from 'react-intl';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { DndContext, closestCenter, KeyboardSensor, PointerSensor, useSensor, useSensors, type DragEndEvent } from '@dnd-kit/core';
import { SortableContext, sortableKeyboardCoordinates, verticalListSortingStrategy, useSortable, arrayMove } from '@dnd-kit/sortable';
import { CSS } from '@dnd-kit/utilities';
import { GripVertical, Trash2, Save, X } from 'lucide-react';
import { toast } from 'sonner';
import { Button } from '@/components/ui/button';
import { api } from '@/lib/api';
import { slugifyVi } from '@/lib/slug';
import type { Recording, RecordingStep } from '@/types/api';

interface EditableStep extends RecordingStep {
  _id: string;
  tags?: string[];
  // The literal date captured at record time, preserved so a date_field bound
  // to a runtime param can be switched back to "fixed date".
  _literal?: string;
}

// A date_field step's value is either a literal date or a {{runtime.<param>}}
// placeholder. Extract the bound param name ('' = literal / fixed date).
function dateParamOf(value: string | null | undefined): string {
  const m = (value || '').match(/^\{\{runtime\.([a-zA-Z0-9_]+)\}\}$/);
  return m ? m[1] : '';
}

function SortableStepRow({
  step,
  onDelete,
  onSelectorChange,
  onDynamicToggle,
  onDateBind,
  isBoundary,
  intl,
}: {
  step: EditableStep;
  onDelete: () => void;
  onSelectorChange: (value: string) => void;
  onDynamicToggle: () => void;
  onDateBind: (param: string) => void;
  isBoundary: boolean;
  intl: ReturnType<typeof useIntl>;
}) {
  const { attributes, listeners, setNodeRef, transform, transition } = useSortable({ id: step._id });
  const style = { transform: CSS.Transform.toString(transform), transition };
  const [editing, setEditing] = useState(false);
  const [selectorVal, setSelectorVal] = useState(step.selectors[0]?.value || '');

  if (step.action === '__login_phase_end') {
    return (
      <li ref={setNodeRef} style={style} {...attributes} className="flex items-center gap-2 px-4 py-2 bg-status-warn-bg border-y border-line-soft">
        <span {...listeners} className="cursor-grab"><GripVertical className="h-4 w-4 text-muted-foreground" /></span>
        <span className="text-xs font-medium text-status-warn-ink">
          <FormattedMessage id="step_editor.login_boundary" defaultMessage="── Kết thúc pha đăng nhập ──" />
        </span>
      </li>
    );
  }

  return (
    <li ref={setNodeRef} style={style} {...attributes} className={`flex items-center gap-2 px-4 py-3 ${isBoundary ? 'border-b-2 border-status-warn-ink' : ''}`}>
      <span {...listeners} className="cursor-grab" aria-label={intl.formatMessage({ id: 'step_editor.drag_handle', defaultMessage: 'Kéo để sắp xếp' })}>
        <GripVertical className="h-4 w-4 text-muted-foreground" />
      </span>
      <span className="font-mono text-xs text-muted-foreground w-6">{step.seq}</span>
      <span className="text-xs font-medium text-ink px-1.5 py-0.5 rounded bg-surface-raised">{step.action}</span>
      {(step as unknown as { page_index?: number }).page_index != null && (step as unknown as { page_index?: number }).page_index! > 0 && (
        <span className="text-xs font-mono px-1 py-0.5 rounded bg-status-info-bg text-status-info-ink" title={intl.formatMessage({ id: 'step_editor.page_index', defaultMessage: 'Tab #{index}' }, { index: (step as unknown as { page_index: number }).page_index })}>
          Tab {(step as unknown as { page_index: number }).page_index}
        </span>
      )}
      {editing ? (
        <input
          className="flex-1 text-sm border border-line-soft rounded px-2 py-1 bg-surface text-ink"
          value={selectorVal}
          onChange={(e) => setSelectorVal(e.target.value)}
          onBlur={() => { onSelectorChange(selectorVal); setEditing(false); }}
          onKeyDown={(e) => { if (e.key === 'Enter') { onSelectorChange(selectorVal); setEditing(false); } }}
          autoFocus
        />
      ) : (
        <button className="flex-1 text-sm text-ink text-left truncate hover:underline" onClick={() => setEditing(true)}>
          {step.selectors[0]?.value || step.description_auto}
        </button>
      )}
      {step.tags?.includes('date_field') ? (
        <label className="flex items-center gap-1.5 text-xs text-muted-foreground">
          <FormattedMessage id="step_editor.date_binding" defaultMessage="Ngày" />
          <select
            value={dateParamOf(step.value)}
            onChange={(e) => onDateBind(e.target.value)}
            className="text-xs border border-line-soft rounded px-1.5 py-1 bg-surface text-ink"
          >
            <option value="">{intl.formatMessage({ id: 'step_editor.date_fixed', defaultMessage: 'Cố định' })}</option>
            <option value="date_from">{intl.formatMessage({ id: 'step_editor.date_from', defaultMessage: 'Từ ngày (date_from)' })}</option>
            <option value="date_to">{intl.formatMessage({ id: 'step_editor.date_to', defaultMessage: 'Đến ngày (date_to)' })}</option>
          </select>
        </label>
      ) : (
        <label className="flex items-center gap-1 text-xs text-muted-foreground cursor-pointer">
          <input type="checkbox" checked={step.dynamic} onChange={onDynamicToggle} className="rounded" />
          <FormattedMessage id="step_editor.dynamic" defaultMessage="Dynamic" />
        </label>
      )}
      <Button variant="ghost" size="icon" onClick={onDelete} className="h-7 w-7" aria-label={intl.formatMessage({ id: 'step_editor.delete', defaultMessage: 'Xóa bước' })}>
        <Trash2 className="h-3.5 w-3.5 text-status-err-ink" />
      </Button>
    </li>
  );
}

export default function StepEditor() {
  const { agentId, recordingId } = useParams<{ agentId: string; recordingId: string }>();
  const navigate = useNavigate();
  const intl = useIntl();
  const queryClient = useQueryClient();
  // Preserve any team-creation return context (?from=teams&session=…) so the
  // edit → back/save hop keeps the user inside the teach sub-flow (R-27).
  const [searchParams] = useSearchParams();
  const ctxQuery = searchParams.toString() ? `?${searchParams.toString()}` : '';

  const { data: recording, isLoading } = useQuery<Recording>({
    queryKey: ['recording', agentId, recordingId],
    queryFn: () => api.recordingGet(agentId!, recordingId!) as unknown as Promise<Recording>,
    enabled: !!agentId && !!recordingId,
  });

  const [steps, setSteps] = useState<EditableStep[] | null>(null);
  const [_phaseEnd, setPhaseEnd] = useState<number | null>(null);
  const [initialized, setInitialized] = useState(false);

  // Initialize steps from recording data (only once)
  if (recording && !initialized) {
    const initial: EditableStep[] = recording.recorded_steps.map((s, i) => ({
      ...s,
      _id: `step-${i}`,
      tags: (s as unknown as { tags?: string[] }).tags || [],
      _literal: dateParamOf(s.value) ? undefined : (s.value ?? undefined),
    }));
    setSteps(initial);
    // Find login boundary marker index
    const boundaryIdx = initial.findIndex((s) => s.action === '__login_phase_end');
    if (boundaryIdx >= 0) setPhaseEnd(boundaryIdx);
    setInitialized(true);
  }

  const sensors = useSensors(
    useSensor(PointerSensor),
    useSensor(KeyboardSensor, { coordinateGetter: sortableKeyboardCoordinates }),
  );

  const saveMutation = useMutation({
    mutationFn: () => {
      if (!steps) return Promise.reject(new Error('no steps'));
      // Filter out boundary markers for persistence, compute session_phase_end
      const boundaryIdx = steps.findIndex((s) => s.action === '__login_phase_end');
      const cleanSteps = steps.filter((s) => s.action !== '__login_phase_end').map((s, i) => {
        const { _id, _literal, tags, ...rest } = s;
        void _literal;  // FE-only; never persisted
        return { ...rest, seq: i, tags };
      });
      const sessionPhaseEnd = boundaryIdx >= 0 ? boundaryIdx : null;
      return api.recordingUpdate(agentId!, recordingId!, { recorded_steps: cleanSteps, session_phase_end: sessionPhaseEnd });
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['recording', agentId, recordingId] });
      toast.success(intl.formatMessage({ id: 'step_editor.saved', defaultMessage: 'Đã lưu thay đổi' }));
      navigate(`/builder/agents/${agentId}/recordings/${recordingId}/review${ctxQuery}`);
    },
    onError: (err: Error) => toast.error(err.message),
  });

  const handleDragEnd = useCallback((event: DragEndEvent) => {
    const { active, over } = event;
    if (!over || active.id === over.id || !steps) return;
    // dnd-kit ids are UniqueIdentifier (string | number); our _id is a string.
    const activeId = String(active.id);
    const overId = String(over.id);
    const oldIndex = steps.findIndex((s) => s._id === activeId);
    const newIndex = steps.findIndex((s) => s._id === overId);
    setSteps(arrayMove(steps, oldIndex, newIndex));
  }, [steps]);

  const handleDelete = useCallback((id: string) => {
    setSteps((prev) => prev?.filter((s) => s._id !== id) || null);
  }, []);

  const handleSelectorChange = useCallback((id: string, value: string) => {
    setSteps((prev) => prev?.map((s) => s._id === id ? { ...s, selectors: [{ strategy: s.selectors[0]?.strategy || 'css', value }, ...s.selectors.slice(1)] } : s) || null);
  }, []);

  const handleDynamicToggle = useCallback((id: string) => {
    setSteps((prev) => prev?.map((s) => {
      if (s._id !== id) return s;
      const newDynamic = !s.dynamic;
      // 'param' fallback: a symbols-only value must not slug to "" — "{{runtime.}}"
      // can never be matched by the [^}]+ param regex, so it would never substitute.
      const newValue = newDynamic && s.value ? `{{runtime.${slugifyVi(s.value, 'param')}}}` : s.value?.replace(/\{\{runtime\.[^}]+\}\}/, '') || s.value;
      return { ...s, dynamic: newDynamic, value: newValue };
    }) || null);
  }, []);

  // Bind a date_field step to a runtime param ('' = fixed/literal date).
  const handleDateBind = useCallback((id: string, param: string) => {
    setSteps((prev) => prev?.map((s) => {
      if (s._id !== id) return s;
      // Preserve the captured literal the first time we parameterize, so the
      // operator can switch back to a fixed date.
      const literal = s._literal ?? (dateParamOf(s.value) ? undefined : s.value ?? undefined);
      if (param) {
        return { ...s, _literal: literal, value: `{{runtime.${param}}}`, dynamic: true };
      }
      return { ...s, _literal: literal, value: literal ?? '', dynamic: false };
    }) || null);
  }, []);

  if (isLoading) {
    return <div className="p-6 text-sm text-muted-foreground"><FormattedMessage id="common.loading" defaultMessage="Đang tải..." /></div>;
  }

  if (!steps) {
    return <div className="p-6 text-sm text-muted-foreground"><FormattedMessage id="step_editor.not_found" defaultMessage="Không tìm thấy bản ghi" /></div>;
  }

  return (
    <div className="flex flex-col h-full p-6 max-w-4xl mx-auto">
      <div className="flex items-center gap-3 mb-6">
        <h1 className="text-lg font-semibold text-ink">
          <FormattedMessage id="step_editor.title" defaultMessage="Chỉnh sửa các bước" />
        </h1>
      </div>

      <div className="flex-1 overflow-y-auto border border-line-soft rounded-lg mb-4">
        <DndContext sensors={sensors} collisionDetection={closestCenter} onDragEnd={handleDragEnd}>
          <SortableContext items={steps.map((s) => s._id)} strategy={verticalListSortingStrategy}>
            <ul role="list" className="divide-y divide-line-soft">
              {steps.map((step) => (
                <SortableStepRow
                  key={step._id}
                  step={step}
                  onDelete={() => handleDelete(step._id)}
                  onSelectorChange={(v) => handleSelectorChange(step._id, v)}
                  onDynamicToggle={() => handleDynamicToggle(step._id)}
                  onDateBind={(param) => handleDateBind(step._id, param)}
                  isBoundary={false}
                  intl={intl}
                />
              ))}
            </ul>
          </SortableContext>
        </DndContext>
      </div>

      <div className="flex items-center gap-3 pt-3 border-t border-line-soft">
        <Button onClick={() => saveMutation.mutate()} disabled={saveMutation.isPending}>
          <Save className="h-4 w-4" />
          <FormattedMessage id="step_editor.save" defaultMessage="Lưu" />
        </Button>
        <Button variant="ghost" onClick={() => navigate(`/builder/agents/${agentId}/recordings/${recordingId}/review${ctxQuery}`)}>
          <X className="h-4 w-4" />
          <FormattedMessage id="step_editor.cancel" defaultMessage="Hủy" />
        </Button>
      </div>
    </div>
  );
}
