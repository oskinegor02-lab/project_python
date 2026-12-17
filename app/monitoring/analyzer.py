import json
from zoneinfo import ZoneInfo

import httpx
from pydantic import BaseModel

from app.config import AnalyzerConfig
from app.models import Finding, Message


class AnalysisResult(BaseModel, extra="forbid"):
    findings: list[Finding]


RESPONSE_FORMAT = {
    "type": "json_schema",
    "json_schema": {
        "name": "analysis_result",
        "strict": True,
        "schema": AnalysisResult.model_json_schema(),
    },
}


class Analyzer:
    def __init__(
        self,
        client: httpx.AsyncClient,
        config: AnalyzerConfig,
        timezone: ZoneInfo,
    ) -> None:
        self.client = client
        self.config = config
        self.timezone = timezone
        self.url = f"{config.url}/chat/completions"

    # отправляет запросы ллм
    async def analyze(self, prompt: str, messages: list[Message]) -> list[Finding]:
        if not messages:
            return []

        api_key = self.config.api_key.get_secret_value()
        if not api_key:
            raise ValueError("Укажи api_key в разделе [analyzer] файла config.toml")

        response = await self.client.post(
            self.url,
            headers={"Authorization": f"Bearer {api_key}"},
            json={
                "model": self.config.model,
                "messages": self.build_messages(prompt, messages),
                "response_format": RESPONSE_FORMAT,
                "temperature": self.config.temperature,
                "max_completion_tokens": self.config.max_tokens,
                "stream": False,
            },
            timeout=self.config.timeout,
        )
        response.raise_for_status()
        findings = parse_findings(response.json())
        validate_sources(messages, findings)
        return findings

    # строит сообщения
    def build_messages(self, prompt: str, messages: list[Message]) -> list[dict[str, str]]:
        chat = [
            {
                "id": message.id,
                "text": message.text,
                "time": message.sent_at.astimezone(self.timezone).isoformat(timespec="minutes"),
                "author": message.author,
            }
            for message in messages
        ]
        transcript = json.dumps(chat, ensure_ascii=False)
        request = (
            f"Переписка в JSON:\n{transcript}\n\n"
            f"Запрос владельца: {prompt}\n"
            "Учитывай только прямо подтверждённые в переписке факты по этому запросу."
        )
        return [
            {"role": "system", "content": self.config.instructions},
            {"role": "user", "content": request},
        ]

# проверяет есть ли в переписке сообщения с id из ответа модели
def validate_sources(messages: list[Message], findings: list[Finding]) -> None:
    message_ids = {message.id for message in messages}

    for finding in findings:
        for source_id in finding.source_ids:
            if source_id not in message_ids:
                raise ValueError(f"В этой проверке нет сообщения с ID {source_id}")

#парсит находки
def parse_findings(data: object) -> list[Finding]:
    if not isinstance(data, dict):
        raise ValueError("Неверный формат ответа модели")

    choices = data.get("choices")
    if not isinstance(choices, list) or not choices:
        raise ValueError("В ответе модели нет вариантов")

    choice = choices[0]
    if not isinstance(choice, dict) or choice.get("finish_reason") != "stop":
        raise ValueError("Модель не завершила ответ")

    message = choice.get("message")
    if not isinstance(message, dict) or message.get("refusal"):
        raise ValueError("Модель не вернула результат анализа")

    content = message.get("content")
    if not isinstance(content, str):
        raise ValueError("В ответе модели нет текста")

    return AnalysisResult.model_validate_json(content, strict=True).findings
