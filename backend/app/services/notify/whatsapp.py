"""Real WhatsApp messages through Twilio, for listed numbers only.

Every other number goes to the vendor simulator: demo and test candidates carry made-up mobile
numbers, and some of those may belong to real people.
"""

import logging

import httpx
from redis.asyncio import Redis

from app.services.notify.delivery import Vendor, VendorBusy, VendorUnavailable

log = logging.getLogger("parikshahub.whatsapp")

TWILIO = "https://api.twilio.com/2010-04-01/Accounts/"
COUNTRY = "91"
REMEMBER = 7 * 86400


def international(mobile: str) -> str:
    """ "98765 43210", "+91 98765 43210" and "919876543210" are one number."""
    digits = "".join(c for c in mobile if c.isdigit())
    return COUNTRY + digits if len(digits) == 10 else digits


class TwilioWhatsApp:
    """Wraps the simulator and takes over the WhatsApp channel for the listed numbers."""

    def __init__(
        self,
        others: Vendor,
        redis: Redis,
        account: str,
        token: str,
        sender: str,
        numbers: str,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self.others, self.redis, self.sender = others, redis, sender
        self.numbers = {international(n) for n in numbers.split(",") if n.strip()}
        self.client = client or httpx.AsyncClient(
            base_url=f"{TWILIO}{account}/", auth=(account, token), timeout=10
        )

    async def _call(self, method: str, path: str, **kwargs) -> dict:
        try:
            response = await self.client.request(method, path, **kwargs)
            if response.status_code == 429:
                raise VendorBusy
            if response.is_error:
                # Twilio's reason names the mistake (wrong token, sender or number) and holds no secret.
                log.warning("Twilio refused: %s %s", response.status_code, response.text[:300])
            response.raise_for_status()
            return response.json()
        except (httpx.HTTPError, ValueError) as error:
            raise VendorUnavailable(type(error).__name__) from error

    async def send(self, channel: str, message_id: str, to: str, text: str) -> None:
        number = international(to)
        if channel != "whatsapp" or number not in self.numbers:
            await self.others.send(channel, message_id, to, text)
            return
        sent = await self._call(
            "POST", "Messages.json", data={"From": self.sender, "To": f"whatsapp:+{number}", "Body": text}
        )
        # Kept outside the process, so the receipt can still be asked for after a restart.
        await self.redis.set(f"whatsapp:sid:{message_id}", sent["sid"], ex=REMEMBER)

    async def delivered(self, channel: str, message_id: str) -> bool:
        sid = await self.redis.get(f"whatsapp:sid:{message_id}") if channel == "whatsapp" else None
        if sid is None:
            return await self.others.delivered(channel, message_id)
        sid = sid.decode() if isinstance(sid, bytes) else sid
        found = await self._call("GET", f"Messages/{sid}.json")
        return found["status"] in ("delivered", "read")
