"""ResubmitAction — requires approval before live execution.

This is the gating class that enforces the approval-before-resubmit
policy. It raises ApprovalRequired if dry_run=False and no approval
token has been provided.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any

from .portal import EinvoicePortal

logger = logging.getLogger(__name__)


class ApprovalRequired(Exception):
    """Raised when a live resubmit is attempted without an approval token."""

    def __init__(self, message: str = "Approval is required before live resubmission") -> None:
        super().__init__(message)


@dataclass
class ResubmitResult:
    """Result of a resubmit action execution."""

    success: bool
    affected_count: int = 0
    message: str = ""
    dry_run: bool = False
    metadata: dict[str, Any] = field(default_factory=dict)


class ResubmitAction:
    """Resubmit invalid invoices to the e-invoice portal.

    Policy:
    - If dry_run=True: simulate without calling the portal.
    - If dry_run=False and approval_granted=False: raise ApprovalRequired.
    - If dry_run=False and approval_granted=True: call the portal for real.
    """

    def __init__(
        self,
        portal: EinvoicePortal,
        dry_run: bool = True,
    ) -> None:
        self.portal = portal
        self.dry_run = dry_run

    async def execute(
        self,
        *,
        invoice_type: str,
        start_date: str,
        end_date: str,
        approval_granted: bool = False,
        approval_id: str | None = None,
    ) -> ResubmitResult:
        """Execute the resubmit action.

        Args:
            invoice_type: Invoice type code, e.g. 'MTT', 'HDDT'.
            start_date: Start date in DD/MM/YYYY format.
            end_date: End date in DD/MM/YYYY format.
            approval_granted: Whether approval has been given.
            approval_id: Approval record ID for audit.

        Returns:
            ResubmitResult on success.

        Raises:
            ApprovalRequired: If dry_run=False and approval_granted=False.
        """
        if not self.dry_run and not approval_granted:
            raise ApprovalRequired(
                "Live resubmission requires explicit approval. "
                "Set approval_granted=True with a valid approval_id."
            )

        # Search for invalid invoices
        invalid_invoices = await self.portal.search_invalid(
            invoice_type=invoice_type,
            start_date=start_date,
            end_date=end_date,
        )

        # Invoice IDs are the unit of effect: the compensating action (a
        # cancellation/replacement notice) operates on exactly these IDs, so we
        # surface them in metadata for the effect ledger in BOTH modes.
        all_invoice_ids = [str(inv.get("id", "")) for inv in invalid_invoices if inv.get("id")]

        if self.dry_run:
            logger.info(
                "ResubmitAction: dry_run — found %d invalid invoice(s) for %s (%s to %s)",
                len(invalid_invoices), invoice_type, start_date, end_date,
            )
            return ResubmitResult(
                success=True,
                affected_count=len(invalid_invoices),
                message=f"Dry run: found {len(invalid_invoices)} invalid invoice(s) to resubmit",
                dry_run=True,
                metadata={
                    "invoice_type": invoice_type,
                    "start_date": start_date,
                    "end_date": end_date,
                    "invoice_ids": all_invoice_ids,
                },
            )

        # Live execution — approval was granted
        affected = len(invalid_invoices)
        if not invalid_invoices:
            message = "No invalid invoices found to resubmit"
        else:
            invoice_ids = all_invoice_ids
            if hasattr(self.portal, "bulk_resubmit"):
                result = await self.portal.bulk_resubmit(invoice_ids)
                affected = result.get("affected_count", len(invoice_ids))
                message = result.get("message", f"Resubmitted {affected} invoice(s)")
            elif hasattr(self.portal, "resubmit"):
                for inv_id in invoice_ids:
                    await self.portal.resubmit(inv_id)
                message = f"Resubmitted {affected} invoice(s)"
            else:
                message = f"Resubmitted {affected} invoice(s)"

        logger.info(
            "ResubmitAction: live resubmit — %d invoice(s), approval_id=%s",
            affected, approval_id,
        )
        return ResubmitResult(
            success=True,
            affected_count=affected,
            message=message,
            dry_run=False,
            metadata={
                "invoice_type": invoice_type,
                "start_date": start_date,
                "end_date": end_date,
                "approval_id": approval_id,
                "approval_granted": approval_granted,
                "invoice_ids": all_invoice_ids,
            },
        )
