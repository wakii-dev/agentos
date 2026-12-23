"""One declaration per foreign key, rendered two ways (TD-0386).

The owning DDL module declares each FK ONCE as an :class:`Fk` and uses it twice:

* :meth:`Fk.inline` — the column fragment inside its ``CREATE TABLE`` (a fresh
  database gets a VALID constraint the moment the table exists);
* :meth:`Fk.ensure` — an idempotent ``DO`` block, placed right after that CREATE,
  for databases whose table predates the FK (``CREATE TABLE IF NOT EXISTS`` is a
  no-op there).

What ``ensure`` does on such a database replaces the deleted
``audit_core_fk`` module, which counted orphans and SKIPPED the FK when it found
any — a silent gap that left new writes unprotected too. Here the constraint ALWAYS
lands: it is added ``NOT VALID`` (enforced for every new/updated row at once) and
then validated. If legacy orphans block the VALIDATE, the constraint stays in place
``NOT VALID`` and a WARNING names it — degrade-to-resolvable: the orphans are
findable through ``pg_constraint.convalidated = false``, and a later boot validates
it once they are reconciled. No other error is caught.

Values are code-controlled identifiers, never user input, so interpolation into DDL
is safe (and unavoidable — DDL cannot be parameterised).
"""
from __future__ import annotations

from typing import NamedTuple


class Fk(NamedTuple):
    """``table.column → references`` with an explicit name and ON DELETE action."""

    name: str
    table: str
    column: str
    references: str  # e.g. "runs(run_id)"
    on_delete: str = "NO ACTION"

    def _target(self) -> str:
        return f"REFERENCES {self.references} ON DELETE {self.on_delete}"

    def inline(self) -> str:
        """Column-constraint fragment for ``CREATE TABLE`` (after the column type)."""
        return f"CONSTRAINT {self.name} {self._target()}"

    def ensure(self) -> str:
        """Idempotent add-if-missing for an existing table (see module docstring)."""
        return f"""
        DO $$ BEGIN
            IF NOT EXISTS (SELECT 1 FROM pg_constraint
                           WHERE conname = '{self.name}'
                             AND conrelid = '{self.table}'::regclass) THEN
                ALTER TABLE {self.table} ADD CONSTRAINT {self.name}
                    FOREIGN KEY ({self.column}) {self._target()} NOT VALID;
            END IF;
            IF EXISTS (SELECT 1 FROM pg_constraint
                       WHERE conname = '{self.name}'
                         AND conrelid = '{self.table}'::regclass
                         AND NOT convalidated) THEN
                BEGIN
                    ALTER TABLE {self.table} VALIDATE CONSTRAINT {self.name};
                EXCEPTION WHEN foreign_key_violation THEN
                    RAISE WARNING '% stays NOT VALID: legacy rows in %.% reference a '
                        'missing parent — reconcile them; the next migrate validates it',
                        '{self.name}', '{self.table}', '{self.column}';
                END;
            END IF;
        END $$
        """


__all__ = ["Fk"]
