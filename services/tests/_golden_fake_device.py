"""Generic double of a MACHINE step (``activity: edge_dispatch``) for the offline golden
engine (factory S3i-gen).

On kind a machine step queues an ``edge_jobs`` row for the run actor's device and replays
the RECORDING named by ``inputs.recording_id`` (``ai/device_step``, ``devices/
replay_payload``). Offline, the result comes from the GOLDEN CASE through the same
control the mocks use: the golden declares ``golden_config.mock_servers["agentos-device"]``
and a case seeds ``mock.records["agentos-device"] = [{"recording_id", "outputs": {…}}]``.
Every dispatch is counted as a call ``agentos-device.replay_web`` (a conclusion may cite
it as evidence, R-8).

Fail loud like the real door: a step with NO recording is refused ``recording_missing``
(the generator never invents one — the workflow stays ``tested``), an unknown recording is
an error, never an empty file.
"""
from __future__ import annotations

import copy
from typing import Any

#: The mock-server key a golden uses for machine steps.
DEVICE_STORE = "agentos-device"
ACTIVITY = "edge_dispatch"


class DeviceStore:
    """Control surface (``reset`` / ``seed_records`` / ``stats``) + the machine step."""

    def __init__(self, server_key: str = DEVICE_STORE) -> None:
        self.server_key = server_key
        self.reset()

    def reset(self) -> None:
        self._records: list[dict] = []
        self._calls: dict[str, int] = {}

    def set_mode(self, qualified: str, mode: str) -> None:
        raise ValueError(f"{self.server_key} has no fixture modes ({qualified}={mode})")

    def seed_records(self, records: Any) -> int:
        if not isinstance(records, list) or not records or not all(
                isinstance(r, dict) and r.get("recording_id") and isinstance(r.get("outputs"), dict)
                for r in records):
            raise ValueError(f"{self.server_key} records need recording_id + outputs (object)")
        self._records.extend(copy.deepcopy(records))
        return len(self._records)

    def stats(self) -> dict[str, Any]:
        return {"calls": dict(self._calls), "modes": {}, "idempotency_keys": [],
                "writes": [], "records": len(self._records)}

    def run(self, inputs: dict) -> dict:
        kind = str(inputs.get("kind") or "")
        key = f"{self.server_key}.{kind}"
        self._calls[key] = self._calls.get(key, 0) + 1
        rid = inputs.get("recording_id")
        if not (isinstance(rid, str) and rid.strip()):
            raise ValueError(f"recording_missing: machine step {inputs.get('step_id')!r} has "
                             "no recording bound (a recording only comes from a real session)")
        found = [r for r in self._records if r["recording_id"] == rid]
        if not found:
            raise ValueError(f"recording {rid!r} not found")
        return copy.deepcopy(found[-1]["outputs"])


__all__ = ["ACTIVITY", "DEVICE_STORE", "DeviceStore"]
