import httpx

from app.services.notify.delivery import VendorBusy, VendorUnavailable


class HttpVendor:
    def __init__(self, url: str) -> None:
        self.client = httpx.AsyncClient(base_url=url, timeout=5)

    async def _call(self, method: str, path: str, **kwargs) -> httpx.Response:
        try:
            response = await self.client.request(method, path, **kwargs)
            if response.status_code == 429:
                raise VendorBusy
            if response.status_code != 404:
                response.raise_for_status()
            return response
        except httpx.HTTPError as error:
            raise VendorUnavailable(str(error)) from error

    async def send(self, channel: str, message_id: str, to: str, text: str) -> None:
        await self._call("POST", f"/{channel}/messages", json={"id": message_id, "to": to, "text": text})

    async def delivered(self, channel: str, message_id: str) -> bool:
        response = await self._call("GET", f"/{channel}/messages/{message_id}")
        return response.status_code == 200 and response.json()["delivered"]
