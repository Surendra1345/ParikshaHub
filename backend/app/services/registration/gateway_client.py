from typing import Protocol

import httpx


class GatewayUnavailable(Exception):
    """No answer we can trust. The charge may or may not have happened."""


class PaymentGateway(Protocol):
    async def create_order(self, order_id: str, reference: str, amount_paise: int) -> None: ...

    async def order_status(self, order_id: str) -> str:
        """SUCCESS, FAILED, PENDING or NOT_FOUND."""
        ...

    async def refund(self, order_id: str, idempotency_key: str, amount_paise: int) -> None: ...


class HttpPaymentGateway:
    def __init__(self, url: str, timeout: float = 2.0) -> None:
        self.client = httpx.AsyncClient(base_url=url, timeout=timeout)

    async def _send(self, method: str, path: str, **kwargs) -> httpx.Response:
        try:
            response = await self.client.request(method, path, **kwargs)
            if response.status_code != 404:
                response.raise_for_status()
            return response
        except httpx.HTTPError as error:
            raise GatewayUnavailable(str(error)) from error

    async def create_order(self, order_id: str, reference: str, amount_paise: int) -> None:
        body = {"order_id": order_id, "reference": reference, "amount_paise": amount_paise}
        response = await self._send("POST", "/orders", json=body)
        if response.status_code == 404:
            raise GatewayUnavailable("order endpoint not found")

    async def order_status(self, order_id: str) -> str:
        response = await self._send("GET", f"/orders/{order_id}")
        return "NOT_FOUND" if response.status_code == 404 else response.json()["status"]

    async def refund(self, order_id: str, idempotency_key: str, amount_paise: int) -> None:
        body = {"idempotency_key": idempotency_key, "amount_paise": amount_paise}
        response = await self._send("POST", f"/orders/{order_id}/refunds", json=body)
        if response.status_code == 404:
            raise GatewayUnavailable("order unknown to the gateway")

    async def close(self) -> None:
        await self.client.aclose()
