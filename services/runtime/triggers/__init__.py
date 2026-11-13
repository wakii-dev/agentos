"""Runs the platform starts on its own: ticket triggers and workflow handoffs.

Harness component (rules.md §0): **Orchestration** (the poll schedule, the child
dispatch) + **Governance** (who the run acts for, may that person run the target,
readiness of the target's credentials) + **Validation** (the target's declared
inputs, fail-loud).

Not a trigger engine (spec digital-worker-factory §Autonomous Decisions): a ticket
trigger is a Temporal Schedule on :class:`~.workflows.TicketPollWorkflow` plus the
``trigger_cursor`` row; a handoff is one step type. Both mint their run through ONE
exactly-once door, :func:`~.spawn.mint_spawned_run`, and dispatch through ONE
workflow-side helper, :func:`~.workflows.dispatch_spawned`.

Modules:
  * ``spawn``          — the ``run_spawns`` ledger (claim → run row → dispatched).
  * ``targets``        — target workflow checks shared by ticket and handoff.
  * ``ticket_poll``    — trigger registration + the ``poll_ticket_trigger`` activity.
  * ``ticket_query``   — tool-schema driven poll arguments and item extraction.
  * ``ticket_schedule``— the Temporal Schedule for a ticket trigger.
  * ``workflows``      — ``TicketPollWorkflow``, ``CredentialExpiryWorkflow`` + ``dispatch_spawned``.
  * ``daily_jobs``     — daily platform jobs (owner-credential expiry/reminder), once per day.
"""
