"""``X-Cowork-Device``: the machine a request comes from (#3325, ``runtime/devices/origin``).

A dependency of the routes that may start a run. ``async`` on purpose: it must run in the
request's own task, or the route would not see what it bound."""
from __future__ import annotations

from typing import Annotated

from fastapi import Header

HEADER = "X-Cowork-Device"


async def bind_origin_device(
    device_id: Annotated[str | None, Header(alias=HEADER)] = None,
) -> None:
    from ..runtime.devices.origin import claim_origin

    claim_origin(device_id)


__all__ = ["HEADER", "bind_origin_device"]
