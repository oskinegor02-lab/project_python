import asyncio
from datetime import UTC, datetime
from functools import partial

from aiogram import Bot, Dispatcher, F
from aiogram.types import CallbackQuery, Message
from telethon import TelegramClient, errors
from telethon.tl.types import User

from app.bot.chat_menu import ChatMenu, Screen, keyboard
from app.bot.delivery import check_now, send_digest
from app.config import TelegramConfig
from app.messengers.telegram.auth import connect_telegram
from app.messengers.telegram.client import TelegramMessenger
from app.models import Platform
from app.monitoring.analyzer import Analyzer
from app.monitoring.scheduler import Scheduler
from app.storage import Storage


LOGIN_TEXT = (
    "Войди в Telegram на компьютере с ботом. Запусти python main.py "
    "в терминале и после входа нажми кнопку ниже."
)
CHECK_BUTTON = keyboard(("Проверить подключение", "check"))


class BotMenu:
    def __init__(
        self,
        config: TelegramConfig,
        bot: Bot,
        storage: Storage,
        analyzer: Analyzer,
        proxy: str | None = None,
    ) -> None:
        self.config = config
        self.proxy = proxy
        self.bot = bot
        self.storage = storage
        self.analyzer = analyzer
        self.scheduler = Scheduler(storage, analyzer)
        self.connection_lock = asyncio.Lock()
        self.client: TelegramClient | None = None
        self.chats: ChatMenu | None = None
        self.menu_id: int | None = None
        self.dispatcher = Dispatcher()
        self.dispatcher.message.register(self.message, F.chat.type == "private", F.text)
        self.dispatcher.callback_query.register(self.button)

    async def close(self) -> None:
        if self.client:
            await self.client.disconnect()
        self.client = None
        self.chats = None
        self.menu_id = None

    async def message(self, message: Message) -> None:
        if not message.from_user or message.chat.id != message.from_user.id:
            return
        content = (message.text or "").strip()
        action = "start" if content == "/start" else "write"
        screen = await self.handle(message.chat.id, action, content)
        if screen:
            text, buttons = screen
            sent = await message.answer(text, reply_markup=buttons)
            self.menu_id = sent.message_id

    async def button(self, callback: CallbackQuery) -> None:
        message = callback.message
        if not isinstance(message, Message) or message.chat.type != "private":
            await callback.answer()
            return
        action = callback.data or ""
        from_digest = action.startswith("settings:")
        if not from_digest and action != "check" and message.message_id != self.menu_id:
            await callback.answer("Открой актуальное меню через /start")
            return
        command = action.partition(":")[0]
        if self.chats and self.chats.draft and command in ("check_now", "save", "pause", "confirm_remove"):
            key = (self.chats.platform, self.chats.draft.chat.id)
            if key in self.scheduler.running:
                await callback.answer("Уже проверяю этот чат. Попробуй чуть позже.")
                return
        if command == "check_now":
            await callback.answer("Проверяю чат…")
        else:
            await callback.answer("Проверяю подключение…" if action == "check" else None)
        if message.chat.id != callback.from_user.id:
            return
        screen = await self.handle(message.chat.id, action)
        if screen:
            text, buttons = screen
            if from_digest:
                sent = await message.answer(text, reply_markup=buttons)
                self.menu_id = sent.message_id
                return
            if message.text != text:
                await message.edit_text(text, reply_markup=buttons)
            self.menu_id = message.message_id

    async def account(self) -> tuple[int, ChatMenu] | None:
        async with self.connection_lock:
            if self.client is None:
                try:
                    self.client = await connect_telegram(self.config, proxy=self.proxy)
                except RuntimeError:
                    return None

            user = await self.client.get_me()
            if not isinstance(user, User):
                await self.close()
                return None

            if self.chats is None:
                messenger = TelegramMessenger(self.client, self.bot.id)
                self.chats = ChatMenu(messenger, self.storage, self.analyzer.timezone, Platform.TELEGRAM)
            return user.id, self.chats

    async def check_due(self, now: datetime) -> None:
        if not self.analyzer.config.api_key.get_secret_value():
            return
        try:
            if not self.storage.list_due(now):
                return
            account = await self.account()
            if account is None:
                return
            user_id, chats = account
            send = partial(send_digest, self.bot, user_id)
            await self.scheduler.check_due(now, chats.platform, chats.messenger, send)
        except (ValueError, OSError, errors.RPCError):
            await self.close()

    async def handle(self, user_id: int, action: str, text: str = "") -> Screen | None:
        try:
            try:
                account = await self.account()
            except ValueError:
                hint = (
                    "Заполни api_id и api_hash в config.toml. Войди через python main.py "
                    "и перезапусти бота."
                )
                return hint, CHECK_BUTTON
            if account is None:
                return LOGIN_TEXT, CHECK_BUTTON
            owner, chats = account
            if owner != user_id:
                return None

            if action in ("start", "check"):
                return await chats.open()
            if action == "write":
                return await chats.write(text)
            if action.startswith("check_now:"):
                chat_id = action.removeprefix("check_now:")
                return await check_now(self.bot, user_id, chats, self.scheduler, chat_id)
            return await chats.press(action)
        except errors.UnauthorizedError:
            await self.close()
            return LOGIN_TEXT, CHECK_BUTTON
        except (ConnectionError, TimeoutError, errors.RPCError):
            await self.close()
            return "Не удалось связаться с Telegram. Попробуй ещё раз.", CHECK_BUTTON
