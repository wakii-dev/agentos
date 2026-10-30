"""The ONE writer of ``workflows.status = 'published'`` (registry R-2, factory R-13).

Harness components: **Governance** (a pluggable pre-publish gate list — the
credential readiness gate of mcp-enabler R-7 registers here in Stage 0B) and
**Context** (the intent corpus is refreshed from the row the moment it becomes
routable).

Why a separate door from :func:`~.publish.publish_version`
-----------------------------------------------------------
``publish_version`` writes an immutable VERSION row and is also the seed path: a
pack is installed (version written) BEFORE its owner has bound a credential, and
then stays ``tested``. "May this workflow start runs from chat / schedule / ticket?"
is a different decision taken at a different moment, so it lives here. Every
caller that used to ``UPDATE workflows SET status='published'`` (route publish,
restore, unarchive, pack seed, template seed, teach activation) goes through
:func:`set_published`; ``test_dwf_lib_set_published.py`` greps that no second
writer reappears.

Two steps, because a transaction cannot be observed before it commits
--------------------------------------------------------------------
:func:`set_published` runs INSIDE the caller's transaction (hooks + status write,
no commit — the caller owns the transaction, like every writer in this package).
The intent corpus is written by ``intent.examples`` on its OWN connection (so a
corpus failure can never roll back a publish), which can only see the new status
after the caller committed. So the caller finishes with
:func:`refresh_published_examples` after its ``with`` block. The grep test also
pins that every caller of the first calls the second.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any, Callable, Iterable

from ._common import as_jsonb
from .publish import PublishRefused

logger = logging.getLogger("agentos.runtime.workflow_versions.published")

#: Status this module owns. Kept as a constant so the grep gate can name it.
PUBLISHED = "published"


@dataclass(frozen=True)
class PublishContext:
    """What a pre-publish hook sees. ``definition`` is the definition about to be
    live (``None`` when the caller does not change it — read ``definition_json``)."""

    workflow_id: str
    tenant_id: str | None
    version_id: str | None
    version: str | None
    definition: dict | None
    actor: str = ""
    source: str = ""


#: A hook raises :class:`~.publish.PublishRefused` to keep the workflow unpublished.
PrePublishHook = Callable[[Any, PublishContext], None]

_HOOKS: dict[str, PrePublishHook] = {}


#: Refusal reasons the owner resolves by acting ON the persisted workflow row (e.g. binding
#: an owner credential, keyed by ``workflow_id``). A door that creates the row (teach
#: activation) keeps it at ``tested`` on such a refusal instead of rolling it back —
#: rolling back would leave nothing to resolve against (GitLab #1585, G0 inv. 4).
_ROW_RESOLVABLE: set[str] = set()


def register_pre_publish_hook(name: str, hook: PrePublishHook, *,
                              resolved_on_row: bool = False) -> None:
    """Register a gate every publish must pass (idempotent by ``name``).

    The registration point for Stage 0B's ``mcp_credential_gate.assert_bindings_ready``
    — this module holds NO gate logic of its own. Hooks run in registration order,
    inside the caller's transaction, with the caller's cursor. ``resolved_on_row``:
    the hook's refusal reason (= its ``name``, by convention) is resolved on the
    persisted row — see :func:`is_row_resolvable`.
    """
    if not name or not callable(hook):
        raise ValueError("a pre-publish hook needs a name and a callable")
    _HOOKS[name] = hook
    if resolved_on_row:
        _ROW_RESOLVABLE.add(name)
    else:
        _ROW_RESOLVABLE.discard(name)


def unregister_pre_publish_hook(name: str) -> None:
    _HOOKS.pop(name, None)
    _ROW_RESOLVABLE.discard(name)


def is_row_resolvable(exc: PublishRefused) -> bool:
    """Whether ``exc`` is resolved by acting on the (kept, ``tested``) workflow row."""
    _load_default_hooks()
    return exc.reason in _ROW_RESOLVABLE


#: Post-commit hooks: ``hook(published: list[Published], connection)``; run by
#: :func:`refresh_published_examples` after the corpus. Each is degrade-to-resolvable
#: (it must not raise; an escaping error is logged and the next hook still runs).
PostPublishHook = Callable[[list, Callable[[], Any]], None]
_POST_HOOKS: dict[str, PostPublishHook] = {}


def register_post_publish_hook(name: str, hook: PostPublishHook) -> None:
    """Register work that needs the COMMITTED published row (idempotent by ``name``) —
    e.g. arming the workflow's declared triggers (``triggers.arming``)."""
    if not name or not callable(hook):
        raise ValueError("a post-publish hook needs a name and a callable")
    _POST_HOOKS[name] = hook


def unregister_post_publish_hook(name: str) -> None:
    _POST_HOOKS.pop(name, None)


_DEFAULT_HOOKS_LOADED = False


def _load_default_hooks() -> None:
    """Import the platform's own gates once (mcp-enabler T-6: the credential readiness
    gate registers itself on import). Done HERE, not at each process's boot, so no
    caller — api, worker or a seed CLI — can publish without them."""
    global _DEFAULT_HOOKS_LOADED
    if not _DEFAULT_HOOKS_LOADED:  # an import error propagates: never publish ungated
        from ..tools import mcp_credential_gate  # noqa: F401 - registers on import
        from ..ai import llm_data_class_guard  # noqa: F401 - GOV2 personal data ⇒ self-hosted
        from ..devices import recording_readiness  # noqa: F401 - S3i: replay needs a recording
        from ..triggers import arming  # noqa: F401 - post-publish trigger arming
        _DEFAULT_HOOKS_LOADED = True


def pre_publish_hooks() -> tuple[str, ...]:
    return tuple(_HOOKS)


@dataclass
class Published:
    """Handle returned by :func:`set_published` (for the post-commit step)."""

    workflow_id: str
    tenant_id: str | None
    version_id: str | None
    extra: dict = field(default_factory=dict)


def set_published(
    cur,
    workflow_id: str,
    *,
    tenant_id: str | None,
    version_id: str | None = None,
    version: str | None = None,
    definition: dict | None = None,
    actor: str = "",
    source: str = "",
    published_at: Any = None,
) -> Published:
    """Gate, then write ``status='published'`` for ONE workflow row. No commit.

    ``version_id``/``version`` move ``current_version_id``/``version`` when given;
    ``definition`` replaces ``definition_json`` when given. A row that does not exist
    in ``tenant_id`` is a :class:`PublishRefused` (``workflow_missing``) — never a
    silent zero-row UPDATE that a caller reports as success.
    """
    _load_default_hooks()
    ctx = PublishContext(workflow_id=workflow_id, tenant_id=tenant_id,
                         version_id=version_id, version=version,
                         definition=definition, actor=actor, source=source)
    for name, hook in list(_HOOKS.items()):
        try:
            hook(cur, ctx)
        except PublishRefused:
            logger.info("publish of %s (tenant %s, via %s) refused by hook %s",
                        workflow_id, tenant_id, source or "-", name)
            raise
    sets = ["status=%s", "published_at=COALESCE(%s, published_at, NOW())", "updated_at=NOW()"]
    params: list[Any] = [PUBLISHED, published_at]
    if version_id is not None:
        sets.append("current_version_id=%s")
        params.append(version_id)
    if version is not None:
        sets.append("version=%s")
        params.append(version)
    if definition is not None:
        sets.append("definition_json=%s")
        params.append(as_jsonb(definition))
    # IS NOT DISTINCT FROM: a legacy row with a NULL tenant matches only ``None``
    # (never "any tenant"); a hook that needs a tenant refuses ``None`` itself.
    cur.execute(f"UPDATE workflows SET {', '.join(sets)} "
                "WHERE id=%s AND tenant_id IS NOT DISTINCT FROM %s",
                (*params, workflow_id, tenant_id))
    if not cur.rowcount:
        raise PublishRefused("workflow_missing",
                             f"workflow {workflow_id!r} not found in tenant {tenant_id!r}")
    logger.info("workflow %s published (tenant %s, version %s, via %s)",
                workflow_id, tenant_id, version or "-", source or "-")
    return Published(workflow_id=workflow_id, tenant_id=tenant_id, version_id=version_id)


def refresh_published_examples(published: Published | Iterable[Published],
                               connection: Callable[[], Any]) -> None:
    """Post-commit half: regenerate the intent corpus of the published workflow(s).

    Degrade-to-resolvable (``refresh_workflow_examples_safely``): a corpus miss is a
    metric + ERROR log, never a failed publish — the workflow is still runnable by a
    pinned label and from ``/runs``.
    """
    from ..intent.examples import refresh_workflow_examples_safely

    _load_default_hooks()
    items = [published] if isinstance(published, Published) else list(published)
    for item in items:
        if not item.tenant_id:  # the corpus is tenant-scoped; a NULL-tenant row has none
            logger.warning("no intent corpus for %s: workflow has no tenant", item.workflow_id)
            continue
        refresh_workflow_examples_safely(tenant_id=item.tenant_id,
                                         workflow_id=item.workflow_id,
                                         connection=connection)
    for name, hook in list(_POST_HOOKS.items()) if items else ():
        try:
            hook(items, connection)
        except Exception as exc:  # noqa: BLE001 - post-commit: never undo a publish
            logger.error("post-publish hook %s failed for %s: %s", name,
                         [i.workflow_id for i in items], exc)


__all__ = [
    "PUBLISHED", "PrePublishHook", "PublishContext", "Published",
    "pre_publish_hooks", "refresh_published_examples", "register_post_publish_hook",
    "is_row_resolvable", "register_pre_publish_hook", "set_published",
    "unregister_post_publish_hook", "unregister_pre_publish_hook",
]
