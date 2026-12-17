from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Literal


class Platform(StrEnum):
    TELEGRAM = "telegram"


@dataclass
class Chat:
    id: str
    title: str


@dataclass
class Message:
    id: str
    text: str
    sent_at: datetime
    author: str | None = None
    link: str | None = None


@dataclass
class MessageBatch:
    messages: list[Message]
    next_cursor: str


@dataclass
class Finding:
    summary: str
    source_ids: list[str]

    def __post_init__(self) -> None:
        if not self.summary.strip():
            raise ValueError("Текст сводки не может быть пустым")
        if not self.source_ids:
            raise ValueError("Список источников не может быть пустым")


@dataclass
class Subscription:
    platform: Platform
    chat: Chat
    prompt: str
    interval_minutes: int
    cursor: str
    next_check_at: datetime
    last_checked_at: datetime | None = None
    status: Literal["active", "paused", "access_lost"] = "active"

    def __post_init__(self) -> None:
        if self.interval_minutes <= 0:
            raise ValueError("Интервал проверки должен быть больше нуля")
        if not self.prompt.strip():
            raise ValueError("Промпт не может быть пустым")
