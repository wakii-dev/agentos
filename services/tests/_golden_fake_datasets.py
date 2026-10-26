"""Generic double of the platform DATASET store for the offline golden engine (Stage 3).

A ``dataset_source`` / ``dataset_sink`` step compiles to the platform activity
``dataset_read`` / ``dataset_store`` (not an MCP tool): on kind it reads/writes
``domain.period_dataset_records``. Offline, the rows come from the GOLDEN CASE, through
the same control the mocks use — the golden declares the store as a mock server
(``golden_config.mock_servers["agentos-dataset"]``) and a case seeds it with
``mock.records["agentos-dataset"] = [{"dataset_id", "rows": [...], "period"?, "tenant"?}]``
(``POST /__records`` after ``/__reset``, exactly like MCP records). Every read / store is
counted as a call ``agentos-dataset.dataset_read`` / ``.dataset_store`` so a conclusion
can cite the dataset as its evidence (R-8 ``expect.evidence``).

Fail loud like the activity: an unknown dataset (or one of another tenant / period) is an
error, never an empty frame; a record without rows is refused when seeded. Not modelled:
PII masking per catalog policy, period coverage, version policy (the real activity's).
"""
from __future__ import annotations

import copy
from typing import Any

#: The mock-server key a golden uses for the platform dataset store.
DATASET_STORE = "agentos-dataset"
READ, STORE = "dataset_read", "dataset_store"
ACTIVITIES = frozenset({READ, STORE})


class DatasetStore:
    """The store's control surface (``reset`` / ``seed_records`` / ``stats``) + the two
    activities. One per golden engine; state is per case (``/__reset``)."""

    def __init__(self, server_key: str = DATASET_STORE) -> None:
        self.server_key = server_key
        self.reset()

    def reset(self) -> None:
        self._records: list[dict] = []
        self._calls: dict[str, int] = {}
        self.stored: list[dict] = []

    def set_mode(self, qualified: str, mode: str) -> None:
        raise ValueError(f"{self.server_key} has no fixture modes ({qualified}={mode})")

    def seed_records(self, records: Any) -> int:
        if not isinstance(records, list) or not records:
            raise ValueError(f"{self.server_key} records must be a non-empty list")
        for i, rec in enumerate(records):
            if (not isinstance(rec, dict) or not rec.get("dataset_id")
                    or not isinstance(rec.get("rows"), list)
                    or not all(isinstance(r, dict) for r in rec["rows"])):
                raise ValueError(f"{self.server_key} record [{i}] needs dataset_id + rows "
                                 "(a list of objects)")
        self._records.extend(copy.deepcopy(records))
        return len(self._records)

    def stats(self) -> dict[str, Any]:
        return {"calls": dict(self._calls), "modes": {}, "idempotency_keys": [],
                "writes": [], "records": len(self._records)}

    def _count(self, activity: str) -> None:
        key = f"{self.server_key}.{activity}"
        self._calls[key] = self._calls.get(key, 0) + 1

    def run(self, activity: str, config: dict, inputs: dict, tenant: str | None) -> dict:
        self._count(activity)
        if activity == READ:
            return self._read(config, tenant)
        rows = inputs.get("rows")
        if not isinstance(rows, list):
            raise ValueError("dataset_store: rows must be a table")
        self.stored.append({"config": copy.deepcopy(config), "rows": copy.deepcopy(rows)})
        return {"dataset_id": str((config.get("dataset") or {}).get("name") or "stored"),
                "rows_stored": len(rows)}

    def _read(self, config: dict, tenant: str | None) -> dict:
        ref = config.get("dataset_ref")
        if not isinstance(ref, dict) or ref.get("mode") != "catalog" or not ref.get("dataset_id"):
            raise ValueError("dataset_read: config.dataset_ref must be {mode: catalog, "
                             "dataset_id} offline")
        dataset_id, period = str(ref["dataset_id"]), config.get("period")
        found = [r for r in self._records if r["dataset_id"] == dataset_id
                 and r.get("period") in (None, period) and r.get("tenant") in (None, tenant)]
        if not found:
            raise ValueError(f"dataset_read: dataset_id {dataset_id!r} not found in run "
                             f"tenant catalog (period {period!r})")
        rows = [row for r in found for row in copy.deepcopy(r["rows"])]
        return {"frame": rows, "dataset_id": dataset_id, "rows_read": len(rows),
                "missing_dates": [], "tenant_id": tenant, "redaction_applied": False}


__all__ = ["ACTIVITIES", "DATASET_STORE", "DatasetStore"]
