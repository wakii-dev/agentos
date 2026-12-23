"""Vision budget per image — how many soft tokens the model may spend on one picture
(spec ocr-core-quality R-2).

Gemma 4 on vLLM reads ``mm_processor_kwargs.max_soft_tokens`` (70/140/280/560/1120,
server default 280). Measured on the 82-image golden (S1): 280 ⇒ OCR recall 78.5%,
560 ⇒ 86.1%, 1120 ⇒ 88.5%. The value is an admin setting (``kb.ocr.*``, DB + audit),
chosen deterministically from the pixel size of the image — never from the model.

Three pieces, one owner each:
  * :func:`choose_image_tokens` — PURE rule ``(w, h) + settings → budget``;
  * :func:`load_budget` / :func:`image_tokens_for` / :func:`retry_image_tokens` — read
    the settings through the one runtime reader (``kb_settings_store.effective``);
  * :func:`carry_image_tokens` — keep the caller's budget on the gateway's OWN follow-up
    calls (structured-output recovery / json_schema path), which call ``svc.complete``
    without knowing about it. The wire key itself is set in one place,
    ``llm_openai_compat.invoke_openai_compat``.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

#: One megapixel = 10^6 pixels (the unit of ``kb.ocr.dense_min_megapixels``).
_PIXELS_PER_MEGAPIXEL = 1_000_000


@dataclass(frozen=True)
class ImageBudget:
    """The four ``kb.ocr.*`` budget settings, already typed."""

    image_tokens: int
    image_tokens_dense: int
    dense_min_megapixels: float
    image_tokens_retry: int


def choose_image_tokens(size: tuple[int, int] | None, budget: ImageBudget) -> int:
    """The budget for an image of ``size = (width, height)`` pixels.

    ``width × height ≥ dense_min_megapixels`` ⇒ ``image_tokens_dense``, else
    ``image_tokens``. ``size=None`` (pixels unknown to the caller, e.g. a url the
    server fetches itself) ⇒ ``image_tokens``. A non-positive or non-integer size is a
    caller bug and raises (fail loud, never a silent default)."""
    if size is None:
        return budget.image_tokens
    width, height = size
    for side in (width, height):
        if isinstance(side, bool) or not isinstance(side, int) or side <= 0:
            raise ValueError(f"image size must be two positive ints, got {size!r}")
    dense = width * height >= budget.dense_min_megapixels * _PIXELS_PER_MEGAPIXEL
    return budget.image_tokens_dense if dense else budget.image_tokens


def load_budget(store: Any = None) -> ImageBudget:
    """The current settings (DB override → code default) via the shared KB reader."""
    from services.runtime._engine_stub import _EngineRemoved
    effective = _EngineRemoved('effective')

    return ImageBudget(
        image_tokens=int(effective("kb.ocr.image_tokens", store)),
        image_tokens_dense=int(effective("kb.ocr.image_tokens_dense", store)),
        dense_min_megapixels=float(effective("kb.ocr.dense_min_megapixels", store)),
        image_tokens_retry=int(effective("kb.ocr.image_tokens_retry", store)),
    )


def image_tokens_for(size: tuple[int, int] | None, store: Any = None) -> int:
    """``choose_image_tokens`` on the current settings — what a caller passes as
    ``LLMService.complete(image_tokens=…)``."""
    return choose_image_tokens(size, load_budget(store))


def retry_image_tokens(store: Any = None) -> int:
    """The budget of a second, closer read (``kb.ocr.image_tokens_retry``)."""
    return load_budget(store).image_tokens_retry


class _BudgetedService:
    """``svc`` whose ``complete`` always carries ``image_tokens`` (other attrs pass through)."""

    def __init__(self, svc: Any, image_tokens: int) -> None:
        self._svc, self._image_tokens = svc, image_tokens

    def complete(self, **kwargs: Any) -> Any:
        return self._svc.complete(**{**kwargs, "image_tokens": self._image_tokens})

    def __getattr__(self, name: str) -> Any:
        return getattr(self._svc, name)


def carry_image_tokens(svc: Any, image_tokens: int | None) -> Any:
    """``svc`` itself when there is no budget (behaviour unchanged), else a view whose
    every ``complete`` call — first call, json_schema path, recovery retry — sends it."""
    return svc if image_tokens is None else _BudgetedService(svc, image_tokens)


__all__ = ["ImageBudget", "carry_image_tokens", "choose_image_tokens", "image_tokens_for",
           "load_budget", "retry_image_tokens"]
