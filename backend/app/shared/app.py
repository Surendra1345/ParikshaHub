import asyncio
import os
from collections.abc import Awaitable, Callable
from contextlib import asynccontextmanager
from typing import Literal

from fastapi import FastAPI, Request, Response
from pydantic import BaseModel

from app.shared.logs import configure_logging
from app.shared.trace import HEADER, use_trace_id

ReadinessCheck = Callable[[], Awaitable[None]]


class Health(BaseModel):
    service: str
    status: Literal["ok"] = "ok"


class Readiness(BaseModel):
    service: str
    status: Literal["ready", "not-ready"]
    checks: dict[str, Literal["ok", "failed"]]


def create_app(
    name: str,
    checks: dict[str, ReadinessCheck] | None = None,
    on_stop: Callable[[], Awaitable[None]] | None = None,
    on_start: Callable[[], Awaitable[None]] | None = None,
) -> FastAPI:
    """Base web app: /health says the process is up, /ready says its dependencies answer."""

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        if on_start:
            await on_start()
        yield
        if on_stop:
            await on_stop()

    # The description of every endpoint is in docs/openapi.yaml; a running service shows it only if asked.
    shown = os.environ.get("API_DOCS") == "true"
    app = FastAPI(
        title=f"ParikshaHub {name}",
        lifespan=lifespan,
        docs_url="/docs" if shown else None,
        redoc_url=None,
        openapi_url="/openapi.json" if shown else None,
    )

    configure_logging()

    @app.middleware("http")
    async def trace(request: Request, call_next):
        trace_id = use_trace_id(request.headers.get(HEADER))
        response = await call_next(request)
        response.headers[HEADER] = trace_id
        return response

    @app.get("/health")
    async def health() -> Health:
        return Health(service=name)

    @app.get("/ready")
    async def ready(response: Response) -> Readiness:
        async def run(check: ReadinessCheck) -> Literal["ok", "failed"]:
            try:
                await asyncio.wait_for(check(), timeout=3)
                return "ok"
            except Exception:
                # The reason is left out of the response so connection details never leak.
                return "failed"

        results = dict(
            zip(checks or {}, await asyncio.gather(*map(run, (checks or {}).values())), strict=True)
        )
        is_ready = all(state == "ok" for state in results.values())
        response.status_code = 200 if is_ready else 503
        return Readiness(service=name, status="ready" if is_ready else "not-ready", checks=results)

    return app
