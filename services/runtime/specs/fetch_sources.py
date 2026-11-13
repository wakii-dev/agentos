"""Canonical fetch-operation SOURCE handling (the teams/new fetch-source dropdown).

A fetch skill's data source is a small, fixed enum (see
``operation_kinds.schema.json`` → ``recording`` | ``live`` | ``upload`` | ``api`` | ``url``
| ``mcp``).
Forcing a user to steer that choice through LLM chat is fragile — so the UI offers a
direct dropdown. Picking a source must rewrite the op's ``params`` into the canonical
shape the runtime + validator expect, in ONE place, so the dropdown, the LLM
synthesizer, and the schema all agree (no drift, no stale ``recording_id`` left behind
when switching away from a recording).

Per-source CONFIG (non-secret) is folded in via ``apply_fetch_config``:
  * ``api``       — url/method/query/headers/body/format/record_path/timeout/auth.
  * ``live``      — a registered capability (``access_method``) + its declared params
                    (see :mod:`services.runtime.specs.live_capabilities`, model A).
  * ``recording`` — recording_id / dynamic_params / session_phase_end
                    (validated vs ``FETCH_RECORDED_CONFIG_SCHEMA``).
  * ``upload``    — name / expected (column hints).
  * ``mcp``       — server / tool / arguments / idempotency: a READ tool on a registered
                    MCP server (spec mcp-enablement R-1). Never run by the interpreter —
                    the build compiles it to the ``mcp_call`` activity (``ai/mcp_step``).
Bad config raises :class:`FetchConfigError` (⊂ ValueError → 422); a secret VALUE is
NEVER persisted here (it lives in the vault; the op carries only ``auth.secret_ref``).

Pure data + dict transforms (no I/O) — safe to import anywhere.
"""
from __future__ import annotations

from typing import Any

from .kinds import fetch_sources as _schema_fetch_sources

from .live_capabilities import (
    FetchConfigError,
    filter_live_params,
    live_capability,
    validate_live_config,
)

# The validator schema is the SoT; canonicalizer/synthesizer/API consume this tuple.
FETCH_SOURCES: tuple[str, ...] = tuple(_schema_fetch_sources())

# access_method for the browser record→replay source (browser_worker reads this).
BROWSER_ACCESS_METHOD = "browser_recording"
# The same taught recording replayed in the person's OWN browser through the Edge
# Gateway (spec tax-reconciliation-onboarding R-5). Compiles to an ``edge_dispatch``
# step (``ai/device_step.py``) instead of a server-side replay.
DEVICE_ACCESS_METHOD = "device_recording"
RECORDING_ACCESS_METHODS: tuple[str, ...] = (BROWSER_ACCESS_METHOD, DEVICE_ACCESS_METHOD)

# Carry-over param keys that are source-AGNOSTIC (kept when switching source).
_CARRY_KEYS = ("format", "sheet", "params", "columns", "date_field")

# Recording-replay config keys (validated vs FETCH_RECORDED_CONFIG_SCHEMA + carried
# by canonical). ``access_method`` is NOT user-set — canonical forces browser_recording
# (the only wired recording path); ``recording_id`` is the taught-recording handle.
_RECORDING_CONFIG_KEYS = ("recording_id", "dynamic_params", "session_phase_end",
                          "access_method", "filename")
# Upload config keys carried by canonical. ``name`` keys ctx.extra["uploads"][name]
# (consumed by operations/fetch.py); ``expected`` is a column hint (FE/validation).
_UPLOAD_CONFIG_KEYS = ("name", "expected", "content_kind")
# MCP read-tool config keys carried by canonical (``server``/``tool`` name the tool;
# ``arguments`` bind run inputs; ``idempotency`` is the ledger class).
_MCP_CONFIG_KEYS = ("server", "tool", "arguments", "idempotency")


def is_pending_recording(recording_id: Any) -> bool:
    """A not-yet-taught recording placeholder (``rec_pending_*``)."""
    return isinstance(recording_id, str) and recording_id.startswith("rec_pending_")


def pending_recording_id(skill_id: str) -> str:
    """The 'needs teaching' placeholder recording id for a skill — a valid
    (schema-satisfying) recording_id until the user teaches the real recording."""
    slug = (str(skill_id or "skill").strip()) or "skill"
    return f"rec_pending_{slug}"


def canonical_fetch_params(source: str, *, skill_id: str, prior: dict | None = None) -> dict[str, Any]:
    """The canonical ``params`` dict for a chosen fetch ``source``.

    Preserves source-agnostic prior fields (format/sheet/params/columns/date_field)
    but REWRITES the source-defining keys, so switching source can never leave a
    stale ``recording_id``/``access_method``/``url`` behind. ``recording`` keeps a
    previously-taught recording_id (``rec_*`` that is not the pending placeholder),
    else assigns the 'needs teaching' placeholder so the spec still validates."""
    if source not in FETCH_SOURCES:
        raise ValueError(f"unknown fetch source {source!r}; expected one of {FETCH_SOURCES}")
    prior = dict(prior or {})
    base = {k: prior[k] for k in _CARRY_KEYS if k in prior}

    if source == "recording":
        rid = prior.get("recording_id")
        if not (isinstance(rid, str) and rid.startswith("rec_") and not is_pending_recording(rid)):
            rid = pending_recording_id(skill_id)
        # The two recording modes differ only in WHERE the browser runs; anything
        # else (an unknown / absent method) is the server-side default.
        method = prior.get("access_method")
        if method not in RECORDING_ACCESS_METHODS:
            method = BROWSER_ACCESS_METHOD
        out: dict[str, Any] = {**base, "source": "recording",
                               "access_method": method, "recording_id": rid}
        # Carry validated recording-replay config (dynamic_params / session_phase_end;
        # ``filename`` names the file a device step downloads, so its suffix tells the
        # reader the format); absent keys are not materialised.
        for k in ("dynamic_params", "session_phase_end", "filename"):
            if prior.get(k) is not None:
                out[k] = prior[k]
        return out
    if source == "api":
        # api config (url/method/query/headers/body/format/record_path/timeout/auth) is set
        # via the fetch-config route + stored on the op; canonical carries it through a
        # source re-pick. The secret VALUE never lives here — auth.secret_ref points at the vault.
        out = {
            **base, "source": "api",
            "url": prior.get("url") or "", "method": prior.get("method") or "GET",
        }
        for k in ("query", "headers", "body", "response_format", "record_path",
                  "timeout_seconds", "auth", "params"):
            if prior.get(k) is not None:
                out[k] = prior[k]
        return out
    if source == "mcp":
        # Same discipline as api: rewrite the source-defining keys, carry only the
        # tool's own config. Empty server/tool stays empty so the schema (required
        # server+tool) rejects an unconfigured op instead of guessing a tool.
        out = {**base, "source": "mcp",
               "server": prior.get("server") or "", "tool": prior.get("tool") or ""}
        # allowed_targets: the list a ${…} server/tool is checked against (mcp_targets)
        for k in ("arguments", "idempotency", "allowed_targets"):
            if prior.get(k) is not None:
                out[k] = prior[k]
        return out
    if source == "url":
        out = {**base, "source": "url", "url": prior.get("url") or ""}
        if prior.get("timeout_seconds") is not None:
            out["timeout_seconds"] = prior["timeout_seconds"]
        return out
    if source == "live":
        # 'params' for live is the CAPABILITY's args (validated), NOT the generic
        # carry-over — exclude it from the carry base and rebuild it filtered. An
        # access_method is kept ONLY if it is a registered capability (an unknown /
        # absent one yields a bare 'live' op the user must still configure — the strict
        # check is in apply_fetch_config). No stale keys, same discipline as api/recording.
        out = {k: prior[k] for k in _CARRY_KEYS if k in prior and k != "params"}
        out["source"] = "live"
        cap = live_capability(prior.get("access_method"))
        if cap is not None:
            out["access_method"] = cap.access_method
            kept = filter_live_params(cap, prior.get("params"))
            if kept:
                out["params"] = kept
        return out
    # upload — the default user-upload path: no recording/url/access_method.
    out = {**base, "source": "upload"}
    for k in _UPLOAD_CONFIG_KEYS:
        if prior.get(k) is not None:
            out[k] = prior[k]
    return out


def apply_fetch_source(spec: dict, op_id: str, source: str) -> dict[str, Any]:
    """Return a COPY of ``spec`` with the FETCH op identified by ``op_id`` rewritten
    to the canonical params for ``source``. Raises ``ValueError`` if no fetch op with
    that id exists (so the caller maps it to a 404/400, never a silent no-op)."""
    skill_id = spec.get("skill_id") or "skill"
    found = False
    new_ops: list[Any] = []
    for op in (spec.get("operations") or []):
        if (isinstance(op, dict) and op.get("id") == op_id and op.get("kind") == "fetch"):
            new_ops.append({**op, "params": canonical_fetch_params(
                source, skill_id=skill_id, prior=op.get("params"))})
            found = True
        else:
            new_ops.append(op)
    if not found:
        raise ValueError(f"no fetch operation with id {op_id!r} in spec")
    return {**spec, "operations": new_ops}


# API request/auth config keys a user may set on a source=="api" op (NON-secret only —
# the secret value lives in the vault; the op's auth carries only ``secret_ref``).
_API_CONFIG_KEYS = (
    "url", "method", "query", "headers", "body",
    "response_format", "record_path", "timeout_seconds", "auth",
)
# Raw-secret keys that must NEVER be persisted in the spec's auth block (defence in depth).
_AUTH_SECRET_VALUE_KEYS = ("secret", "password", "client_secret", "token", "value")


def _api_config_params(prior: dict, config: dict) -> dict[str, Any]:
    """Merge api request/auth CONFIG (whitelisted, NON-secret) into a ``source=="api"``
    op's prior params, then re-canonicalize. The ``auth`` sub-object is DEEP-merged (so
    setting ``auth.secret_ref`` keeps the existing ``type``/``header_name``); any stray
    raw-secret key in ``auth`` is dropped (the secret lives in the vault)."""
    cfg = {k: config[k] for k in _API_CONFIG_KEYS if k in (config or {})}
    merged = {**prior, **{k: v for k, v in cfg.items() if k != "auth"}}
    if "auth" in cfg or "auth" in prior:
        auth = {**(prior.get("auth") or {}), **(cfg.get("auth") or {})}
        for k in _AUTH_SECRET_VALUE_KEYS:
            auth.pop(k, None)  # never persist a raw secret in the spec
        merged["auth"] = auth
    return merged


def _validate_recording_config(cfg: dict) -> None:
    """Validate the recording-replay config (recording_id/dynamic_params/
    session_phase_end) against ``FETCH_RECORDED_CONFIG_SCHEMA``. Fail-loud:
    :class:`FetchConfigError` (→ 422) on any bad shape (e.g. non-int session_phase_end,
    non-string dynamic_params value)."""
    if not cfg:
        return
    from jsonschema import Draft202012Validator

    from ..skill_types._schemas import FETCH_RECORDED_CONFIG_SCHEMA

    errs = sorted(
        Draft202012Validator(FETCH_RECORDED_CONFIG_SCHEMA).iter_errors(cfg),
        key=lambda e: list(e.absolute_path),
    )
    if errs:
        raise FetchConfigError(
            "cấu hình recording không hợp lệ: " + "; ".join(e.message for e in errs))


def _validate_upload_config(config: dict) -> dict[str, Any]:
    """Validate upload config → the carried keys ``{name?, expected?}``. Fail-loud:
    :class:`FetchConfigError` (→ 422) on a non-string name or a non-string-list expected."""
    out: dict[str, Any] = {}
    if config.get("name") is not None:
        name = config["name"]
        if not isinstance(name, str) or not name.strip():
            raise FetchConfigError("upload 'name' phải là chuỗi không rỗng")
        out["name"] = name.strip()
    if config.get("expected") is not None:
        expected = config["expected"]
        if not isinstance(expected, list) or not all(isinstance(c, str) for c in expected):
            raise FetchConfigError("upload 'expected' phải là danh sách tên cột (chuỗi)")
        out["expected"] = expected
    return out


def _validate_mcp_config(config: dict) -> dict[str, Any]:
    """Validate MCP read-tool config → the carried keys. Fail-loud
    :class:`FetchConfigError` (→ 422): a non-string server/tool, non-object arguments or
    an unknown idempotency class. Whether the tool EXISTS (and is a read) is decided
    against the tool catalog at build/activate (``tools/mcp_gate``), not here."""
    out: dict[str, Any] = {}
    for key in ("server", "tool"):
        if key in config:
            value = config[key]
            if not isinstance(value, str) or not value.strip():
                raise FetchConfigError(f"mcp {key!r} phải là chuỗi không rỗng")
            out[key] = value.strip()
    if "arguments" in config:
        if not isinstance(config["arguments"], dict):
            raise FetchConfigError("mcp 'arguments' phải là một đối tượng")
        out["arguments"] = dict(config["arguments"])
    if "idempotency" in config:
        if config["idempotency"] not in ("run_step", "none"):
            raise FetchConfigError("mcp 'idempotency' phải là 'run_step' hoặc 'none'")
        out["idempotency"] = config["idempotency"]
    return out


def _config_params_for_source(source: Any, skill_id: str, prior: dict, config: dict, op_id: str) -> dict[str, Any]:
    """Compute the new canonical params for a fetch op's CONFIG, dispatched by its
    current ``source``. Each branch validates per source (fail-loud) and re-canonicalizes
    so no stale keys survive. ``api`` behaviour is identical to before."""
    if source == "api":
        merged = _api_config_params(prior, config)
        return canonical_fetch_params("api", skill_id=skill_id, prior=merged)
    if source == "url":
        allowed = {k: config[k] for k in ("url", "timeout_seconds") if k in config}
        merged = {**prior, **allowed}
        return canonical_fetch_params("url", skill_id=skill_id, prior=merged)
    if source == "live":
        access_method = config.get("access_method", prior.get("access_method"))
        raw_params = config["params"] if "params" in config else prior.get("params")
        clean_am, clean_params = validate_live_config(access_method, raw_params)
        merged = {**prior, "access_method": clean_am, "params": clean_params}
        return canonical_fetch_params("live", skill_id=skill_id, prior=merged)
    if source == "recording":
        rec_cfg = {k: config[k] for k in _RECORDING_CONFIG_KEYS if k in (config or {})}
        _validate_recording_config(rec_cfg)
        merged = {**prior, **rec_cfg}
        return canonical_fetch_params("recording", skill_id=skill_id, prior=merged)
    if source == "upload":
        merged = {**prior, **_validate_upload_config(config or {})}
        return canonical_fetch_params("upload", skill_id=skill_id, prior=merged)
    if source == "mcp":
        cfg = {k: config[k] for k in _MCP_CONFIG_KEYS if k in (config or {})}
        merged = {**prior, **_validate_mcp_config(cfg)}
        return canonical_fetch_params("mcp", skill_id=skill_id, prior=merged)
    raise FetchConfigError(f"fetch op {op_id!r} has unsupported source {source!r}")


def apply_fetch_config(spec: dict, op_id: str, config: dict) -> dict[str, Any]:
    """Merge per-source CONFIG (whitelisted, NON-secret) into a fetch op's params, then
    re-canonicalize. Dispatches by the op's CURRENT ``source`` (api/live/recording/upload)
    — opened from the api-only original. Raises plain ``ValueError`` if the op is missing
    (caller → 404); :class:`FetchConfigError` (⊂ ValueError → 422) on bad config."""
    skill_id = spec.get("skill_id") or "skill"
    config = config or {}
    found = False
    new_ops: list[Any] = []
    for op in (spec.get("operations") or []):
        if isinstance(op, dict) and op.get("id") == op_id and op.get("kind") == "fetch":
            prior = dict(op.get("params") or {})
            new_ops.append({**op, "params": _config_params_for_source(
                prior.get("source"), skill_id, prior, config, op_id)})
            found = True
        else:
            new_ops.append(op)
    if not found:
        raise ValueError(f"no fetch operation with id {op_id!r} in spec")
    return {**spec, "operations": new_ops}


def require_api_fetch_op(spec: dict, op_id: str) -> dict[str, Any]:
    """Return the ``source=="api"`` fetch op with id ``op_id``, else raise ``ValueError``.

    The fetch-SECRET path uses this to assert the op exists AND is source=api BEFORE
    touching the vault (so a wrong/missing/non-api op is rejected without writing an
    orphaned encrypted blob) — a guarantee ``apply_fetch_config`` no longer gives now
    that it accepts every source. Plain ValueError → the caller maps 404/422."""
    for op in (spec.get("operations") or []):
        if isinstance(op, dict) and op.get("id") == op_id and op.get("kind") == "fetch":
            if (op.get("params") or {}).get("source") != "api":
                raise ValueError(f"fetch op {op_id!r} is not source=api")
            return op
    raise ValueError(f"no source=api fetch operation with id {op_id!r} in spec")


__all__ = [
    "FETCH_SOURCES", "BROWSER_ACCESS_METHOD", "DEVICE_ACCESS_METHOD",
    "RECORDING_ACCESS_METHODS", "FetchConfigError",
    "is_pending_recording", "pending_recording_id",
    "canonical_fetch_params", "apply_fetch_source", "apply_fetch_config",
    "require_api_fetch_op",
]
