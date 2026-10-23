"""One way to mount routers on an isolated FastAPI app in tests.

A bare ``FastAPI()`` lacks the production exception handlers. So an ``AppException``
raised by a permission check, such as ``require_permission`` raising ``Forbidden``,
reaches Starlette's default handler and comes back as a 500 instead of the
canonical 403 problem envelope. The test then pins behaviour the real API never
has (TD-1313, TD-1212).

``isolated_app`` registers the SAME handlers ``services.api.app`` registers
(``error_handlers.register_error_handlers``), so an isolated app differs from the
real one only in which routers it carries.
"""
from __future__ import annotations

from fastapi import APIRouter, FastAPI

from services.api.error_handlers import register_error_handlers


def isolated_app(*routers: APIRouter) -> FastAPI:
    """A FastAPI app carrying ``routers`` plus the production error handlers."""
    app = FastAPI()
    register_error_handlers(app)
    for router in routers:
        app.include_router(router)
    return app
