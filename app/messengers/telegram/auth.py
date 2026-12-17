import os
from collections.abc import Awaitable
from typing import cast

from python_socks import parse_proxy_url
from telethon import TelegramClient
from telethon.sessions.sqlite import SQLiteSession

from app.config import TelegramConfig

# использует прокси
def set_proxy(client: TelegramClient, proxy: str | None) -> None:
    if proxy:
        kind, host, port, username, password = parse_proxy_url(proxy)
        client.set_proxy((kind, host, port, True, username or None, password or None))

# подключается к тг
async def connect_telegram(
    config: TelegramConfig, interactive: bool = False, proxy: str | None = None
) -> TelegramClient:
    api_hash = config.api_hash.get_secret_value()
    if not config.api_id or not api_hash:
        raise ValueError("Заполни api_id и api_hash в разделе [telegram]")

    filename = ".telegram/account.session"
    new_session = not os.path.isfile(filename)
    if new_session and not interactive:
        raise RuntimeError("Сессия Telegram не найдена. Запусти python main.py")

    os.makedirs(".telegram", mode=0o700, exist_ok=True)
    session = SQLiteSession(filename)
    session.save_entities = False
    client = TelegramClient(session, config.api_id, api_hash, raise_last_call_error=True)

    try:
        set_proxy(client, proxy)

        if interactive:
            await cast(Awaitable[TelegramClient], client.start())
        else:
            await client.connect()
            if not await client.is_user_authorized():
                raise RuntimeError("Сессия Telegram недействительна. Запусти python main.py")
        return client
    except BaseException:
        await client.disconnect()
        if new_session:
            session.delete()
        raise
