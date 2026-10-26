"""Per-item semantics of a map step (spec ``cowork-sheet-row-enrich`` H6, OQ-2 / OQ-6;
ADR-0090 amendment 2026-10-25). Split out of ``map_step`` for its size budget (rules
§6.2; ``map_step`` is pinned ≤ 500 LOC by ``test_teach_rec_pb_map``).

Harness (rules §0): **Orchestration** (how one map expands, how a failed item ends) +
**Validation** (a row the expansion refuses never reaches a machine). Here:

1. **Compile** of a map's item config — ``over`` is a param set (unchanged) OR a run
   input column ``{"input": <run input>, "column": <header>, "key": "sheet_row"}``
   (rows read at run start by ``workflow_param_sets_store.input_rows``); an input-fed
   map defaults to ``login_policy = shared`` (one person, one sign-in).
2. **Expand** of ONE map into its children + ``map_collect`` step (``expand_one``,
   called by ``map_step.expand_steps``). Every skill child gets ``_map_row = {row_key,
   values}``. Row ceiling = the caller's ``max_rows`` (``AGENTOS_MAP_MAX_ROWS``).
3. **``on_item_error = "collect"``** — a failed child (device or skill) does not fail
   the run (:func:`collect_child`): it is recorded as ``{map_item_failed: True,
   reason}``, a skill child whose device child failed is not run, and
   ``map_step.collect`` emits a one-row failure table for that row. ``"fail"`` (the
   default) is unchanged.
4. **Terminal status** (:func:`terminal_status`) — ``partially_failed`` when ≥ 1 part
   failed and ≥ 1 succeeded, ``failed`` when every part failed.
5. **R-6 / R-9 (stage 4)** — rows of one link read once (:func:`dedupe_rows`: rows whose
   links are equal after :func:`link_identity` share the first row's machine job, each
   still gets its own frame); only some rows (:func:`only_rows`, run input
   :data:`ONLY_ROWS_INPUT` — "Thử lại các dòng lỗi"); the replay job's ``tab`` / ``pace``
   from the body's reader profile (:func:`job_options_of`); and the **breaker**: in
   collect mode, ``breaker`` = K consecutive rows ending failed ⇒ every later row is a
   failed row :data:`PAUSED_REASON` with no machine job (:func:`collect_child`). The
   device child of row j depends on the skill child of row j-c as well, so the K rows
   before it are decided when it starts (deterministic, replay-safe).

Module-level imports are stdlib + ``map_step`` (itself stdlib-only) — this module is
imported lazily inside the Temporal workflow sandbox by ``map_step.run_map_item``;
``temporalio`` / ``session_resume`` / ``device_step`` are imported inside functions.
"""
from __future__ import annotations

import copy
import re
from typing import Any, Awaitable, Callable

from .map_step import (
    DEFAULT_MAX_ROWS, DEVICE_DEFAULT_CONCURRENCY, FAILED_KEY, ITEM_ERROR_KEY, ITEM_SOURCE_KEY,
    LOGIN_FRESH, LOGIN_POLICIES, LOGIN_SHARED, MAP_COLLECT_KIND, MAP_STEP_TYPE,
    ON_ITEM_ERROR_COLLECT, ON_ITEM_ERROR_FAIL, _PARAM_SET_ID, MapStepError, _wire_value,
    child_step_id, default_profile, isolated_profile, profile_key, read_failure,
)

ON_ITEM_ERRORS = frozenset({ON_ITEM_ERROR_FAIL, ON_ITEM_ERROR_COLLECT})
#: ``data.over.key`` of an input-fed map: ``row_key`` = ``r<excel row>`` (H5 ``link_rows``).
KEY_SHEET_ROW = "sheet_row"
#: Skill-child input naming its row (H4 reads ``__row_key`` / ``__url`` from it).
MAP_ROW_INPUT = "_map_row"
STATUS_PARTIAL = "partially_failed"
STATUS_FAILED = "failed"
#: Row key of the earlier row whose machine job this row reuses (same link).
DEVICE_OF_KEY = "device_of"
#: Device-child marker ``{"after": K, "prior": [skill child ids of the K rows before]}``.
BREAKER_KEY = "map_breaker"
#: Reason of a row the breaker did not dispatch (K consecutive rows failed before it).
PAUSED_REASON = "paused_after_failures"
#: Run input ``{<map step id>: [row_key, …]}``: an input-fed map dispatches ONLY these
#: rows; the others are neither read nor rewritten (R-9 retry of the failed rows).
ONLY_ROWS_INPUT = "_map_only_rows"
_CODE = re.compile(r"^[a-z][a-z0-9_]{1,63}$")


# ── 1. compile ───────────────────────────────────────────────────────────────

def compile_item_config(map_id: str, data: dict) -> dict:
    """``{"over": …, "on_item_error": …}`` (+ ``login_policy`` for an input-fed map) of
    a compiled map, from the graph node's ``data``. Fail-loud on a malformed ``over``:
    a map names a param set OR a run input column, never both."""
    def bad(msg: str) -> MapStepError:
        return MapStepError(f"map {map_id!r}: {msg}")

    over = data.get("over") or {}
    over = over if isinstance(over, dict) else {}
    on_error = data.get("on_item_error", ON_ITEM_ERROR_FAIL)
    if on_error not in ON_ITEM_ERRORS:
        raise bad("on_item_error must be 'fail' or 'collect'")
    if "input" not in over:
        param_set_id = over.get("param_set_id")
        if param_set_id is not None and not (
                isinstance(param_set_id, str) and _PARAM_SET_ID.match(param_set_id)):
            raise bad(f"over.param_set_id {param_set_id!r} is not wps_…")
        return {"over": {"param_set_id": param_set_id}, "on_item_error": on_error}
    name, column = over.get("input"), over.get("column")
    if over.get("param_set_id") is not None:
        raise bad("over names both a param set and a run input")
    if not (isinstance(name, str) and name.strip() and isinstance(column, str)
            and column.strip()):
        raise bad("over.input and over.column must name a run input and a header")
    if over.get("key", KEY_SHEET_ROW) != KEY_SHEET_ROW:
        raise bad(f"over.key must be {KEY_SHEET_ROW!r}")
    login = data.get("login_policy") or LOGIN_SHARED
    if login not in LOGIN_POLICIES:
        raise bad(f"unknown login_policy {login!r}")
    return {"over": {"input": name, "column": column, "key": KEY_SHEET_ROW},
            "on_item_error": on_error, "login_policy": login}


# ── 2. expand (run start, inside the load activity) ──────────────────────────

def link_identity(url: str) -> str:
    """The link two rows share when they would read the same page: fragment dropped,
    trailing ``/`` of the path dropped, scheme + host lowercased (path/query kept)."""
    from urllib.parse import urlsplit, urlunsplit

    parts = urlsplit(url.strip())
    return urlunsplit((parts.scheme.lower(), parts.netloc.lower(), parts.path.rstrip("/"),
                       parts.query, ""))


def dedupe_rows(rows: list[dict]) -> list[dict]:
    """``rows`` with :data:`DEVICE_OF_KEY` on every runnable row whose link equals an
    earlier runnable row's (:func:`link_identity`) — one machine job per link."""
    first: dict[str, str] = {}
    out: list[dict] = []
    for row in rows:
        url = row.get("url")
        if row.get("error") or not isinstance(url, str) or not url.strip():
            out.append(row)
            continue
        ident = link_identity(url)
        if ident in first:
            out.append({**row, DEVICE_OF_KEY: first[ident]})
        else:
            first[ident] = row["row_key"]
            out.append(row)
    return out


def only_rows(rows: list[dict], run_inputs: dict, mid: str) -> list[dict]:
    """The rows of map ``mid`` the run asked for (:data:`ONLY_ROWS_INPUT`), in file
    order; no entry for ``mid`` ⇒ every row. Fail-loud on a malformed list or a key the
    file does not have (a retry must never silently re-run a different row)."""
    wanted_all = (run_inputs or {}).get(ONLY_ROWS_INPUT)
    if wanted_all is None:
        return rows
    wanted = wanted_all.get(mid) if isinstance(wanted_all, dict) else ()
    if wanted is None:
        return rows
    if not isinstance(wanted, list) or not all(isinstance(k, str) and k for k in wanted):
        raise MapStepError(f"map {mid!r}: {ONLY_ROWS_INPUT} phải là danh sách mã dòng",
                           "map_only_rows_invalid")
    unknown = sorted(set(wanted) - {r["row_key"] for r in rows})
    if unknown:
        raise MapStepError(f"map {mid!r}: tệp không có các dòng {unknown[:5]}",
                           "map_only_rows_unknown")
    keep = set(wanted)
    return [r for r in rows if r["row_key"] in keep]


def job_options_of(cfg: dict) -> dict:
    """``tab`` / ``pace`` for every machine job of a map whose body reads pages with a
    reader profile (``fetch.params.page_reader``) — the profile's ``fetch`` block
    (``page_readers.job_options``); no reader ⇒ ``{}``. An unknown profile fails loud."""
    spec = ((((cfg.get("body") or {}).get("skill") or {}).get("config") or {})
            .get("skill_spec") or {})
    readers = sorted({str((op.get("params") or {})["page_reader"])
                      for op in spec.get("operations") or [] if isinstance(op, dict)
                      and isinstance((op.get("params") or {}).get("page_reader"), str)})
    if not readers:
        return {}
    from services.runtime import page_readers

    try:
        return page_readers.job_options(page_readers.load_profile(readers[0]))
    except (KeyError, ValueError) as exc:
        raise MapStepError(f"hồ sơ đọc trang {readers[0]!r} không dùng được: {exc}",
                           "map_reader_unknown") from exc


def expand_one(step: dict, param_set: dict, *, tenant_id: str, workflow_id: str,
               profile_scope: str | None = None, max_rows: int = DEFAULT_MAX_ROWS,
               breaker: int = 0) -> tuple[list[dict], list[dict]]:
    """One map → ``([device/skill children…, map_collect], items)``. ``param_set`` is
    an active param set or the input-fed rows (same shape; an input row may carry
    ``url``, :data:`DEVICE_OF_KEY` and, in collect mode, ``error`` = a row refused
    before any machine job). ``breaker`` > 0 arms the collect-mode breaker."""
    from services.runtime.ai.device_step import DEVICE_OBJECT_KEY_INPUT

    mid = step["id"]
    cfg = step.get("map") or {}
    rows = param_set.get("rows")
    if not isinstance(rows, list) or not rows:
        raise MapStepError(f"map {mid!r}: the parameter list is empty — add at least one row",
                           "map_rows_empty")
    if len(rows) > max_rows:
        raise MapStepError(f"map {mid!r}: {len(rows)} dòng vượt giới hạn {max_rows} dòng "
                           "mỗi lượt chạy — hãy tách bớt", "map_rows_over_limit")
    collect_mode = cfg.get("on_item_error") == ON_ITEM_ERROR_COLLECT
    login = param_set.get("login_policy") or LOGIN_FRESH
    if login not in LOGIN_POLICIES:
        raise MapStepError(f"map {mid!r}: unknown login_policy {login!r}")
    device_t, skill_t = cfg["body"]["device"], cfg["body"]["skill"]
    concurrency = int(cfg.get("concurrency") or DEVICE_DEFAULT_CONCURRENCY)
    upstream = list(step.get("depends_on") or [])
    total = len(rows)
    options = job_options_of(cfg)
    breaker = breaker if collect_mode and breaker > 0 else 0
    children: list[dict] = []
    items: list[dict] = []
    seen_keys: set[str] = set()
    made: list[tuple[str, str]] = []  # (device id, skill id) of rows with their own job
    owner: dict[str, str] = {}        # row_key → the device child that reads its link
    for i, row in enumerate(rows):
        row_key, label = row.get("row_key"), row.get("label")
        if not isinstance(row_key, str) or not row_key or row_key in seen_keys:
            raise MapStepError(f"map {mid!r}: row {i} has a missing or repeated row_key")
        seen_keys.add(row_key)
        label = label if isinstance(label, str) and label else row_key
        dev_id = child_step_id(device_t["id"], i)
        skill_id = child_step_id(skill_t["id"], i)
        url = {"url": row["url"]} if row.get("url") else {}
        if row.get("error"):  # refused at expansion: a failed row, no machine job
            if not collect_mode:
                raise MapStepError(f"map {mid!r}: row {label!r}: {row['error']}", row["error"])
            items.append({"index": i, "row_key": row_key, "row_label": label, **url,
                          "step_id": skill_id, "device_step_id": None, "error": row["error"]})
            continue
        shared = owner.get(row.get(DEVICE_OF_KEY) or "") if login == LOGIN_SHARED else None
        if shared is None:
            device = _device_child(device_t, row, dev_id, label, mid=mid, index=i,
                                   total=total, login=login, options=options,
                                   profile=(tenant_id, profile_scope or workflow_id))
            j = len(made)
            device_deps = upstream + ([made[j - concurrency][0]] if j >= concurrency else [])
            if breaker:  # the rows before are decided when this one starts
                device_deps += [made[j - concurrency][1]] if j >= concurrency else []
                prior = [sid for _dev, sid in made[max(0, j - breaker):j]]
                if len(prior) == breaker:
                    device[BREAKER_KEY] = {"after": breaker, "prior": prior}
            if device_deps:
                device["depends_on"] = device_deps
            owner[row_key] = dev_id
            made.append((dev_id, skill_id))
            children.append(device)
        else:  # same link as an earlier row: its frame comes from that row's page
            dev_id = shared
        skill = copy.deepcopy(skill_t)
        skill.update(id=skill_id, title=f"{skill.get('title') or skill_id} — {label}",
                     map_of=mid, depends_on=[*upstream, dev_id])
        skill_inputs = skill.setdefault("inputs", {})
        skill_inputs[DEVICE_OBJECT_KEY_INPUT] = "${" + dev_id + ".object_key}"
        skill_inputs[MAP_ROW_INPUT] = {"row_key": row_key,
                                       "values": dict(row.get("values") or {})}
        if collect_mode:  # both children are caught by collect_child; the skill knows its device
            if shared is None:
                device[ITEM_ERROR_KEY] = ON_ITEM_ERROR_COLLECT
            skill[ITEM_ERROR_KEY] = ON_ITEM_ERROR_COLLECT
            skill[ITEM_SOURCE_KEY] = dev_id
        children.append(skill)
        items.append({"index": i, "row_key": row_key, "row_label": label, **url,
                      "step_id": skill_id, "device_step_id": dev_id})
    collect = {"id": mid, "type": MAP_STEP_TYPE, "kind": MAP_COLLECT_KIND,
               "title": step.get("title") or mid,
               "depends_on": [it["step_id"] for it in items if not it.get("error")],
               "map_collect": {"param_set_id": param_set.get("param_set_id"),
                               "total": total, "outputs": list(cfg.get("outputs") or []),
                               "items": items}}
    if collect_mode:
        collect["map_collect"]["on_item_error"] = ON_ITEM_ERROR_COLLECT
    return [*children, collect], items


def _device_child(device_t: dict, row: dict, dev_id: str, label: str, *, mid: str,
                  index: int, total: int, login: str, options: dict,
                  profile: tuple[str, str]) -> dict:
    """The machine child of ONE row: the row's values as the replay's params, its
    browser profile (R-20), its ``map_item`` and the reader's ``tab`` / ``pace``."""
    device = copy.deepcopy(device_t)
    inputs = device["inputs"]
    inputs["step_id"] = dev_id
    inputs["dynamic_params"] = {
        **(inputs.get("dynamic_params") or {}),
        **{str(k): _wire_value(v) for k, v in (row.get("values") or {}).items()}}
    tenant_id, scope = profile
    inputs["profile"] = (
        isolated_profile(profile_key(tenant_id, scope, mid, row["row_key"]), label)
        if login == LOGIN_FRESH else default_profile(label))
    inputs["map_item"] = {"step_id": mid, "index": index, "total": total,
                          "row_label": label, "row_key": row["row_key"]}
    inputs.update(copy.deepcopy(options))
    device.update(id=dev_id, title=f"{device.get('title') or dev_id} — {label}", map_of=mid)
    return device


# ── 3. collect mode (workflow body) ──────────────────────────────────────────

def row_failure(result: Any) -> str | None:
    """Why a row ended failed (its caught child, or its page read), else ``None``."""
    if isinstance(result, dict) and result.get(FAILED_KEY):
        return str(result.get("reason") or "item_failed")
    return read_failure(result)


def _breaker_tripped(breaker: Any, vars_: dict) -> bool:
    """``True`` when the K rows read just before this one all ended failed. A row not
    decided yet (concurrency > 1) is not a failure — the breaker never guesses."""
    if not isinstance(breaker, dict):
        return False
    after, prior = breaker.get("after"), breaker.get("prior") or []
    if isinstance(after, bool) or not isinstance(after, int) or after < 1 \
            or len(prior) < after:
        return False
    return all(row_failure(vars_.get(sid)) for sid in prior[-after:])


def _snake(name: str) -> str:
    return re.sub(r"(?<!^)(?=[A-Z])", "_", name).lower()


def failure_reason(exc: BaseException) -> str:
    """A reason CODE for a failed child, from the Temporal cause chain: an
    ``ApplicationError`` detail that is a code (``EdgeJobDenied`` carries the host's
    denial), else a code-shaped message tail (``… thất bại: step_3_capture_too_large``),
    else the snake-cased error type (``edge_job_expired``). Never raises."""
    typed: Any = None
    cur: Any = exc
    for _ in range(16):
        if cur is None:
            break
        details = getattr(cur, "details", None) or ()
        if details and isinstance(details[0], str) and _CODE.match(details[0]):
            return details[0]
        if typed is None and getattr(cur, "type", None):
            typed = cur
        cur = getattr(cur, "cause", None) or cur.__cause__
    if typed is None:
        return "item_failed"
    tail = str(getattr(typed, "message", "") or "").rsplit(":", 1)[-1].strip()
    return tail if _CODE.match(tail) else (_snake(str(typed.type)) or "item_failed")


async def collect_child(execute: Callable[..., Awaitable[str]], step: dict, vars_: dict,
                        outputs: dict, **kw: Any) -> str:
    """Run a collect-mode map child; a Temporal failure becomes ``{map_item_failed:
    True, reason}`` on the blackboard instead of failing the run. A cancel (run-level)
    and a missing login (the run parks, ``session_resume``) are re-raised. A device
    child armed with the breaker (:data:`BREAKER_KEY`) whose K prior rows all failed is
    not run at all: it ends :data:`PAUSED_REASON`, and so does its skill child."""
    from temporalio.exceptions import FailureError, is_cancelled_exception

    from .session_resume import is_awaiting_login_failure

    source = vars_.get(step.get(ITEM_SOURCE_KEY) or "")
    if isinstance(source, dict) and source.get(FAILED_KEY):  # its device child failed
        result = {FAILED_KEY: True, "reason": source.get("reason") or "item_failed"}
    elif _breaker_tripped(step.get(BREAKER_KEY), vars_):  # R-6: stop knocking on the site
        result = {FAILED_KEY: True, "reason": PAUSED_REASON}
    else:
        try:
            return await execute(step, vars_, outputs, **kw)
        except FailureError as exc:
            if is_cancelled_exception(exc) or is_awaiting_login_failure(exc):
                raise
            result = {FAILED_KEY: True, "reason": failure_reason(exc)}
    vars_[step["id"]] = outputs[step["id"]] = result
    return "continue"


def terminal_status(decided: tuple, steps: list[dict] | None) -> tuple:
    """``(status, outputs, error)`` once collect-mode maps are counted: some parts
    failed ⇒ ``partially_failed`` (only a ``succeeded`` run is downgraded — a
    ``degraded`` one keeps its status and gains the count); every part failed ⇒
    ``failed``. No collect-mode map or no failed part ⇒ ``decided`` unchanged."""
    status, outputs, error = decided
    results = outputs if isinstance(outputs, dict) else {}
    ok = bad = 0
    for step in steps or ():
        cfg = step.get("map_collect") if isinstance(step, dict) else None
        if not isinstance(cfg, dict) or cfg.get("on_item_error") != ON_ITEM_ERROR_COLLECT:
            continue
        for part in (results.get(step.get("id")) or {}).get("parts") or []:
            ok, bad = (ok + 1, bad) if part.get("ok") else (ok, bad + 1)
    if not bad:
        return decided
    total = ok + bad
    if not ok:
        return STATUS_FAILED, outputs, f"Không dòng nào làm được ({bad}/{total} dòng lỗi)."
    note = f"{bad}/{total} dòng chưa làm được — xem lý do từng dòng."
    if status == "succeeded":
        return STATUS_PARTIAL, outputs, note
    return status, outputs, " · ".join(x for x in (error, note) if x)


__all__ = [
    "BREAKER_KEY", "DEVICE_OF_KEY", "KEY_SHEET_ROW", "MAP_ROW_INPUT", "ONLY_ROWS_INPUT",
    "ON_ITEM_ERRORS", "PAUSED_REASON", "STATUS_FAILED", "STATUS_PARTIAL", "collect_child",
    "compile_item_config", "dedupe_rows", "expand_one", "failure_reason", "job_options_of",
    "link_identity", "only_rows", "row_failure", "terminal_status",
]
