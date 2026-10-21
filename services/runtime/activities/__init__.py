"""Activity registry. Activities are async callables: (ctx, **inputs) -> dict outputs."""
from __future__ import annotations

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
# notify skill type (spec teach-recorded-workflow-e2e D-12): the FPT Chat sender.
from . import notify_send as _notify_send  # noqa: F401,E402

# Register the dataset_sink skill_type next to its activities (same feature). Kept out
# of skill_types/__init__ so that file stays within its code-health size ceiling.
from ..skill_types import register_skill_type as _register_skill_type, DelegationLevel as _DelegationLevel  # noqa: E402
from ..skill_types.dataset_sink_skill_type import register_dataset_sink as _register_dataset_sink  # noqa: E402
_register_dataset_sink(_register_skill_type, _DelegationLevel.L3)
from ..skill_types.dataset_source_skill_type import register_dataset_source as _register_dataset_source  # noqa: E402
_register_dataset_source(_register_skill_type, _DelegationLevel.L3)
