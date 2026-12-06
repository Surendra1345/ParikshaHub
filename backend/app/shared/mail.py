"""Sending mail over SMTP. A local run delivers to the test mail server in Docker; a real server
is used by giving its address and a password in .env.
"""

import asyncio
import smtplib
import ssl
from email.message import EmailMessage

from pydantic_settings import BaseSettings

TIMEOUT = 10


class MailUnavailable(Exception):
    pass


class SmtpMailer:
    def __init__(
        self, host: str, port: int, sender: str, user: str = "", password: str = "", starttls: bool = False
    ) -> None:
        self.host, self.port, self.sender = host, port, sender
        self.user, self.password, self.starttls = user, password, starttls

    async def send(self, to: str, subject: str, text: str) -> None:
        message = EmailMessage()
        message["From"], message["To"], message["Subject"] = self.sender, to, subject
        message.set_content(text)
        # smtplib blocks, so it runs on a thread.
        try:
            await asyncio.to_thread(self._deliver, message)
        except (OSError, smtplib.SMTPException) as error:
            raise MailUnavailable(type(error).__name__) from error

    def _deliver(self, message: EmailMessage) -> None:
        with smtplib.SMTP(self.host, self.port, timeout=TIMEOUT) as server:
            if self.starttls:
                server.starttls(context=ssl.create_default_context())  # checks the certificate
            if self.user:
                server.login(self.user, self.password)
            server.send_message(message)


# Domains set aside for examples and tests. Demo candidates, staff alerts and scenario runs use them.
RESERVED_DOMAINS = ("example.com", "example.net", "example.org")
RESERVED_ENDINGS = (".example", ".invalid", ".localhost", ".test")


def made_up(address: str) -> bool:
    domain = address.rsplit("@", 1)[-1].strip().rstrip(">").lower()
    return domain in RESERVED_DOMAINS or domain.endswith(RESERVED_ENDINGS)


class RoutingMailer:
    """With a real mail server named, made-up addresses still go to the test mail server."""

    def __init__(self, real: SmtpMailer, test: SmtpMailer) -> None:
        self.real, self.test = real, test

    async def send(self, to: str, subject: str, text: str) -> None:
        await (self.test if made_up(to) else self.real).send(to, subject, text)


TEST_SERVER = "mail"  # the test mail server in Docker
TEST_PORT = 1025


class MailSettings(BaseSettings):
    smtp_host: str = TEST_SERVER
    smtp_port: int = TEST_PORT
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_starttls: bool = False
    mail_from: str = "ParikshaHub <no-reply@parikshahub.test>"

    def mailer(self) -> SmtpMailer | RoutingMailer:
        named = SmtpMailer(
            self.smtp_host,
            self.smtp_port,
            self.mail_from,
            self.smtp_user,
            self.smtp_password,
            self.smtp_starttls,
        )
        if self.smtp_host == TEST_SERVER:
            return named
        return RoutingMailer(named, SmtpMailer(TEST_SERVER, TEST_PORT, self.mail_from))
