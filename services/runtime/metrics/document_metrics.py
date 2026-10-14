"""Bounded-label document acquisition and parsing metrics."""
from prometheus_client import Counter, Histogram

DOCUMENT_FETCH_SECONDS = Histogram(
    "agentops_document_fetch_seconds", "Document fetch/parse latency", ["phase", "format"]
)
DOCUMENT_FETCH_ERRORS = Counter(
    "agentops_document_fetch_errors_total", "Document fetch/parse errors", ["phase", "format", "reason"]
)
DOCUMENT_BYTES = Histogram(
    "agentops_document_bytes", "Document source bytes", ["format"]
)
