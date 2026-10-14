"""Thin repository modules. Each repo owns a single table and exposes pure CRUD
functions that take a Store-managed connection and return plain dicts.

Created in T5 (S14 Workflow Builder) — `workflow_drafts` is the first one;
follow the same pattern for new tables added in Phase 4B+.
"""
