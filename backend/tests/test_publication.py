import asyncio
import time
from datetime import UTC, date, datetime, timedelta
from hashlib import sha256
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.services.notify import delivery
from app.services.notify.models import Contact, Notification
from app.services.notify.pace import RedisPace
from app.services.results import publication
from app.shared.consumer import handle_once
from app.shared.events import Event
from app.shared.lookup import lookup_hash
from app.shared.mail import MailUnavailable
from app.shared.models import OutboxEvent
from app.shared.posts import POSTS
from app.simulators.messaging.main import create_simulator
from tests.test_payments import FakeClock

BORN = date(2000, 1, 15)
NOW = datetime(2026, 12, 5, 6, 0, tzinfo=UTC)
APPLICANTS = [uuid4() for _ in range(5)]
TOKEN = "token"


def event(type, payload):
    return Event(type=type, occurred_at=NOW, aggregate_id="1", payload=payload, trace_id="t")


def prepared(revision, ids, release_at, total):
    return event(
        "ResultsPrepared",
        {
            "revision": revision,
            "reason": "key",
            "release_at": release_at.isoformat(),
            "total": total,
            "rows": [
                {
                    "applicant_id": str(i),
                    "token_hash": sha256(TOKEN.encode()).hexdigest(),
                    "lookup_hash": lookup_hash(f"PH26-{i.hex[:8]}", BORN),
                    "result": {"normalised": f"{revision}.00", "rank": 1},
                }
                for i in ids
            ],
        },
    )


@pytest.mark.integration
async def test_nothing_is_visible_before_the_minute_or_before_every_row_arrived(sessions):
    clock = FakeClock()
    release = clock.time + timedelta(hours=1)
    first = prepared(1, APPLICANTS[:3], release, 5)
    await handle_once(sessions, "r", first, publication.store_rows)

    async def seen(token=TOKEN):
        return await publication.lookup(sessions, clock, APPLICANTS[0], token)

    assert await seen("guess") is None
    clock.advance(hours=2)
    assert await seen() == {"published": False}  # two rows still missing
    await handle_once(sessions, "r", prepared(1, APPLICANTS[2:], release, 5), publication.store_rows)
    clock.advance(hours=-1, minutes=-1)
    assert await seen() == {"published": False}
    assert await publication.announce_due(sessions, clock) == 0
    clock.advance(minutes=2)
    assert (await seen())["revision"] == 1
    assert await publication.announce_due(sessions, clock) == 5
    assert await publication.announce_due(sessions, clock) == 0

    await handle_once(sessions, "r", prepared(2, APPLICANTS, clock.time, 5), publication.store_rows)
    answer = await seen()
    assert answer["revision"] == 2 and [r["revision"] for r in answer["earlier_revisions"]] == [1]
    async with sessions() as session:
        assert len((await session.scalars(select(OutboxEvent))).all()) == 1


@pytest.mark.integration
async def test_a_result_is_found_by_registration_number_and_birth_date_only_after_release(sessions):
    clock = FakeClock()
    await handle_once(
        sessions, "r", prepared(1, APPLICANTS[:2], clock.time + timedelta(hours=1), 2), publication.store_rows
    )
    number = f"PH26-{APPLICANTS[0].hex[:8]}"

    async def found(registration_no=number, born=BORN):
        return await publication.find(sessions, clock, lookup_hash(registration_no, born))

    assert await found() is None  # not released: the same answer as for a stranger
    clock.advance(hours=2)
    assert (await found())["revision"] == 1
    assert await found(f" {number.lower()} ") is not None
    assert await found(born=date(2000, 1, 16)) is None
    assert await found("PH26-00000000") is None


class LossyVendor:
    def __init__(self, lose):
        self.lose = lose  # channels that accept and never deliver
        self.sends: list[tuple[str, str]] = []

    async def send(self, channel, message_id, to, text):
        self.sends.append((channel, message_id))

    async def delivered(self, channel, message_id):
        return (channel, message_id) in self.sends and channel not in self.lose


async def known(sessions, ids, email=""):
    """FeeSettled has arrived for these people, so they can be reached."""
    async with sessions.begin() as session:
        session.add_all(Contact(applicant_id=i, mobile="9000000001", email=email) for i in ids)


def phone_rows(rows):
    return [r for r in rows if r.channel != delivery.MAIL]


class Mailbox:
    def __init__(self, down=False):
        self.down, self.sent = down, []

    async def send(self, to, subject, text):
        self.sent.append((to, subject, text))
        if self.down:
            raise MailUnavailable("off")


@pytest.mark.integration
@pytest.mark.parametrize("lose", [(), ("whatsapp",), ("whatsapp", "sms")])
async def test_each_channel_is_used_at_most_once_and_silence_moves_to_the_other(sessions, lose):
    clock, vendor = FakeClock(), LossyVendor(lose)
    await known(sessions, APPLICANTS)
    notice = event("ResultPublished", {"revision": 1, "applicant_ids": [str(i) for i in APPLICANTS]})
    for consumer in ("n", "n", "other"):  # redelivered, and handled twice
        await handle_once(sessions, consumer, notice, delivery.queue_notices)
    for _ in range(4):
        await delivery.send_once(sessions, clock, vendor)
        clock.advance(minutes=1)
        await delivery.check_once(sessions, clock, vendor)

    assert len(vendor.sends) == len(set(vendor.sends)) == len(APPLICANTS) * (1 + min(len(lose), 1))
    async with sessions() as session:
        rows = (await session.scalars(select(Notification))).all()
    delivered = {r.applicant_id for r in rows if r.status == "DELIVERED"}
    assert len(delivered) == (0 if len(lose) == 2 else len(APPLICANTS))


@pytest.mark.integration
async def test_a_replaced_card_is_notified_once_and_is_not_confused_with_a_result(sessions):
    clock, vendor = FakeClock(), LossyVendor(())
    await known(sessions, APPLICANTS[:1])
    replaced = event("AdmitCardsReplaced", {"cards": [{"applicant_id": str(APPLICANTS[0]), "version": 1}]})
    result = event("ResultPublished", {"revision": 1, "applicant_ids": [str(APPLICANTS[0])]})
    for consumer in ("cards", "cards", "again"):
        await handle_once(sessions, consumer, replaced, delivery.queue_card_notices)
    await handle_once(sessions, "results", result, delivery.queue_notices)
    for _ in range(3):
        await delivery.send_once(sessions, clock, vendor)
        clock.advance(minutes=1)
        await delivery.check_once(sessions, clock, vendor)
    assert len(vendor.sends) == len(set(vendor.sends)) == 2
    async with sessions() as session:
        rows = phone_rows(await session.scalars(select(Notification)))
        assert sorted(r.kind for r in rows) == ["card", "result"]


@pytest.mark.integration
async def test_payment_and_card_release_reach_the_candidate_once_by_phone_and_mail(sessions):
    clock, vendor, mail = FakeClock(), LossyVendor(()), Mailbox()
    who = APPLICANTS[0]
    released = event("AdmitCardsIssued", {"cards": [{"applicant_id": str(who), "version": 1}]})
    await handle_once(sessions, "cards", released, delivery.queue_card_notices)
    # The card news overtook the payment news: nothing is sent to an unknown address.
    assert await delivery.send_once(sessions, clock, vendor) == 0
    assert await delivery.mail_once(sessions, clock, mail) == 0

    key = sha256(TOKEN.encode()).hexdigest()
    paid = event(
        "FeeSettled",
        {"applicant_id": str(who), "mobile": "9000000001", "email": "a@example.com", "token_hash": key},
    )
    for consumer in ("intake", "intake", "again"):
        await handle_once(sessions, consumer, paid, delivery.record_contact)
    await handle_once(sessions, "cards-again", released, delivery.queue_card_notices)
    for _ in range(3):
        clock.advance(minutes=1)
        await delivery.send_once(sessions, clock, vendor)
        await delivery.mail_once(sessions, clock, mail)
        await delivery.check_once(sessions, clock, vendor)
    assert len(vendor.sends) == len(set(vendor.sends)) == 2
    assert sorted(subject for _, subject, _ in mail.sent) == ["Fee received", "Your admit card is ready"]
    assert {to for to, _, _ in mail.sent} == {"a@example.com"}

    messages = await delivery.own_messages(sessions, who, key)
    assert sorted(m["kind"] for m in messages) == ["paid", "released"]
    assert all(m["channels"] == {"mail": "MAILED", "whatsapp": "DELIVERED"} for m in messages)
    assert await delivery.own_messages(sessions, who, sha256(b"guess").hexdigest()) is None
    assert await delivery.own_messages(sessions, APPLICANTS[1], key) is None
    told = await delivery.statuses(sessions, [who, APPLICANTS[1]])
    assert told[str(who)] == {"mail": "MAILED", "whatsapp": "DELIVERED"} and told[str(APPLICANTS[1])] == {}


@pytest.mark.integration
async def test_a_mail_that_may_have_gone_is_not_sent_again(sessions):
    clock, mail = FakeClock(), Mailbox(down=True)
    await known(sessions, APPLICANTS[:1], email="a@example.com")
    await known(sessions, APPLICANTS[1:2])  # no address
    result = event("ResultPublished", {"revision": 1, "applicant_ids": [str(i) for i in APPLICANTS[:2]]})
    await handle_once(sessions, "results", result, delivery.queue_notices)
    for _ in range(3):
        clock.advance(minutes=1)
        await delivery.mail_once(sessions, clock, mail)
    assert len(mail.sent) == 1
    async with sessions() as session:
        rows = await session.scalars(select(Notification).where(Notification.channel == delivery.MAIL))
        assert sorted(r.status for r in rows) == ["NO_ADDRESS", "UNCONFIRMED"]


@pytest.mark.integration
async def test_a_department_sees_only_visible_selections_for_its_own_posts(sessions):
    clock = FakeClock()
    mine = next(p.code for p in POSTS if p.department == "Revenue")
    other = next(p.code for p in POSTS if p.department != "Revenue")
    notice = prepared(1, APPLICANTS[:3], clock.time + timedelta(hours=1), 3)
    for rank, (row, post) in enumerate(zip(notice.payload["rows"], [mine, other, None], strict=True), 1):
        row["result"] = {"normalised": "50.00", "rank": rank, "post": post}
    await handle_once(sessions, "r", notice, publication.store_rows)

    assert (await publication.selections(sessions, clock, "Revenue"))["selected"] == []
    clock.advance(hours=2)
    selected = (await publication.selections(sessions, clock, "Revenue"))["selected"]
    assert [s["applicant_id"] for s in selected] == [str(APPLICANTS[0])]


class BusyVendor(LossyVendor):
    """Refuses every message the first time because of its limit."""

    def __init__(self):
        super().__init__(())
        self.refused: set = set()

    async def send(self, channel, message_id, to, text):
        if message_id not in self.refused:
            self.refused.add(message_id)
            raise delivery.VendorBusy
        await super().send(channel, message_id, to, text)


@pytest.mark.integration
async def test_a_message_the_vendor_refused_waits_and_goes_on_the_same_channel(sessions):
    clock, vendor = FakeClock(), BusyVendor()
    await known(sessions, APPLICANTS)
    notice = event("ResultPublished", {"revision": 1, "applicant_ids": [str(i) for i in APPLICANTS]})
    await handle_once(sessions, "results", notice, delivery.queue_notices)
    assert await delivery.send_once(sessions, clock, vendor) == len(APPLICANTS)
    assert vendor.sends == []
    assert await delivery.send_once(sessions, clock, vendor) == 0  # not at once
    for _ in range(3):
        clock.advance(minutes=1)
        await delivery.send_once(sessions, clock, vendor)
        await delivery.check_once(sessions, clock, vendor)
    assert len(vendor.sends) == len(set(vendor.sends)) == len(APPLICANTS)
    assert {channel for channel, _ in vendor.sends} == {"whatsapp"}


def test_the_sms_vendor_refuses_more_than_its_limit():
    client = TestClient(create_simulator())
    client.put("/faults", json={"sms_per_second": 3})
    sent = [client.post("/sms/messages", json={"id": str(i), "to": "9", "text": "t"}) for i in range(5)]
    assert [r.status_code for r in sent] == [200, 200, 200, 429, 429]
    ledger = client.get("/ledger").json()
    assert (ledger["messages"], ledger["refused"]["sms"], ledger["most_in_a_second"]["sms"]) == (3, 2, 3)


@pytest.mark.integration
async def test_copies_of_the_worker_stay_together_under_the_limit(redis):
    await redis.delete("pace:sms")
    pace = RedisPace(redis, {"sms": 100})
    started = time.monotonic()
    await asyncio.gather(*(pace.wait("sms") for _ in range(30)), pace.wait("whatsapp"))
    assert 0.25 <= time.monotonic() - started < 2
