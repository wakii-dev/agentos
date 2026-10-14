import { useState } from 'react';
import { FormattedMessage, useIntl } from 'react-intl';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { CheckCircle, Clock, AlertCircle } from 'lucide-react';
import { toast } from 'sonner';
import { Button } from '@/components/ui/button';
import { api } from '@/lib/api';

interface InputField {
  name: string;
  label: string;
  type: 'text' | 'password' | 'number';
  required: boolean;
}

interface HumanTask {
  id: string;
  task_type: string;
  title: string;
  description: string;
  input_fields: InputField[];
  status: string;
  agent_id: string;
  recording_id: string | null;
  step_seq: number | null;
  created_at: string;
  expires_at: string | null;
}

function TaskCard({ task, onComplete }: { task: HumanTask; onComplete: (id: string, data: Record<string, unknown>) => void }) {
  const [values, setValues] = useState<Record<string, string>>({});

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    onComplete(task.id, values);
  };

  return (
    <div className="border border-line-soft rounded-lg p-4 bg-surface">
      <div className="flex items-start gap-3 mb-3">
        <Clock className="h-5 w-5 text-status-warn-ink mt-0.5" />
        <div className="flex-1">
          <h3 className="font-medium text-ink">{task.title}</h3>
          {task.description && <p className="text-sm text-muted-foreground mt-1">{task.description}</p>}
          <div className="flex gap-2 mt-1 text-xs text-muted-foreground">
            <span className="px-1.5 py-0.5 rounded bg-surface-raised">{task.task_type}</span>
            {task.expires_at && (
              <span className="flex items-center gap-1">
                <AlertCircle className="h-3 w-3" />
                <FormattedMessage id="human_tasks.expires" defaultMessage="Hết hạn: {time}" values={{ time: new Date(task.expires_at).toLocaleTimeString() }} />
              </span>
            )}
          </div>
        </div>
      </div>
      <form onSubmit={handleSubmit} className="space-y-3">
        {task.input_fields.map((field) => (
          <div key={field.name}>
            <label htmlFor={`task-${task.id}-${field.name}`} className="block text-sm font-medium text-ink mb-1">
              {field.label}
              {field.required && <span className="text-status-err-ink ml-0.5">*</span>}
            </label>
            <input
              id={`task-${task.id}-${field.name}`}
              type={field.type}
              required={field.required}
              value={values[field.name] || ''}
              onChange={(e) => setValues((prev) => ({ ...prev, [field.name]: e.target.value }))}
              className="w-full px-3 py-2 border border-line-soft rounded-md bg-surface text-ink text-sm"
              aria-label={field.label}
            />
          </div>
        ))}
        <Button type="submit" size="sm">
          <CheckCircle className="h-4 w-4" />
          <FormattedMessage id="human_tasks.submit" defaultMessage="Gửi" />
        </Button>
      </form>
    </div>
  );
}

export default function HumanTasks() {
  const intl = useIntl();
  const queryClient = useQueryClient();

  const { data: tasks, isLoading } = useQuery<HumanTask[]>({
    queryKey: ['human-tasks-pending'],
    queryFn: () => api.tasksPending() as unknown as Promise<HumanTask[]>,
    refetchInterval: 5000,
  });

  const completeMutation = useMutation({
    mutationFn: ({ taskId, data }: { taskId: string; data: Record<string, unknown> }) =>
      api.taskComplete(taskId, data),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['human-tasks-pending'] });
      toast.success(intl.formatMessage({ id: 'human_tasks.completed', defaultMessage: 'Đã hoàn thành tác vụ' }));
    },
    onError: (err: Error) => toast.error(err.message),
  });

  const handleComplete = (taskId: string, data: Record<string, unknown>) => {
    completeMutation.mutate({ taskId, data });
  };

  if (isLoading) {
    return <div className="p-6 text-sm text-muted-foreground"><FormattedMessage id="common.loading" defaultMessage="Đang tải..." /></div>;
  }

  return (
    <div className="p-6 max-w-3xl mx-auto">
      <h1 className="text-lg font-semibold text-ink mb-4">
        <FormattedMessage id="human_tasks.title" defaultMessage="Tác vụ chờ xử lý" />
      </h1>
      {!tasks?.length ? (
        <p className="text-sm text-muted-foreground">
          <FormattedMessage id="human_tasks.empty" defaultMessage="Không có tác vụ nào đang chờ." />
        </p>
      ) : (
        <div className="space-y-4">
          {tasks.map((task) => (
            <TaskCard key={task.id} task={task} onComplete={handleComplete} />
          ))}
        </div>
      )}
    </div>
  );
}
