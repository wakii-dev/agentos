"""Live-fetch activities — download tax sources via direct API clients."""
from __future__ import annotations

import asyncio
import logging
from pathlib import Path
from typing import Any

from . import register
from ._s3 import upload_to_s3

logger = logging.getLogger(__name__)


def _workspace(ctx: dict, workspace_dir: str | None, run_id: str) -> Path:
    ws = Path(workspace_dir or ctx.get("workspace") or f"/tmp/agentos-runs/{run_id}")
    ws.mkdir(parents=True, exist_ok=True)
    return ws


def _nonempty(path: Path) -> bool:
    return path.exists() and path.stat().st_size > 0


def _resolve_session_worker_map(ctx: dict) -> dict:
    """Extract the run-start ``_session_worker_map`` regardless of run path.

    Two ctx shapes reach this activity:
      • In-process executor — ``ctx["inputs"]`` IS the run inputs, so the map is
        at ``ctx["inputs"]["_session_worker_map"]``.
      • Temporal worker (WorkerRuntime/ActivityAdapter) — ``ctx["inputs"]`` is the
        worker-merged step payload, and the full run inputs are nested under the
        ``_inputs`` key, so the map is at
        ``ctx["inputs"]["_inputs"]["_session_worker_map"]``.
    Check both so the binding map is found on either path."""
    inputs = ctx.get("inputs") or {}
    direct = inputs.get("_session_worker_map")
    if isinstance(direct, dict) and direct:
        return direct
    nested = (inputs.get("_inputs") or {}).get("_session_worker_map")
    if isinstance(nested, dict):
        return nested
    return {}


def _resolve_run_chain(ctx: dict) -> str | None:
    """Extract the run's chain (tenant) injected at run-start, regardless of run
    path (in-process: ``ctx["inputs"]``; Temporal: nested under ``_inputs``).
    Selects the per-chain runtime credential for the tenant-scoped session read."""
    inputs = ctx.get("inputs") or {}
    return inputs.get("_run_chain") or (inputs.get("_inputs") or {}).get("_run_chain")


async def _read_session_state(ctx: dict, key: str) -> dict:
    """Read a bound login session via the runtime service-principal endpoint.

    R-03 cutover: the runtime no longer reads the vault directly. It resolves the
    fetch worker bound to ``key`` (the ``_session_worker_map`` injected at run-start
    by routes_runs.start_run) and calls the authenticated API, which enforces the
    worker↔session binding. Returns the full decrypted session payload (cookies +
    jwt + sessionStorage) the tax clients need. Raises RuntimeError on any
    auth/availability failure so the run fails fast (no silent vault fallback)."""
    worker_map = _resolve_session_worker_map(ctx)
    worker_id = worker_map.get(key)
    if not worker_id:
        # DETERMINISTIC binding gap → SessionNotBoundError ⊂ OperationError is
        # non_retryable, so the run fails fast instead of retry-storming for minutes.
        # Lazy import: keep ``operations.base`` (pandas) OUT of the module-load graph
        # so the Temporal workflow sandbox never sees it (it rejects pandas imports).
        from services.runtime.operations.base import SessionNotBoundError
        raise SessionNotBoundError(
            f"session {key} has no bound fetch worker (run-start binding missing)"
        )
    chain = _resolve_run_chain(ctx)
    from services.runtime.runtime_session_client import fetch_session, RuntimeSessionError
    from services.runtime.session_runner_gate import (
        AWAITING_LOGIN_CODE, resolve_run_actor,
    )
    # BYOT O-5: name the person the run acts for. The API refuses a session owned by
    # anyone else, so a run started by B cannot read A's portal session.
    on_behalf_of = resolve_run_actor(ctx)
    try:
        payload = await asyncio.to_thread(
            fetch_session, key, worker_id, chain, on_behalf_of)
    except RuntimeSessionError as exc:
        if exc.resolution_code == AWAITING_LOGIN_CODE:
            # Resolvable by one action (that person logs in) → PARK the shift
            # (inbox notice naming the portal + `awaiting_login` status) and raise
            # the typed, non-retryable failure the workflow waits on. No fallback to
            # another person's session, and no dead end: session_resume re-dispatches
            # this step once the login lands.
            from services.runtime.session_resume import (
                park_and_raise_awaiting_login, park_context,
            )
            park = park_context(ctx)
            await park_and_raise_awaiting_login(
                park["store"], run_id=park["run_id"],
                tenant_id=park["tenant_id"] or chain, step_id=park["step_id"],
                on_behalf_of=on_behalf_of, source_system=exc.source_system,
                target_url=exc.target_url, worker_id=worker_id, session_key=key)
        raise RuntimeError(f"session {key} unavailable: {exc.code}") from exc
    return payload.get("session") or {}


@register("fetch_tax_sources")
async def fetch_tax_sources(
    ctx: dict, *, run_id: str, actor: str, roles: list[str], task_id: str,
    date_range: dict[str, str],
    cqt_session_key: str | None = None,
    cqt_session_keys: list[str] | None = None,
    bi_session_key: str | None = None,
    einvoice_session_key: str | None = None,
    workspace_dir: str | None = None,
    **_kw: Any,
) -> dict[str, Any]:
    result = {"cqt_files": None, "bi_file": None, "einvoice_results": None}
    result.update(await fetch_cqt_sources(
        ctx, run_id=run_id, actor=actor, roles=roles, task_id=task_id,
        date_range=date_range, cqt_session_key=cqt_session_key,
        cqt_session_keys=cqt_session_keys, workspace_dir=workspace_dir,
    ))
    result.update(await fetch_bi_source(
        ctx, run_id=run_id, actor=actor, roles=roles, task_id=task_id,
        date_range=date_range, bi_session_key=bi_session_key,
        workspace_dir=workspace_dir,
    ))
    result.update(await fetch_einvoice_sources(
        ctx, run_id=run_id, actor=actor, roles=roles, task_id=task_id,
        date_range=date_range, einvoice_session_key=einvoice_session_key,
        workspace_dir=workspace_dir,
    ))
    return result


@register("fetch_cqt_sources")
async def fetch_cqt_sources(
    ctx: dict, *, run_id: str, actor: str, roles: list[str], task_id: str,
    date_range: dict[str, str],
    cqt_session_key: str | None = None,
    cqt_session_keys: list[str] | None = None,
    workspace_dir: str | None = None,
    **_kw: Any,
) -> dict[str, Any]:
    from services.domain.tax_reconciliation.cqt_client import CqtClient
    # Function-local import (keeps pandas-pulling ``operations.base`` out of the
    # module-load graph the Temporal sandbox validates) so the ``except`` below can
    # let a deterministic missing-binding propagate as the typed non_retryable error.
    from services.runtime.operations.base import SessionNotBoundError

    def heartbeat(msg: str):
        try:
            from temporalio import activity as _act
            _act.heartbeat(msg)
        except Exception:
            pass
        logger.info("heartbeat: %s", msg)

    ws = _workspace(ctx, workspace_dir, run_id)
    from_date = date_range["from"]
    to_date = date_range["to"]
    date_tag = from_date.replace("/", "")
    all_cqt_keys = cqt_session_keys or ([cqt_session_key] if cqt_session_key else [])
    cqt_files: list[str] = []
    cqt_errors: list[str] = []

    for idx, key in enumerate(all_cqt_keys):
        if not key:
            continue
        hddt_path = ws / f"cqt_hddt_{idx}_{date_tag}.xlsx"
        mtt_path = ws / f"cqt_mtt_{idx}_{date_tag}.xlsx"
        if _nonempty(hddt_path):
            cqt_files.append(str(hddt_path))
            heartbeat(f"CQT entity {idx}: reuse HDDT ({hddt_path.stat().st_size:,}B)")
        if _nonempty(mtt_path):
            cqt_files.append(str(mtt_path))
            heartbeat(f"CQT entity {idx}: reuse MTT ({mtt_path.stat().st_size:,}B)")
        if _nonempty(hddt_path) and _nonempty(mtt_path):
            continue

        heartbeat(f"CQT entity {idx}: downloading...")
        try:
            session_state = await _read_session_state(ctx, key)
            if not session_state:
                continue
            # Per-tenant CQT URL override resolves from the run's chain (tenant).
            client = CqtClient(session_state, tenant_id=_resolve_run_chain(ctx))
            try:
                if not _nonempty(hddt_path):
                    heartbeat(f"CQT entity {idx}: exporting HDDT...")
                    hddt = await client.export_hddt(from_date, to_date)
                    hddt_path.write_bytes(hddt)
                    cqt_files.append(str(hddt_path))
                    heartbeat(f"CQT entity {idx}: HDDT OK ({len(hddt):,}B)")
                    upload_to_s3(f"runs/{run_id}/sources/{hddt_path.name}", str(hddt_path))
                if not _nonempty(mtt_path):
                    heartbeat(f"CQT entity {idx}: exporting MTT...")
                    try:
                        mtt = await client.export_mtt(from_date, to_date)
                        mtt_path.write_bytes(mtt)
                        cqt_files.append(str(mtt_path))
                        heartbeat(f"CQT entity {idx}: MTT OK ({len(mtt):,}B)")
                        upload_to_s3(f"runs/{run_id}/sources/{mtt_path.name}", str(mtt_path))
                    except Exception as mtt_exc:
                        logger.warning("CQT entity %d MTT failed (HDDT kept): %s", idx, mtt_exc)
                        heartbeat(f"CQT entity {idx}: HDDT OK, MTT failed")
            finally:
                await client.close()
        except SessionNotBoundError:
            # A missing run-start binding is DETERMINISTIC and per-WORKER (it affects
            # every entity equally) — let it propagate as the typed non_retryable error
            # instead of being downgraded to a bare RuntimeError below (which would
            # retry-storm). Fail fast so the user can re-bind a session.
            raise
        except Exception as exc:
            cqt_errors.append(f"entity {idx}: {exc}")
            logger.warning("CQT entity %d fetch failed: %s", idx, exc)

    if all_cqt_keys and not cqt_files:
        raise RuntimeError(f"All CQT downloads failed: {cqt_errors}")
    return {"cqt_files": cqt_files or None}


@register("fetch_bi_source")
async def fetch_bi_source(
    ctx: dict, *, run_id: str, actor: str, roles: list[str], task_id: str,
    date_range: dict[str, str],
    bi_session_key: str | None = None,
    workspace_dir: str | None = None,
    **_kw: Any,
) -> dict[str, Any]:
    from services.domain.tax_reconciliation.bi_client import BiClient
    # Function-local import (sandbox-safe — see fetch_cqt_sources) so the ``except``
    # below can re-raise a deterministic missing-binding as the typed non_retryable.
    from services.runtime.operations.base import SessionNotBoundError

    def heartbeat(msg: str):
        try:
            from temporalio import activity as _act
            _act.heartbeat(msg)
        except Exception:
            pass
        logger.info("heartbeat: %s", msg)

    if not bi_session_key:
        return {"bi_file": None}

    ws = _workspace(ctx, workspace_dir, run_id)
    from_date = date_range["from"]
    to_date = date_range["to"]
    bi_path = ws / f"bi_faf001_{from_date.replace('/', '')}.csv"
    if _nonempty(bi_path):
        heartbeat(f"BI: reuse ({bi_path.stat().st_size:,}B)")
        return {"bi_file": str(bi_path)}

    heartbeat("BI: downloading...")
    try:
        session_state = await _read_session_state(ctx, bi_session_key)
        if not session_state:
            return {"bi_file": None}
        # Per-tenant BI URL override resolves from the run's chain (tenant).
        client = BiClient(session_state, tenant_id=_resolve_run_chain(ctx))
        try:
            csv_bytes = await client.export_csv(from_date, to_date)
            bi_path.write_bytes(csv_bytes)
            heartbeat(f"BI: OK ({len(csv_bytes):,}B)")
            upload_to_s3(f"runs/{run_id}/sources/{bi_path.name}", str(bi_path))
            return {"bi_file": str(bi_path)}
        finally:
            await client.close()
    except SessionNotBoundError:
        # Deterministic missing binding → propagate the typed non_retryable error
        # instead of wrapping it in a bare RuntimeError (which would retry-storm).
        raise
    except Exception as exc:
        logger.warning("BI fetch failed: %s", exc)
        raise RuntimeError(f"BI download failed: {exc}")


@register("fetch_einvoice_sources")
async def fetch_einvoice_sources(
    ctx: dict, *, run_id: str, actor: str, roles: list[str], task_id: str,
    date_range: dict[str, str],
    einvoice_session_key: str | None = None,
    workspace_dir: str | None = None,
    **_kw: Any,
) -> dict[str, Any]:
    from services.domain.tax_reconciliation.einvoice.portal import EinvoicePortal

    if not einvoice_session_key:
        return {"einvoice_results": None}
    # Session read + JWT extraction are NOT best-effort: a failure here is a real
    # auth/availability problem (the session was pre-flight checked), so it must
    # FAIL the run rather than silently return None and mask a broken reconcile.
    session_state = await _read_session_state(ctx, einvoice_session_key)
    if not session_state:
        return {"einvoice_results": None}
    jwt = next(
        (c.get("value") for c in session_state.get("cookies", []) if c.get("name") == "jwt"),
        session_state.get("jwt", ""),
    )
    if not jwt:
        ss = session_state.get("sessionStorage", {})
        jwt = ss.get("token") or ss.get("jwt") or ss.get("access_token") or ""
    if not jwt:
        raise ValueError("E-Invoice session missing JWT token")
    # Per-tenant e-invoice portal URL override resolves from the run's chain.
    portal = EinvoicePortal(tenant_id=_resolve_run_chain(ctx))
    portal.set_token(jwt)
    try:
        results = await portal.search_invalid("MTT", date_range["from"], date_range["to"])
        logger.info("E-invoice search OK: %d results", len(results))
        # Persist results to MinIO so AF can re-download for double-check.
        try:
            import json as _json
            payload = _json.dumps(
                {"date_range": date_range, "result_count": len(results), "results": results},
                ensure_ascii=False,
                indent=2,
            ).encode("utf-8")
            upload_to_s3(f"runs/{run_id}/sources/einvoice_results.json", payload)
        except Exception as exc:  # noqa: BLE001 — upload is best-effort
            logger.warning("E-invoice MinIO upload failed: %s", exc)
        return {"einvoice_results": results}
    except Exception as exc:
        # Portal search/parse only — einvoice results are optional in
        # resolve_tax_inputs, so a portal-side failure shouldn't fail the run.
        logger.warning("E-invoice search failed (optional source): %s", exc)
        return {"einvoice_results": None}
    finally:
        await portal.close()


@register("resolve_tax_inputs")
async def resolve_tax_inputs(
    ctx: dict, *, run_id: str, inputs: dict[str, Any], fetched_sources: dict[str, Any] | None,
) -> dict[str, Any]:
    """Merge uploaded files with live-fetched. Priority: uploaded > fetched."""
    fetched_sources = fetched_sources or {}
    resolved: dict[str, Any] = {}

    uploaded_cqt = inputs.get("cqt_files") or inputs.get("files_cqt")
    resolved["cqt_files"] = uploaded_cqt if uploaded_cqt else (
        fetched_sources.get("cqt_files") or []
    )

    uploaded_bi = inputs.get("bi_file") or inputs.get("file_bi")
    resolved["bi_file"] = uploaded_bi if uploaded_bi else fetched_sources.get("bi_file")

    resolved["einvoice_results"] = fetched_sources.get("einvoice_results")
    resolved["source"] = "uploaded" if (uploaded_cqt or uploaded_bi) else "fetched"
    return resolved
