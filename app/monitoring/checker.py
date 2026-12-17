from collections.abc import Awaitable, Callable
from dataclasses import replace
from datetime import datetime, timedelta

from app.messengers.protocol import Messenger
from app.models import Subscription
from app.monitoring.analyzer import Analyzer
from app.monitoring.digest import format_digest
from app.storage import Storage

SendDigest = Callable[[Subscription, str], Awaitable[None]]

# просматривает чат
async def check_subscription(
    subscription: Subscription,
    messenger: Messenger,
    analyzer: Analyzer,
    storage: Storage,
    send_digest: SendDigest,
    checked_at: datetime,
) -> tuple[int, bool]:
    batch = await messenger.read_new(subscription.chat.id, subscription.cursor)
    messages = [message for message in batch.messages if message.text.strip()]
    findings = await analyzer.analyze(subscription.prompt, messages)
    digest = format_digest(subscription, messages, findings, checked_at, analyzer.timezone)
    if digest:
        await send_digest(subscription, digest)

    updated = replace(
        subscription,
        cursor=batch.next_cursor,
        last_checked_at=checked_at,
        next_check_at=checked_at + timedelta(minutes=subscription.interval_minutes),
    )
    storage.update(updated)
    return len(messages), bool(digest)
