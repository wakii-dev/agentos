# digital-worker-factory — S5-oom: worker memory growth (D-6)

> Slice S5-oom · 2026-10-25 · read-only on code (S5-fix applies the patch) · kind `kind-agentos` only, lock held during the measurements and released after.
> Every kind change was temporary and has been restored: worker command back to `python -m services.runtime.worker`, limit back to `2Gi`, no volumes or mounts, probe ConfigMap deleted. Rollout verified at the end.

## 1. Verdict

**Root cause (Orchestration / harness tier, `services/runtime/__init__.py:14-16`).** The package `__init__` eagerly imports `.dsl`, `.executor` and `.store`, and `store` imports `psycopg`. Every workflow module (`workflow.py`, `triggers/workflows.py`) lives under `services.runtime`. The Temporal Python sandbox (temporalio 1.34, default `SandboxedWorkflowRunner`, no passthrough for `services.*` or `psycopg`) **re-imports every non-passthrough module for each workflow run**. So each `RunWorkflow` or `TicketPollWorkflow` run re-executes `services.runtime/__init__` → executor → store → the whole `psycopg` Python package inside a fresh sandbox. Those module copies are **never freed** after the run ends.

- The leak is **not new on this branch.** The eager `__init__` dates from repo init (`54d9eed7`/`0da08595`) and is the same on `origin/ci`.
- The factory branch hits it faster because it starts many more workflows: the ticket-poll schedules alone start **54 `TicketPollWorkflow`/h** on kind (≈1/min), plus hand-off children and the golden runs.

## 2. Measured growth

The load is the real API through the ingress: `workflow_golden_run` on `wf_leave_request`. Each case logs in, runs `POST /runs`, gets parked, and gets an approval decided. The measure is worker PID 1 VmRSS, no tracemalloc.

| Variant | after 8 runs | after 32 runs | Growth |
|---|---|---|---|
| **A: image as built** (`agentos-worker:dev` = worktree HEAD, md5-checked) | 921 MB | 1065 MB | **≈ 6.0 MB / workflow run**, linear (+44, +56, +44 MB per 8) |
| **B: same image, only `services/runtime/__init__.py` replaced by the lazy version below** (ConfigMap subPath) | 848 MB | 847 MB | **≈ 0 MB/run** (32/32 cases ok) |
| B + `wf_ams_inc_12_1.fptshop` (W3, MCP + rule steps), 9 runs | 854 MB | 856 MB | ≈ 0.2 MB/run |

Notes:
- Idle after prewarm is ≈ 850–880 MB (torch/transformers/spacy redactor stack).
- 2 Gi minus ~880 MB leaves ≈ 190 workflow starts before OOM. That matches E2E-4: OOM after ~2.5 h / ~400 runs (part of those were short runs, plus the background polls).
- **Attribution per workflow type:** the leak is per workflow *start* (sandbox load), not per step. OCR, LLM and file work run in activities, outside the sandbox, so they add no per-run growth. In variant B, the W3 runs (MCP/rule) and the leave runs (approval) are both flat.
- **Not measured:** a dedicated OCR/LLM pack A/B. `wf_ams_w1_01`/`wf_ams_sr_01_1` returned `404 workflow-not-found` at test time because another slice was re-seeding.

## 3. Top allocators (evidence)

The tracemalloc wrapper was enabled on kind for this experiment only, then removed. The snapshot diff covers baseline → 16 leave runs:

- Python-traced memory: 435 → 568 MB (+133 MB). Top lines:
  - `<frozen importlib._bootstrap_external>:757` (+25 MB) and `<frozen importlib._bootstrap>:488` (+25 MB): module code and module dicts.
  - `<frozen abc>:106` (+19 MB): class creation.
  - `psycopg/errors.py` (+9.8 MB), `psycopg/types/array.py` (+5 MB), `dataclasses`, `enum`, `typing`.
  - `json/decoder.py` (+11.7 MB).
- `gc` census after 16 runs:
  - 14 002 module objects, of which **7 601 are not in `sys.modules`**, i.e. sandbox copies.
  - Roots of those copies: `psycopg` 3 431 (≈73 modules × 47 copies), `services` 3 231, `psycopg_binary` 94, `dateutil` 64. Examples: `services.runtime.store` ×16, `services.runtime.activities.*` ×47.
  - Only **9 live `_WorkflowInstanceImpl`** remain, against 16 `Importer`s, 14 of them orphaned: no instance refers to them, only a bound `Importer._import` that nothing tracked by gc holds. So the copies outlive their runs.
- Without `services/runtime/__init__`, importing `services.runtime.workflow` loads no `psycopg`, `executor` or `store` (verified in the pod). `pandas`/`numpy`/`pyarrow` still load, but only through the existing `imports_passed_through` block (`datetime_util`), so they are shared once.
- Ruled out:
  - Prometheus cardinality: 614 series, no run_id labels.
  - Unbounded `lru_cache`s: `pack_tools._contract_file`/`human_only_servers` and `process_ir/prompts._load` are bounded by the number of files.
  - httpx/MCP clients: they use `async with`.
  - The `session_resume` "imported after initial workflow load" warning: 29 hits, a minor lazy import.

## 4. Root cause by layer

- **Failure:** worker RSS grows ≈6 MB per workflow start until OOMKilled (exit 137).
- **Root:** Orchestration tier, `services/runtime/__init__.py` eager re-exports. They drag the I/O stack (`store` → `psycopg`, `executor`) into the Temporal workflow sandbox import tree of every workflow module. temporalio re-imports that tree per run, and the copies (psycopg types/adapters) are retained.
- **Why not caught before:** no test pins the workflow import tree. `specs/__init__` already got the same lazy fix (W6 guard-hang), but only for `jsonschema`. Short E2E lanes never run a few hundred workflows in one worker process.

## 5. Proposed patch (exact, for S5-fix)

`services/runtime/__init__.py`. Only test files use the re-exports (`test_dsl`, `test_executor`, `test_acceptance_e2e`, `test_run_step_io_log`, `test_dwf_debt_handoff_executor`, `test_s1c_route_handoff`), and they keep working through PEP 562.

```diff
--- a/services/runtime/__init__.py
+++ b/services/runtime/__init__.py
@@ -10,16 +10,37 @@
 In production the executor is replaced by a Temporal worker (`worker.py`) that
 registers the same activities. The activities themselves are pure functions so
 they work in either mode.
+
+The re-exports below are LAZY (PEP 562, same pattern as ``specs/__init__``). The
+Temporal workflow sandbox re-imports every non-passthrough module for EACH workflow
+run; an eager ``from .store import Store`` here made every run re-import
+``executor`` + ``store`` + the whole ``psycopg`` package inside the sandbox, and
+those copies are never freed (worker OOM, factory D-6). Importing this package must
+stay free of I/O libraries: ``test_runtime_package_import_is_light`` pins it.
 """
-from .dsl import WorkflowDefinition, parse_workflow, load_workflow
-from .executor import Executor, RunStatus
-from .store import Store
+from __future__ import annotations
 
-__all__ = [
-    "WorkflowDefinition",
-    "parse_workflow",
-    "load_workflow",
-    "Executor",
-    "RunStatus",
-    "Store",
-]
+_EXPORTS = {
+    "WorkflowDefinition": "dsl",
+    "parse_workflow": "dsl",
+    "load_workflow": "dsl",
+    "Executor": "executor",
+    "RunStatus": "executor",
+    "Store": "store",
+}
+
+
+def __getattr__(name: str):  # PEP 562 — resolved on first access, never at import
+    module = _EXPORTS.get(name)
+    if module is None:
+        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
+    from importlib import import_module
+
+    return getattr(import_module(f".{module}", __name__), name)
+
+
+def __dir__() -> list[str]:
+    return sorted(set(globals()) | set(_EXPORTS))
+
+
+__all__ = sorted(_EXPORTS)
```

The same file is at `/private/tmp/claude-501/-Users-koi-Documents-workspaces-agentos/3b61444f-5af8-41ce-8387-4e0daf39a31a/scratchpad/oom/runtime_init_lazy.py`. Its patch is at `/private/tmp/claude-501/-Users-koi-Documents-workspaces-agentos/3b61444f-5af8-41ce-8387-4e0daf39a31a/scratchpad/oom/proposed.patch`. This exact file is variant B in §2.

### Red-on-revert test: new `services/tests/test_runtime_package_import_is_light.py` (no PG)

```python
"""D-6: the workflow sandbox import tree must not carry the I/O stack (per-run leak)."""
import subprocess
import sys

_FORBIDDEN = ("psycopg", "services.runtime.store", "services.runtime.executor")


def _loaded_after(stmt: str) -> list[str]:
    code = (f"import sys; {stmt}; "
            f"print(','.join(m for m in {_FORBIDDEN!r} if m in sys.modules))")
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                         check=True)
    return [m for m in out.stdout.strip().split(",") if m]


def test_runtime_package_import_is_light():
    assert _loaded_after("import services.runtime") == []


def test_workflow_modules_do_not_pull_the_io_stack():
    # every module the Temporal sandbox loads per run
    assert _loaded_after("import services.runtime.workflow, services.runtime.triggers.workflows") == []


def test_lazy_reexports_still_resolve():
    import services.runtime as rt
    assert rt.Store.__name__ == "Store" and callable(rt.parse_workflow)
```

- With the current eager `__init__`, both import tests fail: `psycopg`, `store` and `executor` are all present. With the patch they pass. (Not run: S5-fix owns the code and runs it.)
- Then rerun the 6 test files listed above, run `deploy-fast.sh worker`, and repeat §2 variant A on the patched image. Expect ≈0 MB/run.

### Recommended follow-up (P2, ledger; not in the patch)

- Optional second backstop, in the worker's runner config:
  `SandboxedWorkflowRunner(restrictions=SandboxRestrictions.default.with_passthrough_modules("psycopg", "psycopg_binary", "dateutil"))`.
  It would cover any future eager import of these packages. Kept out to stay minimal.
- `max_cached_workflows` is the default 1000. Parked runs (249 open `run_*` on kind) each keep their sandbox while cached. A cap belongs to settings plus the admin UI, so it is an OQ for B, not a silent constant.

## 6. CI headroom for tomorrow (read-only)

- CI `agentos-worker`: **3 replicas**, `limits.memory=2G` (≈1.86 GiB, below kind's 2 Gi), `requests.memory=256Mi`. `kubectl top` shows 206–246 Mi each, 0 restarts, started 07:20Z.
- CI runs the same eager `__init__` (it is on `ci` too), so the same ≈6 MB per workflow start applies per replica.
- Once warm (≈850 MB once the redactor/torch stack loads), each replica has ≈1 GB of headroom, i.e. ≈170 workflow starts per replica, or ≈500 across 3 replicas.
- If the ticket-poll triggers are armed on CI (≈54 starts/h as on kind), they take ≈18/h per replica. That alone means an OOM after ≈9 h, and sooner with team traffic.
- **Verdict:** a full day of team testing is **not safe** without the fix.
- Mitigation if the fix cannot ship first: raise the limit to 3G in `env.ci`/values (mirror the change, §5.10), or schedule a worker `rollout restart` every ~4 h. Temporal makes restarts safe, because parked runs resume.
