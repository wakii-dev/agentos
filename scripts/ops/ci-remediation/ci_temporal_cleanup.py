"""ci_temporal_cleanup.py — remove the stale Temporal state behind the
``RunWorkflow.run() missing 2 required positional arguments`` crash-loop.

Runs INSIDE a worker/api pod (it has temporalio + cluster connectivity + the app
config). SAFE by design:
  * DRY-RUN by default — lists candidates, changes NOTHING. Pass ``--apply`` to apply.
  * Terminates ONLY ``RunWorkflow`` executions started with <3 input args (the legacy
    1-dict orphans). A legitimate run is started with 3 args (run_id, def_id, inputs)
    and is SKIPPED.
  * Deletes ONLY schedules whose action fires ``RunWorkflow`` directly (legacy). The
    correct schedules fire ``ScheduledRunWorkflow`` and are SKIPPED.

Root cause: an old ``activate_flow`` Schedule started ``RunWorkflow`` with
``args=[payload]`` (ONE dict) against the 3-arg ``run(self, run_id, workflow_def_id,
inputs)``. Those orphan executions persist in Temporal's own datastore — rebuilding
app code does NOT clear them; they keep replaying and the worker crashes on the arity
mismatch. This cleans the stale Temporal state so the worker stops churning.

Temporal host + namespace are resolved via the app config getters (same as the
worker) — no scattered env reads here.

Usage (from a machine with kubectl pointed at the target cluster):
  kubectl exec -i -n <ns> deploy/agentops-worker -- python -          < ci_temporal_cleanup.py   # dry-run
  kubectl exec -i -n <ns> deploy/agentops-worker -- python - --apply  < ci_temporal_cleanup.py   # apply
"""
import asyncio
import sys


def _is_dry() -> bool:
    """DRY-RUN unless ``--apply`` is passed. A CLI flag (not an env var) keeps env
    access centralised in services.api.config (config-scatter guardrail)."""
    return "--apply" not in sys.argv[1:]


async def _start_arity(handle):
    """Input-arg count from the WorkflowExecutionStarted event, or None if unknown."""
    async for ev in handle.fetch_history_events():
        if ev.HasField("workflow_execution_started_event_attributes"):
            attrs = ev.workflow_execution_started_event_attributes
            return len(attrs.input.payloads) if attrs.HasField("input") else 0
    return None


async def main():
    from temporalio.client import Client
    # Resolve the Temporal target the SAME way the worker does — all env access stays
    # inside services.api.config (no os.environ here).
    from services.api.config import get_temporal_host, get_temporal_namespace
    host = get_temporal_host()
    ns = get_temporal_namespace()
    dry = _is_dry()

    client = await Client.connect(host, namespace=ns)
    print(f"# Temporal host={host} ns={ns} DRY_RUN={dry}", flush=True)

    # ── 1. Stuck legacy RunWorkflow executions (started with <3 args) ──────────
    print("\n## RunWorkflow executions still Running — inspecting input arity", flush=True)
    legacy = []
    seen = 0
    async for wf in client.list_workflows('WorkflowType="RunWorkflow" AND ExecutionStatus="Running"'):
        seen += 1
        h = client.get_workflow_handle(wf.id, run_id=wf.run_id)
        try:
            arity = await _start_arity(h)
        except Exception as e:
            print(f"  ?  {wf.id} run={wf.run_id[:8]} — cannot inspect: {type(e).__name__}: {e}", flush=True)
            continue
        is_legacy = arity is not None and arity < 3
        print(f"  {'LEGACY' if is_legacy else 'ok    '}  {wf.id}  args={arity}  started={wf.start_time}", flush=True)
        if is_legacy:
            legacy.append((wf.id, wf.run_id))
    print(f"-> scanned {seen} Running RunWorkflow; {len(legacy)} legacy (<3-arg) to terminate", flush=True)
    for wid, rid in legacy:
        if dry:
            print(f"   DRY: would terminate {wid}", flush=True)
        else:
            await client.get_workflow_handle(wid, run_id=rid).terminate(
                reason="ci remediation: legacy <3-arg RunWorkflow orphan")
            print(f"   TERMINATED {wid}", flush=True)

    # ── 2. Legacy schedules that fire RunWorkflow directly ─────────────────────
    print("\n## Schedules — inspecting action target", flush=True)
    bad = []
    sc = 0
    async for s in await client.list_schedules():
        sc += 1
        sid = s.id
        try:
            desc = await client.get_schedule_handle(sid).describe()
            wf_type = getattr(desc.schedule.action, "workflow", None)
        except Exception as e:
            print(f"  ?  {sid} — cannot describe: {type(e).__name__}: {e}", flush=True)
            continue
        if wf_type == "RunWorkflow":
            print(f"  LEGACY  {sid}  -> fires RunWorkflow directly", flush=True)
            bad.append(sid)
        else:
            print(f"  ok      {sid}  -> {wf_type}", flush=True)
    print(f"-> scanned {sc} schedule(s); {len(bad)} legacy to delete", flush=True)
    for sid in bad:
        if dry:
            print(f"   DRY: would delete schedule {sid}", flush=True)
        else:
            await client.get_schedule_handle(sid).delete()
            print(f"   DELETED schedule {sid}", flush=True)

    print("\n# done" + (" — DRY-RUN, nothing changed (pass --apply to apply)" if dry else " — changes applied"), flush=True)


if __name__ == "__main__":
    asyncio.run(main())
