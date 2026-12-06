"""Real mail and WhatsApp are only used for addresses and numbers that are meant to get them."""

import asyncio
from urllib.parse import parse_qs

import httpx
import pytest

from app.services.notify.delivery import VendorBusy, VendorUnavailable
from app.services.notify.whatsapp import TwilioWhatsApp, international
from app.shared.mail import MailSettings, RoutingMailer, SmtpMailer, made_up


@pytest.mark.parametrize(
    "address", ["demo@example.com", "scanning@parikshahub.test", "a@mail.EXAMPLE.test", "b@x.invalid"]
)
def test_made_up_addresses_are_recognised(address):
    assert made_up(address)


@pytest.mark.parametrize("address", ["someone@gmail.com", "a@example.co.in", "a@contest.io"])
def test_other_addresses_are_real(address):
    assert not made_up(address)


class Box:
    def __init__(self):
        self.got = []

    async def send(self, to, subject, text):
        self.got.append(to)


def test_a_real_server_never_gets_made_up_addresses():
    real, test = Box(), Box()
    mailer = RoutingMailer(real, test)
    asyncio.run(mailer.send("demo@example.com", "s", "t"))
    asyncio.run(mailer.send("someone@gmail.com", "s", "t"))
    assert (real.got, test.got) == (["someone@gmail.com"], ["demo@example.com"])


def test_routing_is_used_only_when_a_real_server_is_named():
    assert isinstance(MailSettings(smtp_host="mail").mailer(), SmtpMailer)
    assert isinstance(MailSettings(smtp_host="smtp.example.net").mailer(), RoutingMailer)


@pytest.mark.parametrize("written", ["9876543210", "+91 98765 43210", "919876543210"])
def test_one_number_however_written(written):
    assert international(written) == "919876543210"


class Simulator:
    def __init__(self):
        self.sent, self.asked = [], []

    async def send(self, channel, message_id, to, text):
        self.sent.append((channel, to))

    async def delivered(self, channel, message_id):
        self.asked.append(message_id)
        return True


class Memory:
    def __init__(self):
        self.values = {}

    async def set(self, key, value, ex=None):
        self.values[key] = value.encode()

    async def get(self, key):
        return self.values.get(key)


def whatsapp(handler, simulator=None):
    client = httpx.AsyncClient(base_url="https://twilio.test/", transport=httpx.MockTransport(handler))
    return TwilioWhatsApp(
        simulator or Simulator(), Memory(), "AC1", "t", "whatsapp:+1", "98765 43210", client=client
    )


def test_a_listed_number_is_sent_through_twilio_and_its_receipt_read():
    seen = []

    def answer(request):
        seen.append(request)
        if request.method == "POST":
            return httpx.Response(201, json={"sid": "SM1"})
        return httpx.Response(200, json={"status": "delivered"})

    simulator = Simulator()
    vendor = whatsapp(answer, simulator)

    async def go():
        await vendor.send("whatsapp", "m1", "9876543210", "hello")
        return await vendor.delivered("whatsapp", "m1")

    assert asyncio.run(go())
    assert parse_qs(seen[0].content.decode())["To"] == ["whatsapp:+919876543210"]
    assert seen[1].url.path.endswith("Messages/SM1.json")
    assert simulator.sent == [] and simulator.asked == []


@pytest.mark.parametrize(("channel", "number"), [("whatsapp", "9000000001"), ("sms", "9876543210")])
def test_everything_else_goes_to_the_simulator(channel, number):
    def never(request):
        raise AssertionError("Twilio must not be called")

    simulator = Simulator()
    vendor = whatsapp(never, simulator)

    async def go():
        await vendor.send(channel, "m2", number, "hello")
        await vendor.delivered(channel, "m2")

    asyncio.run(go())
    assert simulator.sent == [(channel, number)] and simulator.asked == ["m2"]


@pytest.mark.parametrize(("status", "error"), [(429, VendorBusy), (401, VendorUnavailable)])
def test_a_refusal_is_reported_to_the_sender(status, error):
    vendor = whatsapp(lambda request: httpx.Response(status, json={"message": "no"}))
    with pytest.raises(error):
        asyncio.run(vendor.send("whatsapp", "m3", "9876543210", "hello"))
