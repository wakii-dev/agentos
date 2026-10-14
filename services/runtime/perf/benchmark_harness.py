"""pytest-benchmark wrapper for pandas vs polars comparison benchmarks."""

import functools
from typing import Any, Callable


def _run_with_backend(fn: Callable, backend: str, data_path: str, **kwargs) -> Any:
    """Execute fn after setting backend env."""
    import os

    old = os.environ.get("AGENTOPS_DF_BACKEND")
    os.environ["AGENTOPS_DF_BACKEND"] = backend
    try:
        return fn(data_path, **kwargs)
    finally:
        if old is None:
            os.environ.pop("AGENTOPS_DF_BACKEND", None)
        else:
            os.environ["AGENTOPS_DF_BACKEND"] = old


def bench_reconcile(data_path: str):
    """Decorator: benchmark a reconciliation callable under both backends."""

    def decorator(fn: Callable):
        @functools.wraps(fn)
        def wrapper(benchmark):
            results = {}
            for backend in ("pandas", "polars"):
                results[backend] = benchmark.pedantic(
                    _run_with_backend,
                    args=(fn, backend, data_path),
                    rounds=5,
                    warmup_rounds=1,
                )
            return results

        return wrapper

    return decorator


def bench_transform(data_path: str):
    """Decorator: benchmark a transform callable under both backends."""

    def decorator(fn: Callable):
        @functools.wraps(fn)
        def wrapper(benchmark):
            results = {}
            for backend in ("pandas", "polars"):
                results[backend] = benchmark.pedantic(
                    _run_with_backend,
                    args=(fn, backend, data_path),
                    rounds=5,
                    warmup_rounds=1,
                )
            return results

        return wrapper

    return decorator


if __name__ == "__main__":
    import subprocess
    import sys

    sys.exit(subprocess.call(["pytest", __file__, "--benchmark-only"]))
