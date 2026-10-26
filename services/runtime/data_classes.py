"""Data-class classification — the ONE table that says what a workflow's ``data_classes``
mean for governance (factory GOV2; worker-pack R-15, NĐ 13/2023).

A worker pack declares, per workflow, the data classes it touches (``data_classes``,
free strings such as ``employee_personal_data`` or ``fund_report``). Two controls read
that declaration through this module, never by string-matching it themselves:

* the **data-class LLM guard** (``runtime.ai.llm_data_class_guard``): a workflow that
  touches PERSONAL data may only call the LLM on a self-hosted tier;
* **artifact retention** (``runtime.artifact_retention``): uploads and run outputs are
  kept per retention CATEGORY, the category of the workflow's classes.

Categories (strictest first)::

    sensitive     health, children, payroll / salary, social insurance, CV, national id …
    personal      any other data about an identifiable person (customer / employee data,
                  user accounts, ticket content and attachments, orders, payments …)
    business      no personal data (fund reports, aggregated sales, vouchers, GL accounts)
    unclassified  the workflow declares NO class (a taught workflow) — retention only;
                  the LLM guard does not apply (nothing was declared)

FAIL-CLOSED: a declared class that is not in the table is ``personal`` — a new class name
can never silently lower protection; adding it here (reviewed) is how it gets a weaker
category. Harness: **Security** (what counts as personal) · **Governance** (data, one
owner, tested).
"""
from __future__ import annotations

from typing import Iterable

SENSITIVE = "sensitive"
PERSONAL = "personal"
BUSINESS = "business"
UNCLASSIFIED = "unclassified"

#: Strictest first — a workflow touching several classes takes the first that applies.
CATEGORIES: tuple[str, ...] = (SENSITIVE, PERSONAL, BUSINESS, UNCLASSIFIED)

#: Categories whose data identifies a person (the LLM guard applies to these).
PERSONAL_CATEGORIES = frozenset({SENSITIVE, PERSONAL})

#: Reviewed classification of every data class the shipped packs and templates use.
#: A class absent from this table is ``personal`` (fail-closed).
CLASS_CATEGORY: dict[str, str] = {
    # special-category / high-risk personal data (NĐ 13 Điều 2.4)
    "health_data": SENSITIVE,
    "children_data": SENSITIVE,
    "payroll": SENSITIVE,
    "salary_data": SENSITIVE,
    "social_insurance": SENSITIVE,
    "candidate_cv": SENSITIVE,
    "national_id": SENSITIVE,
    "biometric_data": SENSITIVE,
    "labor_contract": SENSITIVE,         # salary + personal terms (H5)
    # personal data
    "employee_personal_data": PERSONAL,
    "employee_identifier": PERSONAL,
    "customer_personal_data": PERSONAL,
    "customer_reference": PERSONAL,
    "user_account": PERSONAL,
    "access_rights": PERSONAL,
    "ticket": PERSONAL,
    "ticket_content": PERSONAL,
    "ticket_attachment": PERSONAL,
    "mail_metadata": PERSONAL,
    "order": PERSONAL,
    "return_order": PERSONAL,
    "payment": PERSONAL,
    "group_membership": PERSONAL,        # who is in which access group (W6)
    "supplier_account": PERSONAL,        # may be a sole trader — kept personal (W6)
    # no personal data
    "fund_report": BUSINESS,
    "sales_data": BUSINESS,
    "accounting_voucher": BUSINESS,
    "internal_account": BUSINESS,
    "ticket_metadata": BUSINESS,
    "hr_ticket_metadata": BUSINESS,      # queue/SLA fields, no ticket content (H1)
    "headcount_aggregate": BUSINESS,     # groups < min_group_size are suppressed (H1/H8)
    "org_unit": BUSINESS,
    "shop_master_data": BUSINESS,
    "purchase_order": BUSINESS,          # company-to-supplier order (W6)
}


def _clean(classes: Iterable[object] | None) -> list[str]:
    out: list[str] = []
    for value in classes or ():
        name = str(value or "").strip().lower()
        if name and name not in out:
            out.append(name)
    return out


def category_of_class(name: str) -> str:
    """The category of ONE class (unknown ⇒ ``personal``, fail-closed)."""
    return CLASS_CATEGORY.get(str(name or "").strip().lower(), PERSONAL)


def category_of(classes: Iterable[object] | None) -> str:
    """The category of a workflow: the strictest of its classes; none ⇒ ``unclassified``."""
    cleaned = _clean(classes)
    if not cleaned:
        return UNCLASSIFIED
    found = {category_of_class(c) for c in cleaned}
    return next(c for c in CATEGORIES if c in found)


def personal_classes(classes: Iterable[object] | None) -> list[str]:
    """The declared classes that identify a person (sorted; unknown ones included)."""
    return sorted(c for c in _clean(classes) if category_of_class(c) in PERSONAL_CATEGORIES)


def merge_classes(*sources: Iterable[object] | None) -> list[str]:
    """Union of several declarations (workflow row + definition), cleaned, sorted."""
    merged: list[str] = []
    for source in sources:
        merged.extend(_clean(source if isinstance(source, (list, tuple, set)) else ()))
    return sorted(set(merged))


__all__ = ["BUSINESS", "CATEGORIES", "CLASS_CATEGORY", "PERSONAL", "PERSONAL_CATEGORIES",
           "SENSITIVE", "UNCLASSIFIED", "category_of", "category_of_class", "merge_classes",
           "personal_classes"]
