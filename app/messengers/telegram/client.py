from collections.abc import AsyncIterator
from typing import Any

from telethon import TelegramClient, errors, utils
from telethon.tl.custom.message import Message as TelegramMessage
from telethon.tl.types import PeerChannel, TypeInputPeer

from app.models import Chat, Message, MessageBatch

CHAT_ACCESS_ERRORS = (
    errors.ChannelPrivateError,
    errors.ChannelInvalidError,
    errors.ChatForbiddenError,
    errors.ChatIdInvalidError,
    errors.PeerIdInvalidError,
)

# приводит сообщение из тг к нашему формату
def to_message(item: TelegramMessage) -> Message | None:
    if not item.raw_text or not item.raw_text.strip():
        return None
    if item.date is None:
        raise ValueError("У сообщения нет даты")

    link = None
    if isinstance(item.peer_id, PeerChannel):
        link = f"https://t.me/c/{item.peer_id.channel_id}/{item.id}"

    return Message(
        id=str(item.id),
        text=item.raw_text,
        sent_at=item.date,
        author=utils.get_display_name(item.sender) or None,
        link=link,
    )


class TelegramMessenger:
    def __init__(self, client: TelegramClient, bot_id: int) -> None:
        self.client = client
        self.bot_id = bot_id
        self._peers: dict[str, TypeInputPeer] = {}

    # выдает чаты
    async def list_chats(self) -> list[Chat]:
        chats = []
        peers = {}
        async for dialog in self.client.iter_dialogs(ignore_migrated=True):
            if dialog.id == self.bot_id:
                continue
            chat_id = str(dialog.id)
            peers[chat_id] = dialog.input_entity
            chats.append(Chat(id=chat_id, title=dialog.title))
        self._peers = peers
        return chats

    # смотрит историю
    async def _history(self, chat_id: str, **options: Any) -> AsyncIterator[TelegramMessage]:
        if chat_id not in self._peers:
            await self.list_chats()
        peer = self._peers.get(chat_id)
        if peer is None:
            raise PermissionError("Чат недоступен")

        try:
            async for message in self.client.iter_messages(peer, **options):
                yield message
        except CHAT_ACCESS_ERRORS as error:
            self._peers.pop(chat_id, None)
            raise PermissionError("Чат недоступен") from error

    # возвращает id последнего сообщения в чате
    async def current_cursor(self, chat_id: str) -> str:
        async for message in self._history(chat_id, limit=1):
            return str(message.id)
        return "0"

    #читает новые сообщения
    async def read_new(self, chat_id: str, cursor: str) -> MessageBatch:
        start = int(cursor)
        end = int(await self.current_cursor(chat_id))
        if end <= start:
            return MessageBatch(messages=[], next_cursor=cursor)

        messages = []
        last_id = start
        async for item in self._history(chat_id, min_id=start, max_id=end + 1, reverse=True):
            last_id = item.id
            message = to_message(item)
            if message is not None:
                messages.append(message)

        if last_id != end:
            raise RuntimeError("История чата загружена не полностью")
        return MessageBatch(messages=messages, next_cursor=str(end))
