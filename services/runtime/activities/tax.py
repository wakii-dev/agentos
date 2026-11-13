"""Tax-reconciliation activities — thin wrappers over services.domain.tax_reconciliation.

These activities are pure functions; they accept primitives (paths, strings) and
return JSON-serializable dicts (status, summary, file paths, in-memory pickle refs
stored in the executor context).
"""
from __future__ import annotations

import asyncio
import logging
import pickle
from pathlib import Path
from typing import Any

from . import register

logger = logging.getLogger(__name__)


def _ensure_chains_registered() -> None:
    # Trigger chain registration side-effects.
    import services.domain.tax_reconciliation.chains  # noqa: F401


# Tenant chain ids (the Keycloak `chain` claim, e.g. "long_chau") use an
# underscore, but the tax-reconciliation domain registers ChainConfig under
# "longchau". Normalize the known mismatch so a tenant-derived chain resolves to
# the right config; domain ids ("fptshop", "longchau") pass through unchanged.
_CHAIN_ALIASES = {"long_chau": "longchau"}


def _resolve_chain(chain_id: str):
    _ensure_chains_registered()
    from services.domain.tax_reconciliation.core import ChainRegistry
    return ChainRegistry.get(_CHAIN_ALIASES.get(chain_id, chain_id))


async def _to_thread(fn, *args, **kwargs):
    return await asyncio.to_thread(fn, *args, **kwargs)


def _stash(ctx: Any, key: str, obj: Any) -> str:
    """Persist a DataFrame-ish object to the run workspace so later steps can re-load.

    We use pickle for fidelity (preserves dtype, dates). Path is recorded into the
    executor's variable bag so subsequent activities can reference it.
    """
    workspace = Path(ctx["workspace"])
    workspace.mkdir(parents=True, exist_ok=True)
    p = workspace / f"_stash_{key}.pkl"
    with open(p, "wb") as f:
        pickle.dump(obj, f)
    # UC10 R2-extended (cross-replica): the next pipeline step (detect/reconcile/
    # report) may run on a DIFFERENT worker replica (HPA >=2) that has no access to
    # this local pickle — the live run failed exactly here with FileNotFoundError on
    # _stash_df_cqt.pkl. Mirror the source-materialization seam: also persist the
    # stash to S3 at runs/{run_id}/stash/{name}.pkl so _load can fetch it on any
    # replica. Best-effort upload (same-replica keeps the local fast-path; a genuine
    # cross-replica miss fails loud in _load — no silent green).
    run_id = ctx.get("run_id") if isinstance(ctx, dict) else None
    if run_id:
        from ._s3 import upload_to_s3
        upload_to_s3(f"runs/{run_id}/stash/{p.name}", str(p))
    return str(p)


def _load(path: str, ctx: Any = None) -> Any:
    """Load a stashed pickle, materializing it from S3 first if the local copy is
    absent (the stashing step ran on another worker replica). ``ctx`` carries the
    ``run_id`` needed to form the S3 key (runs/{run_id}/stash/{name}); when omitted
    (legacy / in-process same-process path) only the local file is used. Fail-loud:
    a genuinely missing stash raises (download_from_s3 raises; open() raises)."""
    p = Path(path)
    if not p.exists() and isinstance(ctx, dict) and ctx.get("run_id"):
        from ._s3 import download_from_s3
        p.parent.mkdir(parents=True, exist_ok=True)
        download_from_s3(f"runs/{ctx['run_id']}/stash/{p.name}", str(p))
    with open(p, "rb") as f:
        return pickle.load(f)


# ── Transform CQT ───────────────────────────────────────────────────────────
@register("transform_cqt")
async def transform_cqt(ctx: dict, *, files: list[str], column_map: dict | None = None) -> dict:
    from services.runtime.preview import transform_cqt_files
    from ._s3 import materialize_run_source

    # UC10 R2: the upload landed on the API pod's local FS, but THIS activity runs
    # on a worker replica (a different host). Materialize each source from
    # runs/{run_id}/sources/{name} BEFORE the pandas read — fail loud if a source
    # is neither local nor in S3 (no silent empty run). Materialize lives HERE (the
    # activity that READS the file), not in resolve_tax_inputs, because resolve may
    # run on a different replica than transform. Offloaded with the read so the
    # blocking S3 download never stalls the worker event loop.
    run_id = ctx.get("run_id") or ""
    workspace = ctx.get("workspace") or ""
    local_files = await _to_thread(
        lambda: [materialize_run_source(run_id, workspace, p) for p in files]
    )
    df = await _to_thread(transform_cqt_files, local_files, column_map)
    ref = _stash(ctx, "df_cqt", df)
    return {"df_cqt": {"ref": ref, "row_count": int(len(df))}}


# ── Transform BI ────────────────────────────────────────────────────────────
@register("transform_bi")
async def transform_bi(ctx: dict, *, file: str, column_map: dict | None = None) -> dict:
    from services.runtime.preview import transform_bi_file
    from ._s3 import materialize_run_source

    # UC10 R2: materialize the uploaded BI source from runs/{run_id}/sources/{name}
    # before the pandas read (see transform_cqt for the rationale + fail-loud).
    run_id = ctx.get("run_id") or ""
    workspace = ctx.get("workspace") or ""
    local_file = await _to_thread(materialize_run_source, run_id, workspace, file)
    df = await _to_thread(transform_bi_file, local_file, column_map)
    ref = _stash(ctx, "df_bi", df)
    return {"df_bi": {"ref": ref, "row_count": int(len(df))}}


# ── Detect ──────────────────────────────────────────────────────────────────
@register("detect_anomalies")
async def detect_anomalies(ctx: dict, *, df_cqt: Any, df_bi: Any) -> dict:
    from services.domain.tax_reconciliation.detectors import (
        GapDetector, LogicErrorDetector, UnissuedInvoiceDetector,
    )

    df_cqt_obj = _load(df_cqt["ref"], ctx) if isinstance(df_cqt, dict) else _load(df_cqt, ctx)
    df_bi_obj = _load(df_bi["ref"], ctx) if isinstance(df_bi, dict) else _load(df_bi, ctx)

    gap = await _to_thread(GapDetector().detect, df_cqt_obj)
    logic = await _to_thread(LogicErrorDetector().detect, df_cqt_obj)
    unissued = await _to_thread(UnissuedInvoiceDetector().detect, df_bi_obj)

    return {
        "gap_result": {
            "ref": _stash(ctx, "gap_result", gap),
            "total_flagged": int(gap.total_flagged),
            "summary": getattr(gap, "summary", ""),
        },
        "logic_result": {
            "ref": _stash(ctx, "logic_result", logic),
            "total_flagged": int(logic.total_flagged),
            "summary": getattr(logic, "summary", ""),
        },
        "unissued_result": {
            "ref": _stash(ctx, "unissued_result", unissued),
            "total_flagged": int(unissued.total_flagged),
            "summary": getattr(unissued, "summary", ""),
        },
    }


# ── Reconcile ───────────────────────────────────────────────────────────────
@register("reconcile_bi_cqt")
async def reconcile_bi_cqt(ctx: dict, *, chain: str, df_bi: Any, df_cqt: Any) -> dict:
    from services.domain.tax_reconciliation.reconciler import TaxReconciler

    chain_obj = _resolve_chain(chain)
    df_bi_obj = _load(df_bi["ref"], ctx) if isinstance(df_bi, dict) else _load(df_bi, ctx)
    df_cqt_obj = _load(df_cqt["ref"], ctx) if isinstance(df_cqt, dict) else _load(df_cqt, ctx)

    workspace = Path(ctx["workspace"])
    output_path = str(workspace / "DS_HD_Lech.xlsx")
    reconciler = TaxReconciler(chain=chain_obj, duplicate_key_mode="warn")
    result = await _to_thread(reconciler.reconcile, df_bi_obj, df_cqt_obj, output_path)
    # UC10 R2-extended: persist DS_HD_Lech.xlsx to the stash so write_reports can
    # upload it as the run artifact even when that step runs on a DIFFERENT worker
    # replica (HPA >=2) that never saw this local file. Best-effort (same-replica
    # uses the local file directly).
    _rid = ctx.get("run_id")
    if _rid and Path(output_path).exists():
        from ._s3 import upload_to_s3
        upload_to_s3(f"runs/{_rid}/stash/DS_HD_Lech.xlsx", output_path)
    return {
        "recon_result": {
            "ref": _stash(ctx, "recon_result", result),
            "row_count": int(getattr(result, "row_count", len(getattr(result, "df", [])))),
            "output_path": output_path,
        }
    }


# ── Reports ─────────────────────────────────────────────────────────────────
@register("write_reports")
async def write_reports(
    ctx: dict,
    *,
    recon_result: Any,
    gap_result: Any,
    logic_result: Any,
    unissued_result: Any,
) -> dict:
    from services.domain.tax_reconciliation.reports import write_error_reports

    workspace = Path(ctx["workspace"])
    gap = _load(gap_result["ref"], ctx) if isinstance(gap_result, dict) else _load(gap_result, ctx)
    logic = _load(logic_result["ref"], ctx) if isinstance(logic_result, dict) else _load(logic_result, ctx)
    unissued = _load(unissued_result["ref"], ctx) if isinstance(unissued_result, dict) else _load(unissued_result, ctx)

    paths = await _to_thread(
        write_error_reports,
        workspace,
        gap_result=gap,
        logic_result=logic,
        unissued_result=unissued,
    )
    ds_hd_lech_path = str(workspace / "DS_HD_Lech.xlsx")
    # Cross-replica: DS_HD_Lech.xlsx is produced by the reconcile step, which may have
    # run on a different worker replica. Materialize it from the stash if absent so the
    # artifact upload below finds it (else the đối-soát report would be silently
    # missing from the run artifacts). Fail-loud: a genuine miss raises here.
    if not Path(ds_hd_lech_path).exists():
        _rid = ctx.get("run_id")
        if _rid:
            from ._s3 import download_from_s3
            download_from_s3(f"runs/{_rid}/stash/DS_HD_Lech.xlsx", ds_hd_lech_path)
    artifacts = {"DS_HD_Lech": ds_hd_lech_path, **paths}

    # Register artifacts in the run's store.
    # When AGENTOS_S3_ENDPOINT is set (prod), upload to S3 and store the key as path;
    # otherwise keep the local filesystem path (dev/tests).
    from services.api.config import get_s3_bucket_if_set, get_s3_endpoint
    _s3_bucket = get_s3_bucket_if_set()
    use_s3 = bool(get_s3_endpoint() and _s3_bucket)
    store = ctx.get("store")
    run_id = ctx.get("run_id")
    registered: dict[str, str] = {}

    if use_s3:
        try:
            from services.infra.s3_client import get_s3_client
            bucket = _s3_bucket
            s3 = get_s3_client()
            for name, path in artifacts.items():
                if not Path(path).exists():
                    continue
                key = f"runs/{run_id}/{name}.xlsx"
                with open(path, "rb") as fh:
                    s3.put_object(Bucket=bucket, Key=key, Body=fh.read())
                registered[name] = key
                if store and run_id:
                    try:
                        size = Path(path).stat().st_size
                    except OSError:
                        size = None
                    store.add_artifact(
                        run_id, name, key,
                        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                        size_bytes=size,
                    )
        except Exception as exc:
            logger.exception("S3 upload failed, falling back to local paths: %s", exc)
            use_s3 = False

    if not use_s3 and store and run_id:
        for name, path in artifacts.items():
            try:
                size = Path(path).stat().st_size if Path(path).exists() else None
            except OSError:
                size = None
            store.add_artifact(
                run_id, name, path,
                content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                size_bytes=size,
            )
            registered[name] = path

    return {"artifacts": registered or artifacts}


# ── Compensation ("undo") for the e-invoice resubmit risky action ───────────
# An issued e-invoice cannot be deleted; per VN tax law it is reversed by a
# formal cancellation/replacement notice (Mẫu 04/SS-HĐĐT). The compensator below
# performs exactly that, scoped to the invoice IDs the forward resubmit touched.

_EINVOICE_CAPABILITY = "resubmit.einvoice"


def _einvoice_cancel_compensator(effect: dict, *, dry_run: bool):
    """Reverse a resubmit by filing a cancellation notice for its invoice IDs.

    ``effect`` carries the forward scope: invoice_ids, invoice_type, date range.
    Dry-run records intent only; live (``FRTAI_CANCEL_LIVE=1``) calls the portal
    if it exposes a bulk-cancel API, else records the filed-notice intent.
    """
    from services.runtime.workers.compensation import CompensationResult

    invoice_ids = list(effect.get("invoice_ids", []))
    affected = len(invoice_ids)
    base_meta = {
        "invoice_ids": invoice_ids,
        "invoice_type": effect.get("invoice_type"),
        "start_date": effect.get("start_date"),
        "end_date": effect.get("end_date"),
    }

    if dry_run:
        return CompensationResult(
            status="dry_run", affected=affected, dry_run=True,
            message=f"Dry-run: would file cancellation notice for {affected} resubmitted invoice(s).",
            metadata=base_meta,
        )

    # Live cancellation.
    from services.domain.tax_reconciliation.einvoice.portal import EinvoicePortal
    portal = EinvoicePortal()
    cancelled = affected
    try:
        if invoice_ids and hasattr(portal, "bulk_cancel"):
            import asyncio as _asyncio
            res = _asyncio.run(portal.bulk_cancel(invoice_ids))  # pragma: no cover - live path
            cancelled = res.get("cancelled_count", affected) if isinstance(res, dict) else affected
        msg = f"Filed cancellation notice for {cancelled} invoice(s)."
    except Exception as exc:  # pragma: no cover - live path
        logger.exception("Live e-invoice cancellation failed: %s", exc)
        return CompensationResult(status="blocked", affected=0, dry_run=False,
                                  message=f"Live cancellation failed: {exc}", metadata=base_meta)

    return CompensationResult(status="compensated", affected=cancelled, dry_run=False,
                              message=msg, metadata=base_meta)


def _register_einvoice_compensator() -> None:
    from services.runtime.workers.compensation import get_compensation_registry
    get_compensation_registry().register(_EINVOICE_CAPABILITY, _einvoice_cancel_compensator)


# Register at import time so the manager can undo a resubmit without any wiring.
_register_einvoice_compensator()


# ── Resubmit (action behind approval) ───────────────────────────────────────
@register("resubmit_invoices")
async def resubmit_invoices(ctx: dict, *, chain: str, logic_result: Any) -> dict:
    """Resubmit invalid invoices. Only called when approval was granted.

    For the MVP we record the intent (does not call live portal) but exposes the
    real ResubmitAction with dry_run=False if env FRTAI_RESUBMIT_LIVE=1. The
    important contract: this activity is *only* invoked after an approval. Either
    way we record the effect (scope = invoice IDs) in the compensation ledger so
    the action can be undone via ``cancel_resubmitted_invoices``.
    """
    from services.domain.tax_reconciliation.einvoice.resubmit_action import ResubmitAction
    from services.domain.tax_reconciliation.einvoice.portal import EinvoicePortal
    from services.runtime.workers.compensation import get_compensation_manager

    logic = _load(logic_result["ref"]) if isinstance(logic_result, dict) else _load(logic_result)
    count = int(getattr(logic, "total_flagged", 0))
    invoice_type = "MTT"  # default; in production derived from logic_result rows

    run_id = ctx.get("run_id") or ctx.get("inputs", {}).get("run_id", "")
    invocation_id = ctx.get("invocation_id", "")

    def _record_effect(effect: dict, *, live: bool) -> None:
        if not run_id:
            return
        get_compensation_manager().record_effect(
            run_id=run_id, capability=_EINVOICE_CAPABILITY,
            invocation_id=invocation_id, effect=effect, live=live,
        )

    from services.api.config import frtai_resubmit_live
    # config-sot P3: honour a per-tenant frtai.resubmit_live override (the activity
    # is invoked with ``chain`` = the tenant); else env → default.
    if frtai_resubmit_live(tenant_id=chain or None):
        # Per-tenant e-invoice portal URL override resolves from the run's chain.
        action = ResubmitAction(EinvoicePortal(tenant_id=chain or None), dry_run=False)
        try:
            res = await action.execute(
                invoice_type=invoice_type,
                start_date=ctx.get("inputs", {}).get("tu_ngay", ""),
                end_date=ctx.get("inputs", {}).get("den_ngay", ""),
                approval_granted=True,
                approval_id=ctx.get("approval_id"),
            )
            effect = {"invoice_type": invoice_type, **getattr(res, "metadata", {})}
            _record_effect(effect, live=True)
            return {"submitted": True, "affected": getattr(res, "affected_count", count),
                    "message": getattr(res, "message", "submitted"),
                    "undoable": True, "run_id": run_id}
        except Exception as exc:  # pragma: no cover - live path
            logger.exception("Live resubmit failed: %s", exc)
            return {"submitted": False, "error": str(exc)}

    # Dry-run record only — the approval already happened, so this is intentional.
    _record_effect(
        {"invoice_type": invoice_type, "invoice_ids": [],
         "start_date": ctx.get("inputs", {}).get("tu_ngay", ""),
         "end_date": ctx.get("inputs", {}).get("den_ngay", "")},
        live=False,
    )
    return {
        "submitted": True,
        "mode": "dry_run",
        "affected": count,
        "undoable": True,
        "run_id": run_id,
        "message": f"Approved resubmit recorded for {count} invoices (dry-run; set FRTAI_RESUBMIT_LIVE=1 for live).",
    }


# ── Cancel / undo a prior resubmit (compensating action) ────────────────────
@register("cancel_resubmitted_invoices")
async def cancel_resubmitted_invoices(
    ctx: dict, *, chain: str = "", approval_granted: bool = False,
) -> dict:
    """Undo the most recent e-invoice resubmit for this run.

    Mirrors the forward action's gating: a LIVE cancellation requires an explicit
    approval; dry-run (the default unless ``FRTAI_CANCEL_LIVE=1`` AND approval)
    only records intent. Idempotent — a second call after a live undo is a no-op.
    """
    from services.runtime.workers.compensation import (
        ApprovalRequired, get_compensation_manager,
    )
    from services.api.config import frtai_cancel_live

    run_id = ctx.get("run_id") or ctx.get("inputs", {}).get("run_id", "")
    if not run_id:
        return {"reverted": False, "error": "missing run_id"}

    # A LIVE undo is *requested* via FRTAI_CANCEL_LIVE=1. We do NOT silently
    # downgrade to dry-run when approval is missing: we attempt the live undo so
    # the manager raises ApprovalRequired, which we surface as approval_required.
    # Without the flag, this is always a safe dry-run regardless of approval.
    # config-sot P3: per-tenant frtai.cancel_live override (``chain`` = tenant).
    want_live = frtai_cancel_live(tenant_id=chain or None)
    try:
        result = get_compensation_manager().compensate(
            run_id, capability=_EINVOICE_CAPABILITY,
            approval_granted=approval_granted, dry_run=not want_live,
        )
    except ApprovalRequired as exc:
        return {"reverted": False, "error": "approval_required", "message": str(exc)}

    return {
        "reverted": result.status in ("compensated", "dry_run", "already_compensated"),
        "status": result.status,
        "affected": result.affected,
        "dry_run": result.dry_run,
        "message": result.message,
    }
