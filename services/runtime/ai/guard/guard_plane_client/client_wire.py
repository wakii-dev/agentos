"""The request and verdict types of the check API."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Verdict:
    action: str
    category: str
    direction: str
    source: str
    policy_version: int
    tainted: bool
    text: str | None = None
    seal_line: str | None = None


@dataclass(frozen=True)
class Transform:
    span: tuple[int, int]
    mode: str
    kind: str | None


@dataclass(frozen=True)
class ScanStamp:
    detector_version: str
    policy_version: int
    action: str


@dataclass(frozen=True)
class DataSegment:
    id: str
    text: str
    source: str
    scan: ScanStamp | None = None


@dataclass(frozen=True)
class Isolation:
    tag: str
    system_line: str


@dataclass(frozen=True)
class SegmentResult:
    id: str
    action: str
    score: float
    spans: tuple[tuple[int, int], ...]
    scan_state: str | None
    isolated: str | None
    text: str | None = None
    transforms: tuple[Transform, ...] = ()
    catalog_hash: str | None = None
    error: str | None = None


@dataclass(frozen=True)
class DataVerdict:
    action: str
    category: str
    source: str
    policy_version: int
    detector_version: str
    tainted: bool
    isolation: Isolation | None
    segments: tuple[SegmentResult, ...]
    seal_line: str | None = None


class GuardPlaneError(Exception):
    """A check with no verdict; `code` is the server's error code or a local one."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code
