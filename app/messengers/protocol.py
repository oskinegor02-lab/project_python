from typing import Protocol

from app.models import Chat, MessageBatch

# протокол по которому подключать все мессенджеры
class Messenger(Protocol):
    async def list_chats(self) -> list[Chat]: ...

    async def current_cursor(self, chat_id: str) -> str: ...

    async def read_new(self, chat_id: str, cursor: str) -> MessageBatch: ...
