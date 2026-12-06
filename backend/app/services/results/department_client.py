"""Sends a signed notice to a department's server."""

import time

import httpx

from app.services.results.departments import Refused
from app.shared.departments import department_secret, signed_headers


class HttpDepartments:
    def __init__(self, url: str, secret: str) -> None:
        self.client = httpx.AsyncClient(base_url=url, timeout=5)
        self.secret = secret

    async def deliver(self, code: str, body: bytes) -> None:
        headers = signed_headers(department_secret(self.secret, code), body, int(time.time()))
        try:
            response = await self.client.post(
                f"/departments/{code}/notices",
                content=body,
                headers={"content-type": "application/json", **headers},
            )
            response.raise_for_status()
        except httpx.HTTPError as error:
            raise Refused(type(error).__name__) from error
