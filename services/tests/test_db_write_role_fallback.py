from __future__ import annotations

import pytest

from services.runtime.activities._db_write import (
    DomainWriterRoleError,
    use_domain_writer_role,
)


class _RoleStore:
    def __init__(self, switch_error: Exception | None = None):
        self.switch_error = switch_error
        self.executed: list[str] = []

    def _exec(self, _connection, query):
        self.executed.append(query)
        if self.switch_error is not None and query == "SET LOCAL ROLE domain_writer":
            raise self.switch_error


def test_writer_role_missing_fails_closed_without_ambient_role_fallback():
    store = _RoleStore(RuntimeError('role "domain_writer" does not exist'))

    with pytest.raises(DomainWriterRoleError, match="activate"):
        use_domain_writer_role(object(), store)
    assert store.executed == [
        "SAVEPOINT domain_writer_role_switch",
        "SET LOCAL ROLE domain_writer",
        "ROLLBACK TO SAVEPOINT domain_writer_role_switch",
        "RELEASE SAVEPOINT domain_writer_role_switch",
    ]


def test_writer_role_is_activated_when_current_user_can_assume_it():
    store = _RoleStore()

    assert use_domain_writer_role(object(), store) is True
    assert store.executed == [
        "SAVEPOINT domain_writer_role_switch",
        "SET LOCAL ROLE domain_writer",
        "RELEASE SAVEPOINT domain_writer_role_switch",
    ]


def test_writer_role_switch_race_rolls_back_savepoint_and_raises():
    store = _RoleStore(PermissionError("grant changed before role switch"))

    with pytest.raises(DomainWriterRoleError, match="activate"):
        use_domain_writer_role(object(), store)
    assert store.executed == [
        "SAVEPOINT domain_writer_role_switch",
        "SET LOCAL ROLE domain_writer",
        "ROLLBACK TO SAVEPOINT domain_writer_role_switch",
        "RELEASE SAVEPOINT domain_writer_role_switch",
    ]
