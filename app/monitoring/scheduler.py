from datetime import datetime

import httpx
from aiogram.exceptions import TelegramAPIError
from telethon import errors

from app.messengers.protocol import Messenger
from app.models import Platform, Subscription
from app.monitoring.analyzer import Analyzer
from app.monitoring.checker import SendDigest, check_subscription
from app.storage import Storage

CHECK_ERRORS = (
    OSError,
    httpx.HTTPError,
    TelegramAPIError,
    errors.RPCError,
    ValueError,
    RuntimeError,
)

# планировщик проверок
class Scheduler:
    def __init__(self, storage: Storage, analyzer: Analyzer) -> None:
        self.storage = storage
        self.analyzer = analyzer
        self.running: set[tuple[Platform, str]] = set()

    async def check(
        self, item: Subscription, messenger: Messenger, send: SendDigest, now: datetime
    ) -> str:
        key = (item.platform, item.chat.id)
        if key in self.running:
            return "Уже проверяю этот чат."

        self.running.add(key)
        try:
            count, sent = await check_subscription(
                item, messenger, self.analyzer, self.storage, send, now
            )
        except PermissionError as error:
            if error.filename:
                raise
            item.status = "access_lost"
            self.storage.update(item)
            return f"Доступ к чату «{item.chat.title}» потерян."
        except errors.UnauthorizedError:
            raise
        except CHECK_ERRORS:
            return "Не удалось проверить чат."
        finally:
            self.running.remove(key)

        if sent:
            return ""
        if count == 0:
            return "Новых сообщений нет."
        return f"Проверено сообщений · {count}. Важного нет."

    async def check_due(
        self, now: datetime, platform: Platform, messenger: Messenger, send: SendDigest
    ) -> None:
        for item in self.storage.list_due(now):
            if self.storage.get(platform, item.chat.id) != item:
                continue
            result = await self.check(item, messenger, send, now)
            if item.status == "access_lost":
                try:
                    await send(item, result)
                except (TelegramAPIError, OSError):
                    continue
