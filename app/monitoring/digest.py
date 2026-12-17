from datetime import datetime
from zoneinfo import ZoneInfo

from app.models import Finding, Message, Subscription


# форматируем период проверки
def format_period(
    last_checked_at: datetime | None,
    checked_at: datetime,
    timezone: ZoneInfo,
) -> str:
    end = checked_at.astimezone(timezone)
    if last_checked_at is None:
        return f"проверено в {end:%H:%M}"

    start = last_checked_at.astimezone(timezone)
    if start.date() != end.date():
        return f"{start:%d.%m %H:%M}–{end:%d.%m %H:%M}"

    return f"{start:%H:%M}–{end:%H:%M}"


# выводим ссылку или номер сообщения со временем
def format_source(message: Message, timezone: ZoneInfo) -> str:
    if message.link:
        return message.link

    sent_at = message.sent_at.astimezone(timezone)
    return f"№{message.id} ({sent_at:%H:%M})"


# форматируем находку
def format_finding(
    finding: Finding,
    messages_by_id: dict[str, Message],
    timezone: ZoneInfo,
) -> str:
    sources = [
        format_source(messages_by_id[source_id], timezone)
        for source_id in finding.source_ids
    ]
    label = "Источник" if len(sources) == 1 else "Источники"
    return f"{finding.summary}\n{label} · {', '.join(sources)}"


# форматируем конечное сообщение
def format_digest(
    subscription: Subscription,
    messages: list[Message],
    findings: list[Finding],
    checked_at: datetime,
    timezone: ZoneInfo,
) -> str | None:
    if not findings:
        return None

    period = format_period(subscription.last_checked_at, checked_at, timezone)
    platform = subscription.platform
    header = f"{subscription.chat.title} · {platform} · {period}"
    messages_by_id = {message.id: message for message in messages}
    sections = [header]

    for finding in findings:
        sections.append(format_finding(finding, messages_by_id, timezone))

    return "\n\n".join(sections)


def split_digest(text: str, limit: int = 4096) -> list[str]:
    if limit <= 0:
        raise ValueError("Лимит должен быть положительным")

    parts = []
    start = 0
    while len(text) - start > limit:
        end = text.rfind("\n\n", start, start + limit + 2)
        if end > start:
            parts.append(text[start:end])
            start = end + 2
        else:
            parts.append(text[start:start + limit])
            start += limit

    if start < len(text):
        parts.append(text[start:])
    return parts
