import { useIntl } from 'react-intl';
import { DndContext, closestCenter, type DragEndEvent } from '@dnd-kit/core';
import { SortableContext, useSortable, verticalListSortingStrategy } from '@dnd-kit/sortable';
import { CSS } from '@dnd-kit/utilities';
import { Badge } from '@/components/ui/badge';
import { cn } from '@/lib/utils';

export interface MappingItem {
  id: string;
  label: string;
  aiSuggestion?: { targetId: string; confidence: number };
}

export interface MappingTarget {
  id: string;
  label: string;
}

interface Props {
  sources?: MappingItem[];
  targets?: MappingTarget[];
  onMatch?: (sourceId: string, targetId: string) => void;
}

function SortableItem({ item }: { item: MappingItem }) {
  const { attributes, listeners, setNodeRef, transform, transition } = useSortable({ id: item.id });
  const style = { transform: CSS.Transform.toString(transform), transition };

  return (
    <div
      ref={setNodeRef}
      style={style}
      {...attributes}
      {...listeners}
      className="flex items-center gap-2 rounded-md border border-line bg-paper p-3 cursor-grab"
    >
      <span className="text-sm text-ink">{item.label}</span>
      {item.aiSuggestion && (
        <Badge variant="secondary" className="ml-auto text-xs">
          AI {Math.round(item.aiSuggestion.confidence * 100)}%
        </Badge>
      )}
    </div>
  );
}

export function MappingMatcher({ sources = [], targets = [], onMatch }: Props) {
  const intl = useIntl();

  if (!sources.length || !targets.length) {
    return null;
  }

  function handleDragEnd(event: DragEndEvent) {
    const { active, over } = event;
    if (over && active.id !== over.id) {
      onMatch?.(String(active.id), String(over.id));
    }
  }

  return (
    <div className="grid grid-cols-2 gap-6">
      <div>
        <h4 className="mb-2 text-sm font-medium text-muted-foreground">
          {intl.formatMessage({ id: 'mappingMatcher.sources' })}
        </h4>
        <DndContext collisionDetection={closestCenter} onDragEnd={handleDragEnd}>
          <SortableContext items={sources.map(i => i.id)} strategy={verticalListSortingStrategy}>
            <div className="flex flex-col gap-2">
              {sources.map(item => <SortableItem key={item.id} item={item} />)}
            </div>
          </SortableContext>
        </DndContext>
      </div>
      <div>
        <h4 className="mb-2 text-sm font-medium text-muted-foreground">
          {intl.formatMessage({ id: 'mappingMatcher.targets' })}
        </h4>
        <div className="flex flex-col gap-2">
          {targets.map(t => (
            <div key={t.id} className={cn("rounded-md border border-dashed border-line p-3 text-sm text-ink-2")}>
              {t.label}
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
