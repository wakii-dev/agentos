"""``comment_staleness`` operation — WF-W1-03 stale-ticket selection (issue #1751).

Deterministic Validation/Context step (spec ams-w1-03-stale-comment-remind). From AMS
tickets — each row carries its ``comments[]`` and the ``assignee`` / ``monitor`` /
``reporter`` usernames — keep ONLY the tickets whose last VALID comment is older than
``stale_hours`` hours, and attach:

- ``branch``              — 1..4, the routing rule the last valid comment matched (R-5);
- ``mention_usernames``   — the people to @mention (list of Jira usernames);
- ``last_comment_hours``  — hours from that comment's ``created`` to ``now``;
- ``last_comment_author`` — its author (audit).

No wall-clock and no LLM (G0: the logic that decides a ticket is deterministic). ``now``
is a PARAM (the run's frozen ``_param_clock`` instant, ``run_param_check.clock_of``), so a
re-run on the same clock gives the same answer and a test injects a fixed instant.

Newest human comment (R-2/R-4, OQ-7b): the comment with the greatest ``created`` that is
neither authored by ``bot_username`` nor this workflow's own reminder text — else one
reminder would reset the 24h clock forever.

Ack (R-3, OQ-5=A / OQ-6): a comment is an ack when ``len(body) <= max_len`` AND its
accent-folded, lower-cased text contains one of ``ack_keywords`` (with or without a
``[~user]`` tag). A comment longer than ``max_len``, or short but matching no keyword, is an
ordinary comment. What an ack DOES depends on the param ``ack_stops_reminder`` — a published
skill version is immutable, so each behaviour is its own version (GitLab #1995):

- ``False`` (default; ``comment_staleness@1.0.x`` – ``1.2.0``) — an ack is SKIPPED when picking
  the newest valid comment: staleness is measured from the newest NON-ack human comment, and
  a ticket whose human comments are all acks is dropped.
- ``True`` (``comment_staleness@1.3.0``, OQ-10) — an ack is a normal candidate; when it is
  the NEWEST human comment the ticket is NOT reminded until a newer human comment arrives
  (an ack older than the newest comment has no effect).

Branch routing on the last valid comment's mentions (``[~username]``, matched by
USERNAME not display name — OQ-3), against the ticket's own {assignee, monitor, reporter}:

  1. tags the Assignee                         → mention {assignee}
  2. tags Monitor and/or Reporter (no outsider,
     no assignee)                              → mention those tagged
  3. tags at least one person OUTSIDE the set  → mention everyone tagged (OQ-3c)
  4. tags nobody                               → mention {monitor, assignee};
     missing monitor ⇒ reporter replaces it; missing assignee ⇒ only the other.

Fail-closed (raises :class:`OperationError`): non-DataFrame input; missing/empty ``now``;
an unparseable ``now``; a ``comments`` cell that is not a list.
"""

from __future__ import annotations

import datetime as dt
import logging
import re
import unicodedata
from collections.abc import Callable

import pandas as pd

from .base import OpContext, OperationError, register

logger = logging.getLogger(__name__)

#: ``[~username]`` Jira Server mention. Username = the part after ``~``, up to the ``]``.
_MENTION = re.compile(r"\[~([^\]]+)\]")

_OUT_COLUMNS = ["branch", "mention_usernames", "mention_text", "comment_body",
                "last_comment_hours", "last_comment_author"]


def _fold(text: str) -> str:
    """Lower-case + strip Vietnamese diacritics (OQ-6) for ack matching."""
    decomposed = unicodedata.normalize("NFD", text.lower())
    no_marks = "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn")
    # đ/Đ carry no combining mark; normalise explicitly.
    return no_marks.replace("đ", "d")


def _parse_instant(value: object, *, field: str) -> dt.datetime:
    if not isinstance(value, str) or not value.strip():
        raise OperationError(f"comment_staleness: {field} must be a non-empty ISO string",
                             kind="comment_staleness")
    try:
        parsed = dt.datetime.fromisoformat(value.strip())
    except ValueError as exc:
        raise OperationError(f"comment_staleness: {field} {value!r} is not ISO 8601: {exc}",
                             kind="comment_staleness") from exc
    if parsed.tzinfo is None:
        raise OperationError(f"comment_staleness: {field} {value!r} needs a timezone offset",
                             kind="comment_staleness")
    return parsed


def _resolve_now(now_param: object, ctx: OpContext) -> dt.datetime:
    """The run instant to measure staleness against. An explicit ``now`` param (a test or a
    deliberate override) wins; otherwise the run's FROZEN parameter clock
    (``run_param_check.clock_of`` — the same deterministic source ``transform``'s
    ``run_date`` uses), so a re-run / retry on the same clock gives the same answer and the
    op never reads the wall clock. Fail-loud when neither is available."""
    if now_param is not None and str(now_param).strip():
        return _parse_instant(now_param, field="now")
    from services.runtime.run_param_check import (
        PARAM_CLOCK_KEY, ParamClockInvalid, clock_of,
    )
    try:
        at, _zone = clock_of((ctx.extra or {}).get("run_inputs"))
    except ParamClockInvalid as exc:
        raise OperationError(f"comment_staleness now: {exc}", kind="comment_staleness") from exc
    if at is None:
        raise OperationError(
            f"comment_staleness needs the run's frozen clock ({PARAM_CLOCK_KEY}) or an "
            "explicit now param, and this run has neither", kind="comment_staleness")
    return at


def _is_ack(body: str, folded_keywords: list[str], max_len: int) -> bool:
    """A short acknowledgement to skip: ``len <= max_len`` AND matches an ack phrase."""
    if len(body) > max_len:
        return False
    folded = _fold(body)
    return any(kw and kw in folded for kw in folded_keywords)


#: This workflow's OWN reminder, recognised by its TEXT (accent-folded ``_BRANCH_TEMPLATE``
#: core "Ticket <key> đã hơn <age> chưa có trao đổi mới"), not by its author: since
#: ``item_actor_pat`` (spec ams-w1-03-monitor-pat-auto) the reminder is written AS the
#: ticket's Monitor, so ``bot_username`` alone no longer catches it — counting it would
#: reset the clock and re-remind every cycle (every 5 minutes on a test cadence).
_OWN_REMINDER = re.compile(r"ticket \S+ da hon .{1,24}? chua co trao doi moi")


def _is_own_reminder(body: str) -> bool:
    return bool(_OWN_REMINDER.search(_fold(body)))


def _pick_last_human(comments: list, *, bot_username: str,
                     skip_body: Callable[[str], bool] | None = None) -> dict | None:
    """The newest comment written by a person: not the bot's and not this workflow's own
    reminder (whoever it is attributed to — OQ-7b). ``skip_body`` additionally drops a
    comment by its body — the caller passes the ack predicate when acks are skipped
    (``ack_stops_reminder`` false); ``None`` keeps acks as candidates, and whether the
    newest one is an ack is then the caller's decision (R-3, OQ-10). ``None`` if there is
    no human comment."""
    candidates: list[tuple[dt.datetime, dict]] = []
    for c in comments:
        if not isinstance(c, dict):
            continue
        author = _username(c, "author") or ""
        if bot_username and author == bot_username:  # OQ-7b: bot never counts
            continue
        body = str(c.get("body") or "")
        if _is_own_reminder(body):  # our reminder, even when written AS the Monitor
            continue
        if skip_body is not None and skip_body(body):  # ack skipped (ack_stops_reminder off)
            continue
        created = _parse_instant(c.get("created"), field="comment.created")
        candidates.append((created, c))
    if not candidates:
        return None
    # Newest by created; stable on ties by original order (max keeps the first max).
    return max(candidates, key=lambda pair: pair[0])[1]


def _route(tagged: list[str], *, assignee: str | None, monitor: str | None,
           reporter: str | None) -> tuple[int, list[str]]:
    """The branch (1..4) + the usernames to mention for one ticket (R-5, OQ-3/3c/4)."""
    if not tagged:  # branch 4 — nobody tagged
        people = [monitor or reporter, assignee]
        mentions = [p for p in people if p]
        return 4, _dedup(mentions)

    in_set = {u for u in (assignee, monitor, reporter) if u}
    tags = _dedup(tagged)
    if any(t not in in_set for t in tags):  # branch 3 — an outsider is tagged
        return 3, tags
    if assignee and assignee in tags and not (set(tags) - {assignee}):  # branch 1 — only assignee
        return 1, [assignee]
    return 2, tags  # branch 2 — monitor/reporter (and no outsider, not the lone assignee)


#: Câu nhắc theo nhánh (R-6, template tất định). {m} = chuỗi mention, {key} = mã ticket.
_BRANCH_TEMPLATE: dict[int, str] = {
    1: ("{m} Ticket {key} đã hơn {age} chưa có trao đổi mới. Nhờ anh/chị kiểm tra và "
        "cập nhật lại thông tin xử lý lên ticket giúp em ạ. Em cảm ơn anh/chị."),
    2: ("{m} Ticket {key} đã hơn {age} chưa có trao đổi mới. Nhờ anh/chị kiểm tra và "
        "phản hồi tiếp để dự án có đủ thông tin xử lý ticket ạ. Em cảm ơn anh/chị."),
    3: ("{m} Ticket {key} đã hơn {age} chưa có trao đổi mới. Nhờ anh/chị kiểm tra và "
        "phản hồi tiếp để dự án có đủ thông tin xử lý ticket ạ. Em cảm ơn anh/chị."),
    4: ("{m} Ticket {key} đã hơn {age} chưa có trao đổi mới. Nhờ anh/chị kiểm tra lại "
        "thông tin báo lỗi và cập nhật thông tin xử lý lên ticket giúp em ạ. Em cảm ơn anh/chị."),
}


def _mention_text(mentions: list[str]) -> str:
    """``[~a] [~b]`` — the Jira Server mention prefix for every person to tag."""
    return " ".join(f"[~{u}]" for u in mentions)


def _age_label(stale_hours: float) -> str:
    """``24 giờ`` / ``5 phút`` — the threshold the reminder states, so a test cadence
    (``test_stale_hours``) never writes "24 giờ" on a ticket silent for 5 minutes."""
    if stale_hours >= 1:
        return f"{stale_hours:g} giờ"
    return f"{max(1, round(stale_hours * 60))} phút"


def _comment_body(branch: int, mentions: list[str], key: str, stale_hours: float = 24) -> str:
    """The deterministic reminder text for one ticket (R-6, template per branch)."""
    return _BRANCH_TEMPLATE[branch].format(m=_mention_text(mentions), key=key,
                                           age=_age_label(stale_hours))


def _dedup(items: list[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for it in items:
        if it and it not in seen:
            seen.add(it)
            out.append(it)
    return out


def _resolve_summary_matcher(params: dict):
    """A ``ticket_dict -> bool`` summary-prefix filter, or ``None`` (no filter).

    An explicit ``summary_prefixes`` param (a test, or a deliberate override) wins;
    otherwise the platform config ``get_ticket_poll_summary_prefixes`` — the SAME source
    the ticket poller uses (GitLab #1752), so a TEST/UAT env that sets
    ``AGENTOS_TICKET_POLL_SUMMARY_PREFIXES`` filters W1-03 exactly like W1-01, and PROD
    (unset) applies NO filter — the default behaviour is unchanged (every ticket)."""
    from services.runtime.triggers.ticket_query import summary_prefix_matcher

    raw = params.get("summary_prefixes")
    if raw is None:
        from services.api.config_tunables import get_ticket_poll_summary_prefixes
        prefixes = get_ticket_poll_summary_prefixes()
    elif isinstance(raw, (list, tuple)):
        prefixes = tuple(str(p).strip() for p in raw if str(p).strip())
    else:
        prefixes = tuple(p.strip() for p in str(raw).split(",") if p.strip())
    return summary_prefix_matcher(prefixes)


def _stale_hours(params: dict) -> float:
    """``stale_hours`` (default 24), or ``test_stale_hours`` in a test environment
    (``config_tunables.is_test_ticket_env`` — the same signal as the summary filter, spec
    ams-w1-03-monitor-pat-auto R-9). Prod/dev never see the test threshold."""
    from services.api.config_tunables import is_test_ticket_env

    test = params.get("test_stale_hours")
    if test is not None and is_test_ticket_env():
        return float(test)
    return float(params.get("stale_hours", 24))


@register("comment_staleness")
async def execute(params: dict, data, ctx: OpContext) -> pd.DataFrame:
    if not isinstance(data, pd.DataFrame):
        raise OperationError(
            f"comment_staleness expects a DataFrame, got {type(data).__name__}",
            kind="comment_staleness")

    now = _resolve_now(params.get("now"), ctx)
    stale_hours = _stale_hours(params)
    max_len = int(params.get("max_len", 100))
    bot_username = str(params.get("bot_username") or "")
    keywords = params.get("ack_keywords") or []
    if not isinstance(keywords, (list, tuple)):
        raise OperationError("comment_staleness: ack_keywords must be a list",
                             kind="comment_staleness")
    folded_keywords = [_fold(str(k)) for k in keywords if str(k).strip()]
    ack_stops = params.get("ack_stops_reminder", False)
    if not isinstance(ack_stops, bool):
        raise OperationError("comment_staleness: ack_stops_reminder must be a boolean",
                             kind="comment_staleness")
    summary_matcher = _resolve_summary_matcher(params)

    def is_ack(body: str) -> bool:
        return _is_ack(body, folded_keywords, max_len)

    rows: list[dict] = []
    acked: list[str] = []
    for record in data.to_dict(orient="records"):
        # Test/UAT safety (GitLab #1752): with a summary-prefix filter configured, only
        # tickets opened for testing ([AI TEST] …) pass; PROD (no config) ⇒ matcher is
        # None ⇒ every ticket passes — system behaviour unchanged.
        if summary_matcher is not None and not summary_matcher(record):
            continue
        comments = record.get("comments")
        if comments is None:
            comments = []
        if not isinstance(comments, (list, tuple)):
            raise OperationError(
                f"comment_staleness: ticket {record.get('key')!r} comments must be a list, "
                f"got {type(comments).__name__}", kind="comment_staleness")

        last = _pick_last_human(list(comments), bot_username=bot_username,
                                skip_body=None if ack_stops else is_ack)
        if last is None:  # R-2: no (valid) human comment ⇒ not in list
            continue
        if ack_stops and is_ack(str(last.get("body") or "")):
            # R-3 / OQ-10: the newest human comment is an ack ⇒ stop reminding until a
            # newer human comment arrives (stateless: re-decided every run).
            acked.append(str(record.get("key") or ""))
            continue

        created = _parse_instant(last.get("created"), field="comment.created")
        hours = (now - created).total_seconds() / 3600.0
        if hours <= stale_hours:  # R-4: not stale yet
            continue

        tagged = _dedup(_MENTION.findall(str(last.get("body") or "")))
        branch, mentions = _route(
            tagged,
            assignee=_username(record, "assignee"),
            monitor=_username(record, "monitor"),
            reporter=_username(record, "reporter"),
        )
        if not mentions:  # no one resolvable to mention ⇒ cannot remind; skip, don't guess
            continue

        rows.append({
            **record,
            "branch": branch,
            "mention_usernames": mentions,
            "mention_text": _mention_text(mentions),
            "comment_body": _comment_body(branch, mentions, str(record.get("key") or ""),
                                          stale_hours),
            "last_comment_hours": round(hours, 4),
            "last_comment_author": _username(last, "author") or "",
        })

    if acked:
        logger.info("comment_staleness: %d ticket(s) stopped by ack: %s",
                    len(acked), ", ".join(acked))
    if not rows:
        base_cols = list(data.columns)
        return pd.DataFrame(columns=base_cols + [c for c in _OUT_COLUMNS if c not in base_cols])
    return pd.DataFrame(rows)


def _clean(value: object) -> str | None:
    """A username or ``None`` (empty / missing / pandas NaN all collapse to None)."""
    if value is None:
        return None
    if isinstance(value, float) and pd.isna(value):
        return None
    text = str(value).strip()
    return text or None


def _username(row: dict, field: str) -> str | None:
    """The Jira USERNAME of ``row[field]``: ``<field>_name`` when the row carries it (the
    aegis ``jira_get_issue`` contract: ``assignee`` = display name, ``assignee_name`` =
    username), else ``field`` itself. A mention ``[~x]`` and the routing compare
    usernames (OQ-3); a display name tags no one (GitLab #1822)."""
    return _clean(row.get(f"{field}_name")) or _clean(row.get(field))
