"""Outgoing email behind a provider interface.

MVP decision (approved): no email service. In development the console provider
prints mails to stdout so you can click reset/invitation links locally. In
production the default is `disabled`, which logs that a mail was skipped *without*
its body, because reset links are credentials. A real provider (e.g. a free-tier
transactional email API) can be added later behind the same `send()`.
"""

from dataclasses import dataclass, field
from typing import Protocol

import structlog

log = structlog.get_logger(__name__)


@dataclass(frozen=True)
class Mail:
    to: str
    subject: str
    body: str


class MailProvider(Protocol):
    async def send(self, mail: Mail) -> None: ...


class ConsoleMailProvider:
    async def send(self, mail: Mail) -> None:
        print(f"\n--- mail to {mail.to}: {mail.subject} ---\n{mail.body}\n---\n")  # noqa: T201


@dataclass
class MemoryMailProvider:
    outbox: list[Mail] = field(default_factory=list)

    async def send(self, mail: Mail) -> None:
        self.outbox.append(mail)


class DisabledMailProvider:
    async def send(self, mail: Mail) -> None:
        log.warning("mail_disabled", subject=mail.subject)


def build_mail_provider(kind: str, env: str) -> MailProvider:
    if kind == "memory":
        return MemoryMailProvider()
    if kind == "console" and env == "development":
        return ConsoleMailProvider()
    return DisabledMailProvider()
