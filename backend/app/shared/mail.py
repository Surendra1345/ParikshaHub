"""Sending mail over SMTP. A local run delivers to the test mail server in Docker; a real server
is used by giving its address and a password in .env.
"""

import asyncio
import smtplib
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
                server.starttls()
            if self.user:
                server.login(self.user, self.password)
            server.send_message(message)


class MailSettings(BaseSettings):
    smtp_host: str = "mail"  # the test mail server in Docker
    smtp_port: int = 1025
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_starttls: bool = False
    mail_from: str = "ParikshaHub <no-reply@parikshahub.test>"

    def mailer(self) -> SmtpMailer:
        return SmtpMailer(
            self.smtp_host,
            self.smtp_port,
            self.mail_from,
            self.smtp_user,
            self.smtp_password,
            self.smtp_starttls,
        )
