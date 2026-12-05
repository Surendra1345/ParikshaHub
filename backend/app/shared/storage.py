"""Files in the S3-compatible store, over plain HTTP. Writing the same key again overwrites it."""

from typing import Protocol

import httpx


class Storage(Protocol):
    async def put(self, key: str, content: bytes, content_type: str) -> None: ...

    async def get(self, key: str) -> bytes | None: ...


class S3Storage:
    def __init__(self, url: str, bucket: str) -> None:
        self.bucket = bucket
        self.client = httpx.AsyncClient(base_url=url, timeout=10)
        self._ready = False

    async def put(self, key: str, content: bytes, content_type: str) -> None:
        if not self._ready:
            made = await self.client.put(f"/{self.bucket}")
            if made.status_code != 409:  # 409: it already exists
                made.raise_for_status()
            self._ready = True
        response = await self.client.put(
            f"/{self.bucket}/{key}", content=content, headers={"content-type": content_type}
        )
        response.raise_for_status()

    async def get(self, key: str) -> bytes | None:
        response = await self.client.get(f"/{self.bucket}/{key}")
        if response.status_code == 404:
            return None
        response.raise_for_status()
        return response.content

    async def close(self) -> None:
        await self.client.aclose()
