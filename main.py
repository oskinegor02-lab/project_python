import argparse
import asyncio
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

import httpx
from aiogram import Bot
from aiogram.client.session.aiohttp import AiohttpSession

from app.bot.handlers import BotMenu
from app.config import load_config
from app.messengers.telegram.auth import connect_telegram
from app.monitoring.analyzer import Analyzer
from app.storage import Storage


async def run_schedule(menu: BotMenu) -> None:
    while True:
        await menu.check_due(datetime.now(UTC))
        await asyncio.sleep(30)


async def main(bot_mode: bool = False) -> None:
    config = load_config()
    if config.telegram is None:
        raise SystemExit("Добавь раздел [telegram] в config.toml")

    proxy = config.get_proxy()
    if bot_mode:
        token = config.telegram.bot_token.get_secret_value()
        if not token:
            raise SystemExit("Заполни bot_token в разделе [telegram]")
        session = AiohttpSession(proxy=proxy)
        async with (
            Bot(token, session=session) as bot,
            httpx.AsyncClient(proxy=proxy if config.proxy else None) as http,
        ):
            analyzer = Analyzer(http, config.analyzer, ZoneInfo(config.timezone))
            menu = BotMenu(config.telegram, bot, Storage(), analyzer, proxy=proxy)
            try:
                async with asyncio.TaskGroup() as tasks:
                    timer = tasks.create_task(run_schedule(menu))
                    await menu.dispatcher.start_polling(bot, close_bot_session=False)
                    timer.cancel()
            finally:
                await menu.close()
        return

    client = await connect_telegram(config.telegram, interactive=True, proxy=proxy)
    await client.disconnect()
    print("Telegram подключён. Сессия сохранена.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--bot", action="store_true", help="Запустить бота вместо входа в аккаунт")
    args = parser.parse_args()
    try:
        asyncio.run(main(bot_mode=args.bot))
    except (KeyboardInterrupt, EOFError):
        raise SystemExit("Вход отменён") from None
    except ValueError as error:
        raise SystemExit(str(error)) from None
