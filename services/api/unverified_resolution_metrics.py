"""Bounded-cardinality metrics for the ER-3 API and lifecycle."""
from prometheus_client import Counter, Histogram

QUESTION_READ_SECONDS = Histogram(
    "unverified_question_read_seconds", "Latency of authenticated question reads"
)
QUESTION_READS = Counter(
    "unverified_question_reads_total", "Question reads by bounded outcome", ["outcome"]
)
ANSWER_ACCEPT_SECONDS = Histogram(
    "unverified_answer_accept_seconds", "Latency of atomic answer acceptance"
)
ANSWER_ACCEPTS = Counter(
    "unverified_answer_accepts_total", "Answer acceptance by bounded outcome", ["outcome"]
)


def observe_read(elapsed: float, outcome: str) -> None:
    QUESTION_READ_SECONDS.observe(max(0.0, elapsed))
    QUESTION_READS.labels(outcome=outcome).inc()


def observe_accept(elapsed: float, outcome: str) -> None:
    ANSWER_ACCEPT_SECONDS.observe(max(0.0, elapsed))
    ANSWER_ACCEPTS.labels(outcome=outcome).inc()
