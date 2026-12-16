"""Activity registry. Activities are async callables: (ctx, **inputs) -> dict outputs."""
from __future__ import annotations

import functools
import inspect
from typing import Awaitable, Callable

ActivityFn = Callable[..., Awaitable[dict]]

REGISTRY: dict[str, ActivityFn] = {}


def register(name: str):
    def deco(fn: ActivityFn) -> ActivityFn:
        REGISTRY[name] = fn
        return fn
    return deco


def get(name: str) -> ActivityFn:
    if name not in REGISTRY:
        raise KeyError(f"Activity '{name}' not registered. Known: {sorted(REGISTRY)}")
    return REGISTRY[name]


#: Engine plumbing the dispatchers add to an activity's kwargs (``_step_config``, ids, the
#: capability). An activity that does not declare one of them must not receive it (#2936).
#: Keep in step with the underscore keys of ``services.api._runs_step_io._PRIVATE_INPUT_KEYS``
#: (a test pins that).
RESERVED_INPUT_KEYS = frozenset({
    "_step_config", "_inputs", "_trace", "_warnings", "_run_id", "_task_id", "_tenant_id",
    "_capability", "_session_worker_map", "_run_chain",
})


@functools.lru_cache(maxsize=1024)
def _accepted_names(fn: Callable) -> frozenset[str] | None:
    """Keyword names ``fn`` takes; ``None`` = takes any (``**kwargs``) or cannot be inspected."""
    try:
        params = inspect.signature(fn).parameters.values()
    except (TypeError, ValueError):
        return None
    if any(p.kind is inspect.Parameter.VAR_KEYWORD for p in params):
        return None
    return frozenset(
        p.name for p in params
        if p.kind in (inspect.Parameter.POSITIONAL_OR_KEYWORD, inspect.Parameter.KEYWORD_ONLY))


def activity_kwargs(fn: Callable, kwargs: dict) -> dict:
    """``kwargs`` for calling the registered activity ``fn``: the reserved plumbing keys
    (:data:`RESERVED_INPUT_KEYS`) go only to a function that declares them or takes
    ``**kwargs``. Every other key passes unchanged, so an unknown input still fails loud."""
    try:
        names = _accepted_names(fn)
    except TypeError:  # an unhashable callable cannot be cached: pass as before
        return kwargs
    if names is None:
        return kwargs
    return {k: v for k, v in kwargs.items() if k not in RESERVED_INPUT_KEYS or k in names}


# Register builtins
from . import data  # noqa: F401,E402
from . import tax  # noqa: F401,E402
from . import live_fetch  # noqa: F401,E402
from . import recording_fetch  # noqa: F401,E402
from . import price  # noqa: F401,E402
from . import governance  # noqa: F401,E402
from . import db_insert as _db_insert  # noqa: F401,E402
from . import db_bulk_insert as _db_bulk_insert  # noqa: F401,E402
from . import dataset_register as _dataset_register  # noqa: F401,E402
from . import dataset_persist as _dataset_persist  # noqa: F401,E402
from . import dataset_read as _dataset_read  # noqa: F401,E402
from . import dataset_store as _dataset_store  # noqa: F401,E402
# KB document ingest (spec kb-policy-chatbot T-3, D-5): parse → structural chunk →
# embed runs on the Temporal worker, never inside an API request.
from . import kb_ingest as _kb_ingest  # noqa: F401,E402
# Derived knowledge (spec T-17, ADR-0055): second activity of KbIngestWorkflow —
# propose FAQ/facts → deterministic publish gate → intent-example bootstrap.
from . import kb_derive as _kb_derive  # noqa: F401,E402
# Multisource ingest (spec T-15/T-16, ADR-0055 §1/§2): list + stage changes from a
# declarative connector, then report. The ingest itself reuses KbIngestWorkflow.
from . import kb_sync as _kb_sync  # noqa: F401,E402
# MCP tool call (T-16): reach a company system through the tool registry —
# policy-gated, schema-validated both ways, idempotent per (run_id, step_id).
# Speaks plain HTTP through tools/http_gateway, so the `mcp` SDK is NOT a
# dependency of this image (see the stage-1 handoff fact-fix F-1).
from . import mcp_call as _mcp_call  # noqa: F401,E402
# Device step (spec v3-device-execution O-3): a job for the initiator's own machine.
from . import edge_dispatch as _edge_dispatch  # noqa: F401,E402
# Folder of a person's machine → an outside system (spec cowork-folder-transfer D-9).
from . import folder_transfer as _folder_transfer  # noqa: F401,E402
# notify skill type (spec teach-recorded-workflow-e2e D-12): the FPT Chat sender.
from . import notify_send as _notify_send  # noqa: F401,E402
# Reuse an earlier run's result table (GitLab #1851): a generic live capability.
from . import prior_run_table as _prior_run_table  # noqa: F401,E402
# A portal's JSON API read with the runner's saved login session (HR-07b G-1).
from . import portal_session_api as _portal_session_api  # noqa: F401,E402
# Full-page screenshot of one allowlisted public web page (GitLab #2895).
from . import web_page_screenshot as _web_page_screenshot  # noqa: F401,E402

from . import ticket_agent_comments as _ticket_agent_comments  # noqa: F401,E402
from . import mail_flows as _mail_flows  # noqa: F401,E402
