from dataclasses import replace
from datetime import UTC, datetime

from pydantic import TypeAdapter

from app.models import Platform, Subscription


subscriptions_json = TypeAdapter(list[Subscription])
Subscriptions = dict[tuple[Platform, str], Subscription]


def to_utc(value: datetime) -> datetime:
    if value.utcoffset() is None:
        raise ValueError("Укажи часовой пояс для времени проверки")
    return value.astimezone(UTC)


class Storage:
    def __init__(self, filename: str = "subscriptions.json") -> None:
        self.filename = filename

    def _load(self) -> Subscriptions:
        try:
            with open(self.filename, "rb") as file:
                items = subscriptions_json.validate_json(file.read())
        except FileNotFoundError:
            return {}

        return {(item.platform, item.chat.id): item for item in items}

    def _save(self, subscriptions: Subscriptions) -> None:
        items = []
        for item in subscriptions.values():
            last_checked = item.last_checked_at
            normalized = replace(
                item,
                next_check_at=to_utc(item.next_check_at),
                last_checked_at=to_utc(last_checked) if last_checked else None,
            )
            items.append(normalized)

        data = subscriptions_json.dump_json(items, indent=2)
        with open(self.filename, "wb") as file:
            file.write(data)

    def add(self, subscription: Subscription) -> None:
        subscriptions = self._load()
        key = (subscription.platform, subscription.chat.id)
        if key in subscriptions:
            subscriptions[key].chat.title = subscription.chat.title
        else:
            subscriptions[key] = subscription
        self._save(subscriptions)

    def update(self, subscription: Subscription) -> None:
        subscriptions = self._load()
        key = (subscription.platform, subscription.chat.id)
        if key in subscriptions:
            subscriptions[key] = subscription
            self._save(subscriptions)

    def remove(self, platform: Platform, chat_id: str) -> None:
        subscriptions = self._load()
        if subscriptions.pop((platform, chat_id), None) is not None:
            self._save(subscriptions)

    def get(self, platform: Platform, chat_id: str) -> Subscription | None:
        return self._load().get((platform, chat_id))

    def list_all(self, platform: Platform) -> list[Subscription]:
        return [item for item in self._load().values() if item.platform == platform]

    def list_due(self, now: datetime) -> list[Subscription]:
        now = to_utc(now)
        due = [
            item for item in self._load().values()
            if item.status == "active" and item.next_check_at <= now
        ]
        return sorted(due, key=lambda item: (item.next_check_at, item.platform, item.chat.id))
