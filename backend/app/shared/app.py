import asyncio
from collections.abc import Awaitable, Callable
from contextlib import asynccontextmanager
from typing import Literal

from fastapi import FastAPI, Response
from pydantic import BaseModel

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
) -> FastAPI:
    """Base web app: /health says the process is up, /ready says its dependencies answer."""

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        yield
        if on_stop:
            await on_stop()

    app = FastAPI(title=f"ParikshaHub {name}", lifespan=lifespan)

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
