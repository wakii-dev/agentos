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

# Register the dataset_sink archetype next to its activities (same feature). Kept out
# of agent_types/__init__ so that file stays within its code-health size ceiling.
from ..agent_types import register_archetype as _register_archetype, DelegationLevel as _DelegationLevel  # noqa: E402
from ..agent_types.dataset_sink_archetype import register_dataset_sink as _register_dataset_sink  # noqa: E402
_register_dataset_sink(_register_archetype, _DelegationLevel.L3)
from ..agent_types.dataset_source_archetype import register_dataset_source as _register_dataset_source  # noqa: E402
_register_dataset_source(_register_archetype, _DelegationLevel.L3)
