from datetime import UTC, datetime
from functools import partial

from aiogram import Bot
from aiogram.types import LinkPreviewOptions

from app.bot.chat_menu import MY_CHATS, ChatMenu, Screen, keyboard
from app.models import Subscription
from app.monitoring.digest import split_digest
from app.monitoring.scheduler import Scheduler

# отправляет важные новости
async def send_digest(bot: Bot, user_id: int, subscription: Subscription, text: str) -> None:
    action = f"settings:{subscription.platform}:{subscription.chat.id}"
    parts = split_digest(text)
    for number, part in enumerate(parts, start=1):
        buttons = keyboard(("Настроить чат", action)) if number == len(parts) else None
        await bot.send_message(
            user_id, part, reply_markup=buttons, link_preview_options=LinkPreviewOptions(is_disabled=True)
        )

# функция кнопки проверь сейчас
async def check_now(
    bot: Bot, user_id: int, menu: ChatMenu, scheduler: Scheduler, chat_id: str
) -> Screen | None:
    if not menu.card_is_open(chat_id):
        return None
    item = menu.storage.get(menu.platform, chat_id)
    if item is None:
        return "Этот чат уже отключён.", keyboard(MY_CHATS)
    if item.status != "active":
        return menu.card(item)

    if not scheduler.analyzer.config.api_key.get_secret_value():
        return "Заполни api_key в разделе [analyzer] в config.toml и перезапусти бота.", keyboard(MY_CHATS)

    send = partial(send_digest, bot, user_id)
    result = await scheduler.check(item, menu.messenger, send, datetime.now(UTC))
    if not menu.card_is_open(chat_id):
        return None

    updated = menu.storage.get(menu.platform, chat_id)
    if updated is None:
        return "Этот чат уже отключён.", keyboard(MY_CHATS)
    text, buttons = menu.card(updated)
    if result and updated.status != "access_lost":
        text = f"{result}\n\n{text}"
    return text, buttons
