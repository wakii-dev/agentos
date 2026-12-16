"""The HTTP client of the check API."""

from __future__ import annotations

import httpx

from .client_wire import (
    DataSegment,
    DataVerdict,
    GuardPlaneError,
    Isolation,
    SegmentResult,
    Transform,
    Verdict,
)

TIMEOUT_MARGIN_S = 0.1
MAX_READ_TIMEOUT_S = 30.1


class GuardPlaneClient:
    def __init__(self, base_url: str, token: str, timeout_s: float = 1.0) -> None:
        self._timeout_s = timeout_s
        self._http = httpx.Client(
            base_url=base_url,
            headers={"Authorization": f"Bearer {token}"},
            timeout=timeout_s,
        )

    def check(
        self,
        *,
        surface: str,
        hook: str,
        text: str,
        context: str | None = None,
        tainted: bool = False,
        deadline_ms: int | None = None,
        binding: str | None = None,
    ) -> Verdict:
        body: dict = {"surface": surface, "hook": hook, "tainted": tainted}
        if deadline_ms is not None:
            body["deadline_ms"] = deadline_ms
        if binding is not None:
            body["binding"] = binding
        if context is not None:
            body["context"] = context
        body["segments"] = [{"id": "t", "trust": "user", "text": text}]
        data = self._post(body, deadline_ms)
        try:
            fields = {
                name: data[name]
                for name in Verdict.__dataclass_fields__
                if name not in ("text", "seal_line")
            }
            segments = data.get("segments") or [{}]
            return Verdict(**fields, text=segments[0].get("text"), seal_line=data.get("seal_line"))
        except (KeyError, TypeError, AttributeError) as exc:
            raise GuardPlaneError("bad_response") from exc

    def _post(self, body: dict, deadline_ms: int | None = None) -> dict:
        kwargs: dict = {}
        if deadline_ms is not None:
            read = min(
                max(self._timeout_s, deadline_ms / 1000 + TIMEOUT_MARGIN_S),
                MAX_READ_TIMEOUT_S,
            )
            kwargs["timeout"] = httpx.Timeout(self._timeout_s, read=read)
        try:
            response = self._http.post("/v1/check", json=body, **kwargs)
        except httpx.TimeoutException as exc:
            raise GuardPlaneError("timeout") from exc
        except httpx.HTTPError as exc:
            raise GuardPlaneError("transport") from exc
        try:
            data = response.json()
        except ValueError:
            data = None
        if response.status_code != 200:
            error = data.get("error") if isinstance(data, dict) else None
            code = error.get("code") if isinstance(error, dict) else None
            code = code if isinstance(code, str) else f"http_{response.status_code}"
            raise GuardPlaneError(code)
        return data

    def check_data(
        self,
        *,
        surface: str,
        hook: str,
        segments: list[DataSegment],
        tainted: bool,
        deadline_ms: int | None = None,
        binding: str | None = None,
    ) -> DataVerdict:
        body: dict = {"surface": surface, "hook": hook, "tainted": tainted}
        if deadline_ms is not None:
            body["deadline_ms"] = deadline_ms
        if binding is not None:
            body["binding"] = binding
        body["segments"] = [_segment_body(seg) for seg in segments]
        data = self._post(body, deadline_ms)
        try:
            raw = data.get("isolation")
            isolation = Isolation(raw["tag"], raw["system_line"]) if raw else None
            return DataVerdict(
                action=data["action"],
                category=data["category"],
                source=data["source"],
                policy_version=data["policy_version"],
                detector_version=data["detector_version"],
                tainted=data["tainted"],
                isolation=isolation,
                segments=tuple(_segment_result(seg) for seg in data["segments"]),
                seal_line=data.get("seal_line"),
            )
        except (KeyError, TypeError, ValueError, AttributeError) as exc:
            raise GuardPlaneError("bad_response") from exc


def _segment_result(seg: dict) -> SegmentResult:
    return SegmentResult(
        id=seg["id"],
        action=seg["action"],
        score=seg["score"],
        spans=tuple((start, end) for start, end in seg["spans"]),
        scan_state=seg.get("scan_state"),
        isolated=seg.get("isolated"),
        text=seg.get("text"),
        transforms=tuple(_transform(t) for t in seg.get("transforms", ())),
        catalog_hash=seg.get("catalog_hash"),
        error=seg.get("error"),
    )


def _transform(raw: dict) -> Transform:
    start, end = raw["span"]
    return Transform((start, end), raw["mode"], raw.get("kind"))


def _segment_body(seg: DataSegment) -> dict:
    body = {"id": seg.id, "trust": "untrusted", "source": seg.source, "text": seg.text}
    if seg.scan is not None:
        body["scan"] = {
            "detector_version": seg.scan.detector_version,
            "policy_version": seg.scan.policy_version,
            "action": seg.scan.action,
        }
    return body
