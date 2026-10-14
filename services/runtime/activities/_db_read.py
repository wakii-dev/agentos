"""Shared least-privilege primitives for reads from ``domain.*``."""
from __future__ import annotations

from ._db_write import DOMAIN_SCHEMA, safe_ident

_DOMAIN_READER_ROLE = "domain_reader"


def use_domain_reader_role(connection, store) -> None:
    """Set the read-only role, failing closed when it cannot be applied.

    NOTE (why no savepoint guard, unlike ``use_domain_writer_role``): the writer is
    only ever called INSIDE an open activity transaction, so a savepoint is valid and
    protects a shared Mode-B trial tx. The reader is ALSO called from the catalog API
    route (``routes_dataset.list_dataset_catalog``) on a connection that is not in an
    explicit transaction block, where ``SAVEPOINT`` is a hard error. A plain
    ``SET LOCAL ROLE`` is correct in both contexts and still fails closed on error."""
    row = store._fetchone(
        connection,
        "SELECT 1 AS ok FROM pg_roles WHERE rolname = %s",
        (_DOMAIN_READER_ROLE,),
    )
    if not row:
        raise RuntimeError(
            "domain_reader role is not provisioned; refusing domain data read"
        )
    try:
        store._exec(connection, f"SET LOCAL ROLE {_DOMAIN_READER_ROLE}")
    except Exception as exc:  # noqa: BLE001 — fail closed at this boundary
        raise RuntimeError(
            "unable to activate domain_reader role; refusing domain data read"
        ) from exc


__all__ = ["DOMAIN_SCHEMA", "safe_ident", "use_domain_reader_role"]
