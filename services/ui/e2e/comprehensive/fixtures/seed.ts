import { type APIRequestContext } from '@playwright/test';

export function uniquePrefix(): string {
  return `e2e_${Date.now()}_${Math.random().toString(36).slice(2, 6)}`;
}

export async function seedTestWorkflow(
  request: APIRequestContext,
  opts?: { namePrefix?: string; domain?: string; definition?: any },
): Promise<{ id: string; name: string }> {
  const name = `${opts?.namePrefix ?? uniquePrefix()}_workflow`;
  const res = await request.post('/api/workflows', {
    data: {
      name,
      domain: opts?.domain ?? 'finance',
      // A runnable workflow MUST carry a non-empty executable `steps` list — the
      // run-creation guard (routes_runs.py R-2) rejects a stepless definition with
      // 422 NOT_RUNNABLE. A single `noop` step is the minimal executable shape
      // (workflow.py handles step_type == 'noop'), so seed.run() gets a real run row
      // for the list/dashboard tests without needing generated agent specs.
      definition: opts?.definition ?? {
        steps: [{ id: 's1', type: 'noop', title: 'Seed step', config: {} }],
      },
    },
  });
  if (!res.ok()) {
    throw new Error(`seedTestWorkflow failed: ${res.status()} ${await res.text()}`);
  }
  const body = await res.json();
  return { id: body.id, name: body.name ?? name };
}

export async function seedTestRun(
  request: APIRequestContext,
  workflowId: string,
  opts?: { input?: any },
): Promise<{ id: string }> {
  const res = await request.post('/api/runs', {
    data: { workflow_id: workflowId, inputs: opts?.input ?? {} },
  });
  if (!res.ok()) {
    throw new Error(`seedTestRun failed: ${res.status()} ${await res.text()}`);
  }
  const body = await res.json();
  return { id: body.id };
}

export async function cleanup(
  request: APIRequestContext,
  ids: { workflows?: string[]; runs?: string[]; approvals?: string[] },
): Promise<void> {
  const del = async (path: string) => {
    try {
      const res = await request.delete(path);
      if (!res.ok() && res.status() !== 404 && res.status() !== 403 && res.status() !== 405) {
        console.warn(`cleanup ${path}: ${res.status()}`);
      }
    } catch (e) {
      console.warn(`cleanup ${path}: ${e}`);
    }
  };

  for (const id of ids.runs ?? []) await del(`/api/runs/${id}`);
  for (const id of ids.approvals ?? []) await del(`/api/approvals/${id}`);
  for (const id of ids.workflows ?? []) await del(`/api/workflows/${id}`);
}
