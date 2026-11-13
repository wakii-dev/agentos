"""Skills — the versioned unit of taught work (T-27 / T-31).

A **skill** is what v2 called a node spec: one piece of deterministic
work, owned by a person, versioned, published into a catalog and referenced by
workflows as ``skill_id@version`` (SDD ch.1 §1.5). It is NOT a persona — personas
live only on ``workers.display_name`` (spec D-4b).

Design rules this package follows (rules.md §0, §3, §13):

* **No new store singleton.** Every function takes the ONE ``PgStore`` the API/worker
  already own (``services.api.app.get_store()`` / ``store_boot``) and uses its
  ``_conn/_exec/_fetchone/_fetchall/_json/_row/audit`` helpers. That keeps a single
  connection path, a single audit path, and leaves no DSN-cached global for the
  per-test DB clone fixture to go stale against.
* **No DDL here.** ``skills`` / ``skill_versions`` / ``upgrade_proposals`` /
  ``skill_recordings`` / ``skill_recording_versions`` are created by
  ``services/runtime/migrations/_core_ddl_{workforce,lifecycle}.py``. A missing
  column is an INTEGRATION REQUEST, never a second migration.
* **No draft column invented.** A spec capture is a ``skill_versions`` row
  (``POST /skills/{id}/versions`` per the contract); "published" is expressed by
  ``skills.status`` + ``skills.current_version_id``. An edit therefore cannot
  mutate a version a run is pinned to.
* **Fail-loud at the boundary.** Unknown skill → ``SkillNotFound`` (route → 404);
  an illegal lifecycle move or an unmet gate → ``SkillConflict`` (route → 409);
  a bad spec/field → ``SkillValidationError`` (route → 422). Nothing degrades
  silently into a wrong state.
"""
from __future__ import annotations


class SkillError(Exception):
    """Base class for every skill-domain failure."""


class SkillNotFound(SkillError):
    """No such skill / version in the caller's scope (route → 404)."""


class SkillConflict(SkillError):
    """The request violates a state invariant — illegal transition, closed gate,
    still-referenced archive (route → 409)."""


class SkillValidationError(SkillError):
    """A field or the skill spec failed validation (route → 422)."""

    def __init__(self, message: str, errors: list[dict] | None = None) -> None:
        super().__init__(message)
        self.errors = errors or []


class SkillApprovalRequired(SkillError):
    """Publishing this skill at this scope needs an approver (route → 403).

    Raised, not silently downgraded to a narrower scope: the person must learn
    that department/tenant sharing (or an L3+ delegation level) is an approval
    decision, which is the governance gate of SDD §1.4, not a preference.
    """


__all__ = [
    "SkillApprovalRequired",
    "SkillConflict",
    "SkillError",
    "SkillNotFound",
    "SkillValidationError",
]
