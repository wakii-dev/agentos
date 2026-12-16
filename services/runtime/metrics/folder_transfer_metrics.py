"""Bounded-label metrics of ``folder_transfer`` (spec ``cowork-folder-transfer``)."""
from prometheus_client import Counter, Histogram

FILES = Counter("agentos_folder_transfer_files_total",
                "Files a folder transfer finished with, by what became of them", ["result"])
SEND_SECONDS = Histogram(
    "agentos_folder_transfer_send_seconds",
    "Link requested to answer from the machine, one try of one file",
    buckets=(1, 2, 5, 10, 20, 40, 80, 160, 320, 640))
