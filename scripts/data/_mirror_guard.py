"""Write guards of the mirror CLIs when the TARGET is not the dev EKS cluster (prod-readiness R-9).

The CI→EKS mirror truncates target tables and overwrites target objects. Against the
dev EKS cluster (the default — B decision 2026-10-30, a disposable full clone) that is
the whole point and nothing below changes today's behaviour. Against any other target
(``--target-context`` ≠ ``eks-agentos-dev`` or a non-default ``--kubeconfig``) every
write is gated by:

1. **Cluster guard** — the tool resolves the context in the named kubeconfig itself
   (``kubectl config view --minify``; read-only, no API call) and refuses a context that
   does not exist or has no cluster/server. The operator then types the context name
   at an interactive prompt; non-interactive runs need ``--confirm-target <name>``
   equal to it. Anything else ⇒ refuse.
2. **Overwrite guard** — a target that already holds user data is refused unless
   ``--allow-nonempty-target``: DB = any row in :data:`USER_DATA_TABLES` (rows only
   users/runs create — a freshly migrated DB has none; ``tenants`` is seeded by the
   migrations and so is NOT a signal); objects = any object in the target bucket
   (under ``--target-prefix``) that this mirror did not write (no ``mirror-sha256``
   metadata). Objects the mirror wrote are a resumed run, not user data.

Every function here is pure apart from the injected ``run`` / ``ask`` / client, so the
tests drive them without a cluster, a database or S3.
"""
from __future__ import annotations

import json
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

from psycopg import sql

from _mirror_catalog import ident
from mirror_config import EKS_CONTEXT, eks_kubeconfig

#: Tables whose rows only exist once people used the platform (identity assignments,
#: executions, the audit trail). The migrations create them empty: their inserts into
#: ``audit_events`` derive from existing runs/KB rows, which a fresh DB does not have.
USER_DATA_TABLES = ("public.user_domain_assignments", "public.runs", "public.audit_events")
#: Object metadata key this mirror stamps on every upload (``ci_to_eks_objects``).
META_SHA256 = "mirror-sha256"

NONEMPTY_HINT = ("the mirror TRUNCATEs/overwrites the target — pass --allow-nonempty-target "
                 "only if overwriting it is intended (e.g. resuming this mirror's own run)")


class GuardError(RuntimeError):
    """A write guard refused the target (fail loud, before any write)."""


@dataclass(frozen=True)
class Target:
    context: str
    kubeconfig: str

    @property
    def is_dev(self) -> bool:
        """Today's default target: the dev EKS context in the dev kubeconfig."""
        return (self.context == EKS_CONTEXT
                and Path(self.kubeconfig).expanduser() == Path(eks_kubeconfig()).expanduser())


@dataclass(frozen=True)
class Cluster:
    context: str
    cluster: str
    server: str


def target_from_args(context: str | None, kubeconfig: str | None) -> Target:
    return Target(context or EKS_CONTEXT, str(kubeconfig or eks_kubeconfig()))


def resolve_cluster(target: Target, *, run=None) -> Cluster:
    """The cluster ``target.context`` really points at, read from ``target.kubeconfig``."""
    cmd = ["kubectl", "--kubeconfig", target.kubeconfig, "--context", target.context,
           "config", "view", "--minify", "-o", "json"]
    run = run or subprocess.run
    try:
        proc = run(cmd, capture_output=True, text=True, timeout=30, check=False)
    except (OSError, subprocess.SubprocessError) as exc:
        raise GuardError(f"cannot run kubectl to resolve context {target.context!r} "
                         f"({type(exc).__name__})") from None
    if proc.returncode != 0:
        raise GuardError(f"context {target.context!r} is not in kubeconfig "
                         f"{target.kubeconfig} — refusing")
    try:
        view = json.loads(proc.stdout or "{}")
    except json.JSONDecodeError:
        raise GuardError("kubectl config view returned no JSON — refusing") from None
    contexts, clusters = view.get("contexts") or [], view.get("clusters") or []
    if len(contexts) != 1 or contexts[0].get("name") != target.context:
        raise GuardError(f"kubeconfig resolves to context "
                         f"{[c.get('name') for c in contexts]}, not {target.context!r} — refusing")
    cluster_name = (contexts[0].get("context") or {}).get("cluster") or ""
    match = [c for c in clusters if c.get("name") == cluster_name]
    server = ((match[0].get("cluster") or {}).get("server") or "") if match else ""
    if not cluster_name or not server:
        raise GuardError(f"context {target.context!r} names no cluster with a server — refusing")
    return Cluster(target.context, cluster_name, server)


def confirm_target(target: Target, cluster: Cluster, confirm: str | None, *,
                   ask=input, interactive=None) -> None:
    """Non-dev target: the operator must type the context name (or pass it)."""
    if target.is_dev:
        return
    if confirm is not None:
        if confirm != target.context:
            raise GuardError(f"--confirm-target {confirm!r} does not match --target-context "
                             f"{target.context!r} — refusing")
        return
    interactive = sys.stdin.isatty() if interactive is None else interactive
    if not interactive:
        raise GuardError(f"target {target.context!r} is not the dev cluster — "
                         "non-interactive run needs --confirm-target <context name>")
    typed = ask(f"About to WRITE into cluster {cluster.cluster} ({cluster.server}) via "
                f"context {target.context}. Type the context name to continue: ").strip()
    if typed != target.context:
        raise GuardError("confirmation did not match the target context — refusing")


def cluster_guard(target: Target, confirm: str | None, *, run=None, ask=input,
                  interactive=None) -> Cluster | None:
    """Full cluster guard before a write. Dev default ⇒ ``None`` (today's behaviour)."""
    if target.is_dev:
        return None
    cluster = resolve_cluster(target, run=run)
    confirm_target(target, cluster, confirm, ask=ask, interactive=interactive)
    return cluster


def describe(target: Target, *, run=None) -> str:
    """One line for ``--plan``: context, kubeconfig, resolved cluster or the refusal."""
    if target.is_dev:
        return f"target context {target.context} (dev default — no write guards)"
    try:
        c = resolve_cluster(target, run=run)
    except GuardError as exc:
        return f"target context {target.context}: CLUSTER GUARD WOULD REFUSE — {exc}"
    return (f"target context {target.context} → cluster {c.cluster} ({c.server}); "
            "--apply asks to type the context name (or --confirm-target)")


def db_user_data(conn) -> dict[str, bool]:
    """``{table: has_rows}`` for every :data:`USER_DATA_TABLES` entry present on ``conn``."""
    found = {}
    for name in USER_DATA_TABLES:
        reg = conn.execute("SELECT to_regclass(%s)::text", (name,)).fetchone()[0]
        if reg is None:
            continue
        row = conn.execute(sql.SQL("SELECT EXISTS (SELECT 1 FROM ONLY {})").format(
            ident(*name.split(".", 1)))).fetchone()
        found[name] = bool(row[0])
    return found


def check_db_target(target: Target, conn, allow_nonempty: bool) -> list[str]:
    """Raise unless the target DB is empty of user data (non-dev targets only)."""
    found = db_user_data(conn)
    busy = sorted(t for t, has in found.items() if has)
    if busy and not target.is_dev and not allow_nonempty:
        raise GuardError(f"target DB already holds user data ({', '.join(busy)}) — "
                         + NONEMPTY_HINT)
    return busy


def foreign_objects(client, bucket: str, prefix: str, mirrored_keys, *,
                    limit: int = 1) -> list[str]:
    """Up to ``limit`` keys under ``prefix`` this mirror did not write."""
    out: list[str] = []
    kwargs = {"Bucket": bucket, "Prefix": prefix}
    while True:
        page = client.list_objects_v2(**kwargs)
        for item in page.get("Contents") or []:
            key = item["Key"]
            if key in mirrored_keys:
                meta = client.head_object(Bucket=bucket, Key=key).get("Metadata") or {}
                if meta.get(META_SHA256):
                    continue
            out.append(key)
            if len(out) >= limit:
                return out
        if not page.get("IsTruncated"):
            return out
        kwargs["ContinuationToken"] = page["NextContinuationToken"]


def check_bucket_target(target: Target, client, bucket: str, prefix: str, keys,
                        allow_nonempty: bool) -> int:
    """Raise unless the target bucket holds only this mirror's objects (non-dev only)."""
    if target.is_dev:
        return 0
    foreign = foreign_objects(client, bucket, prefix, keys)
    if foreign and not allow_nonempty:
        raise GuardError(f"target bucket {bucket}/{prefix} already holds objects this mirror "
                         "did not write — " + NONEMPTY_HINT)
    return len(foreign)
