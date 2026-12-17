import tomllib
from urllib.request import getproxies

from pydantic import BaseModel, HttpUrl, SecretStr


class AnalyzerConfig(BaseModel, extra="forbid"):
    url: HttpUrl
    api_key: SecretStr
    model: str
    timeout: int
    temperature: float
    max_tokens: int
    instructions: str


class TelegramConfig(BaseModel, extra="forbid"):
    api_id: int
    api_hash: SecretStr
    bot_token: SecretStr = SecretStr("")


class Config(BaseModel, extra="forbid"):
    timezone: str
    proxy: SecretStr = SecretStr("")
    analyzer: AnalyzerConfig
    telegram: TelegramConfig | None = None

    def get_proxy(self) -> str | None:
        if self.proxy:
            return self.proxy.get_secret_value()

        proxies = getproxies()
        return proxies.get("https") or proxies.get("all")


def load_config(filename: str = "config.toml") -> Config:
    with open(filename, "rb") as file:
        data = tomllib.load(file)

    if not isinstance(data.get("analyzer"), dict):
        raise ValueError("В конфиге нужен раздел [analyzer]")

    return Config.model_validate(data)
