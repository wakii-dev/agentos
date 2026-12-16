"""The catalog pin decision for one served segment."""

from __future__ import annotations

from .client_wire import GuardPlaneError, SegmentResult


def catalog_decision(stored_pin: str | None, result: SegmentResult) -> str:
    """Only ``keep`` leaves the tool enabled: the pin must equal the served hash.

    An error-free description block is ``blocked`` whatever the pin; an
    ``invalid_tool`` segment is ``changed`` so an upstream cannot escape its pin
    by making its schema unparseable; a result whose hash differs from the pin
    is ``changed`` even when it carries an error; any other per-segment error
    is no verdict and raises ``GuardPlaneError``.
    """
    if result.error is None and result.action == "block":
        return "blocked"
    if (
        result.catalog_hash is not None
        and stored_pin is not None
        and result.catalog_hash != stored_pin
    ):
        return "changed"
    if result.error == "invalid_tool":
        return "changed"
    if result.error is not None:
        raise GuardPlaneError(result.error)
    if result.catalog_hash is None:
        raise GuardPlaneError("bad_response")
    if stored_pin is None:
        return "new"
    return "keep" if result.catalog_hash == stored_pin else "changed"
