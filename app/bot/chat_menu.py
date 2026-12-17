from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from app.messengers.protocol import Messenger
from app.models import Chat, Platform, Subscription
from app.storage import Storage


Screen = tuple[str, InlineKeyboardMarkup]
PAGE_SIZE = 8
CANCEL = ("Отменить", "cancel")
MY_CHATS = ("Мои чаты", "mine")


def keyboard(*buttons: tuple[str, str]) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=text, callback_data=action)]
        for text, action in buttons
    ])


@dataclass
class Draft:
    chat: Chat
    prompt: str = ""
    minutes: int = 0
    editing: str = ""


class ChatMenu:
    def __init__(
        self, messenger: Messenger, storage: Storage, timezone: ZoneInfo, platform: Platform
    ) -> None:
        self.platform = platform
        self.messenger = messenger
        self.storage = storage
        self.timezone = timezone
        self.chats: dict[str, Chat] = {}
        self.query = ""
        self.step = ""
        self.draft: Draft | None = None

    async def open(self) -> Screen:
        chats = self.saved_chats()
        if chats:
            return self.list_chats(chats, "mine")
        return self.list_chats(await self.messenger.list_chats(), "add")

    def saved_chats(self) -> list[Chat]:
        return [item.chat for item in self.storage.list_all(self.platform)]

    def card_is_open(self, chat_id: str) -> bool:
        return self.step == "card" and self.draft is not None and self.draft.chat.id == chat_id

    # выдает лист чатов
    def list_chats(self, chats: list[Chat], step: str) -> Screen:
        self.chats = {chat.id: chat for chat in chats}
        self.step = step
        self.draft = None
        self.query = ""
        return self.page(0)

    # обрабатывает перелистывание страниц в выборе чатов
    def page(self, number: int) -> Screen:
        chats = [chat for chat in self.chats.values() if self.query in chat.title.casefold()]
        start = number * PAGE_SIZE
        visible = chats[start:start + PAGE_SIZE]
        buttons = [(chat.title or chat.id, f"pick:{chat.id}") for chat in visible]
        if number > 0:
            buttons.append(("← Предыдущие", f"page:{number - 1}"))
        if start + PAGE_SIZE < len(chats):
            buttons.append(("Следующие →", f"page:{number + 1}"))

        if self.step == "mine":
            text = f"Мои чаты · {len(chats)}" if chats else "Пока нет подключённых чатов."
            buttons.append(("Добавить чат", "add"))
        else:
            text = "Выбери чат или отправь часть названия для поиска."
            if self.query:
                text = f"Найдено чатов · {len(chats)}. Выбери чат или уточни поиск."
                buttons.append(("Сбросить поиск", "clear"))
            if not chats:
                text = "Чатов не найдено. Отправь другую часть названия."
            buttons.append(MY_CHATS)
        if len(chats) > PAGE_SIZE:
            pages = (len(chats) + PAGE_SIZE - 1) // PAGE_SIZE
            text += f"\nСтраница {number + 1} из {pages}"
        return text, keyboard(*buttons)

    #обрабатывает нажатия
    async def press(self, action: str) -> Screen:
        name, _, value = action.partition(":")
        if name == "settings":
            platform, _, chat_id = value.partition(":")
            if platform != self.platform:
                return "Этот источник не подключён.", keyboard(MY_CHATS)
            return await self.settings("card", chat_id)
        if name == "mine":
            return self.list_chats(self.saved_chats(), "mine")
        if name == "add":
            return self.list_chats(await self.messenger.list_chats(), "add")
        if name == "clear":
            self.query = ""
            return self.page(0)
        if name == "page" and value.isdecimal():
            return self.page(int(value))
        if name == "pick" and value in self.chats:
            saved_chat = self.storage.get(self.platform, value)
            if saved_chat:
                return self.card(saved_chat)
            if self.step == "add":
                self.draft = Draft(self.chats[value])
                return self.ask_prompt(self.draft)
            return "Этот чат уже отключён.", keyboard(MY_CHATS)

        draft = self.draft
        if draft is None:
            return await self.open()
        if name == "cancel" and not draft.editing and self.step != "remove":
            return await self.open()
        if name == "prompt":
            return self.ask_prompt(draft)
        if name == "interval":
            return self.ask_interval(draft)
        if name == "custom":
            return "Введи интервал в минутах.", keyboard(("Назад", "interval"), CANCEL)
        if name == "minutes" and self.step == "interval":
            return await self.write(value)
        if name == "save" and self.step == "confirm":
            return await self.save(draft)
        return await self.settings(name, draft.chat.id)

    #обрабатывает написанные сообщения
    async def write(self, text: str) -> Screen:
        text = text.strip()
        if self.step == "add":
            self.query = text.casefold()
            return self.page(0)

        draft = self.draft
        if draft and self.step == "prompt":
            if not text or len(text) > 3000:
                return "Напиши правило", keyboard(CANCEL)
            draft.prompt = text
            if draft.editing == "prompt":
                return self.preview(draft)
            return self.ask_interval(draft)
        if draft and self.step == "interval":
            if not text.isdecimal() or len(text) > 9 or int(text) == 0:
                return "Введи целое число минут", keyboard(("Назад", "interval"), CANCEL)
            draft.minutes = int(text)
            return self.preview(draft)
        if draft and self.step == "confirm":
            return self.preview(draft)
        return await self.open()

    # спрашивает за чем следить в чате
    def ask_prompt(self, draft: Draft) -> Screen:
        self.step = "prompt"
        text = f"{draft.chat.title}\n\nЧто важно заметить в этом чате?"
        if draft.prompt:
            text += f"\n\nТекущее правило\n{draft.prompt}"
        else:
            text += "\nНапример, сообщай о переносах пар и сроках сдачи работ."
        if draft.editing:
            return text, keyboard(CANCEL)
        return text, keyboard(("Назад", "add"), CANCEL)

    # предлагает выбрать интервал проверки
    def ask_interval(self, draft: Draft) -> Screen:
        self.step = "interval"
        text = f"{draft.chat.title}\n\nВыбери интервал или отправь число минут."
        if draft.minutes:
            text += f"\nСейчас каждые {draft.minutes} мин."
        buttons = [
            ("15 мин", "minutes:15"), ("30 мин", "minutes:30"), ("1 час", "minutes:60"),
            ("Свой интервал", "custom"),
        ]
        if not draft.editing:
            buttons.append(("Назад", "prompt"))
        return text, keyboard(*buttons, CANCEL)


    def preview(self, draft: Draft) -> Screen:
        self.step = "confirm"
        text = f"{draft.chat.title}\nКаждые {draft.minutes} мин\n\n{draft.prompt}"
        if not draft.editing:
            text += "\n\nВ сводки попадут только сообщения после сохранения."
        back = draft.editing or "interval"
        return text, keyboard(("Сохранить", "save"), ("Назад", back), CANCEL)

    # сохраняет подписку на чат
    async def save(self, draft: Draft) -> Screen:
        interval = timedelta(minutes=draft.minutes)
        if draft.editing:
            item = self.storage.get(self.platform, draft.chat.id)
            if item is None:
                return "Этот чат уже отключён.", keyboard(MY_CHATS)
            if draft.editing == "prompt":
                item.prompt = draft.prompt
            else:
                item.interval_minutes = draft.minutes
                item.next_check_at = datetime.now(UTC) + interval
            self.storage.update(item)
        else:
            try:
                cursor = await self.messenger.current_cursor(draft.chat.id)
            except PermissionError:
                return "Чат недоступен. Выбери другой чат.", keyboard(("Выбрать чат", "add"), MY_CHATS)
            item = Subscription(
                platform=self.platform,
                chat=draft.chat,
                prompt=draft.prompt,
                interval_minutes=draft.minutes,
                cursor=cursor,
                next_check_at=datetime.now(UTC) + interval,
            )
            self.storage.add(item)
        return self.card(item)

    # карточка диалога
    def card(self, item: Subscription) -> Screen:
        self.step = "card"
        self.draft = Draft(item.chat, item.prompt, item.interval_minutes)
        text = f"{item.chat.title}\nКаждые {item.interval_minutes} мин\n\n{item.prompt}\n\n"
        buttons = []
        if item.status == "paused":
            text += "На паузе. После возобновления учту сообщения за время паузы."
            toggle = ("Возобновить", "resume")
        elif item.status == "access_lost":
            text += "Доступ к чату потерян."
            toggle = ("Проверить доступ", "retry")
        else:
            buttons.append(("Проверить сейчас", f"check_now:{item.chat.id}"))
            next_check = item.next_check_at.astimezone(self.timezone)
            text += f"Следующая проверка {next_check:%d.%m в %H:%M}"
            toggle = ("Приостановить", "pause")
        return text, keyboard(
            *buttons,
            ("Изменить правило", "edit_prompt"), ("Изменить интервал", "edit_interval"),
            toggle, ("Отключить чат", "remove"), MY_CHATS,
        )

    # обрабатывает действия с подпиской
    async def settings(self, action: str, chat_id: str) -> Screen:
        item = self.storage.get(self.platform, chat_id)
        if item is None:
            return "Этот чат уже отключён.", keyboard(MY_CHATS)
        if action == "edit_prompt":
            self.draft = Draft(item.chat, item.prompt, item.interval_minutes, "prompt")
            return self.ask_prompt(self.draft)
        if action == "edit_interval":
            self.draft = Draft(item.chat, item.prompt, item.interval_minutes, "interval")
            return self.ask_interval(self.draft)
        if action == "remove":
            self.step = "remove"
            text = f"Отключить «{item.chat.title}»?"
            return text, keyboard(("Отключить", "confirm_remove"), CANCEL)
        if action == "confirm_remove" and self.step == "remove":
            self.storage.remove(self.platform, chat_id)
            return self.list_chats(self.saved_chats(), "mine")
        if action == "pause":
            item.status = "paused"
            self.storage.update(item)
        if action in ("resume", "retry"):
            if action == "retry":
                try:
                    await self.messenger.current_cursor(chat_id)
                except PermissionError:
                    return "Чат всё ещё недоступен.", keyboard(("Проверить доступ", "retry"), MY_CHATS)
            item.status = "active"
            item.next_check_at = datetime.now(UTC)
            self.storage.update(item)
        return self.card(item)
