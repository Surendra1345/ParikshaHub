import logging

import httpx
from fastapi import APIRouter, Request, Response

from app.shared.trace import HEADER as TRACE
from app.shared.trace import current_trace_id

FORWARDED = (
    "content-type",
    "x-account-token",
    "x-applicant-token",
    "x-signature",
    "x-staff-token",
    "x-sha256",
)

log = logging.getLogger("parikshahub.gateway")


def build_proxy(prefix: str, upstream: str) -> APIRouter:
    """Passes requests to a service unchanged, adding the trace ID."""
    router = APIRouter()
    client = httpx.AsyncClient(
        base_url=upstream, timeout=120
    )  # activating a full allocation checks every seat first

    @router.api_route(f"/{prefix}/{{path:path}}", methods=["GET", "POST"])
    async def forward(path: str, request: Request) -> Response:
        headers = {k: v for k, v in request.headers.items() if k in FORWARDED}
        headers[TRACE] = current_trace_id()
        body = await request.body()
        # A read can safely be sent again, for example after the service closed an idle connection.
        attempts = 2 if request.method == "GET" else 1
        for attempt in range(1, attempts + 1):
            try:
                answer = await client.request(
                    request.method,
                    f"/{path}",
                    content=body,
                    headers=headers,
                    params=request.query_params,
                )
                break
            except httpx.HTTPError as error:
                log.warning("%s did not answer %s /%s: %r", prefix, request.method, path, error)
                if attempt == attempts:
                    return Response('{"detail":"service unavailable"}', 502, media_type="application/json")
        return Response(answer.content, answer.status_code, media_type=answer.headers.get("content-type"))

    return router
