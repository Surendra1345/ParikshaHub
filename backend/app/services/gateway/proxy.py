import httpx
from fastapi import APIRouter, Request, Response

from app.shared.trace import HEADER as TRACE
from app.shared.trace import current_trace_id

FORWARDED = ("content-type", "x-applicant-token", "x-signature", "x-staff-token")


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
        try:
            answer = await client.request(
                request.method,
                f"/{path}",
                content=await request.body(),
                headers=headers,
                params=request.query_params,
            )
        except httpx.HTTPError:
            return Response('{"detail":"service unavailable"}', 502, media_type="application/json")
        return Response(answer.content, answer.status_code, media_type=answer.headers.get("content-type"))

    return router
