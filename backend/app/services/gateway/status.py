import asyncio
from typing import Literal

import httpx

ServiceState = Literal["ready", "unavailable"]


async def service_status(services: dict[str, str], timeout: float = 2.0) -> dict[str, ServiceState]:
    """Asks every service whether it is ready. One slow or dead service never fails the whole answer."""

    async with httpx.AsyncClient(timeout=timeout) as client:

        async def ask(url: str) -> ServiceState:
            try:
                response = await client.get(f"{url}/ready")
                return "ready" if response.is_success else "unavailable"
            except httpx.HTTPError:
                return "unavailable"

        states = await asyncio.gather(*map(ask, services.values()))
    return dict(zip(services, states, strict=True))
