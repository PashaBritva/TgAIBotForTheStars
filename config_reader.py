from enum import StrEnum, auto
from functools import lru_cache
from os import environ
from tomllib import load
from typing import Type, TypeVar

from pydantic import BaseModel, SecretStr, field_validator

ConfigType = TypeVar("ConfigType", bound=BaseModel)


class LogRenderer(StrEnum):
    JSON = auto()
    CONSOLE = auto()


class BotConfig(BaseModel):
    token: SecretStr
    ai_api_key: SecretStr
    owners: list
    friends: list = []
    subscription_plans: dict = {
        "basic": {"price": 100, "duration": 30},
        "premium": {"price": 250, "duration": 60},
        "pro": {"price": 500, "duration": 90}
    }


class LogConfig(BaseModel):
    show_datetime: bool
    datetime_format: str
    show_debug_logs: bool
    time_in_utc: bool
    use_colors_in_console: bool
    renderer: LogRenderer

    @field_validator('renderer', mode="before")
    @classmethod
    def log_renderer_to_lower(cls, v: str):
        return v.lower()


class Config(BaseModel):
    bot: BotConfig
    logs: LogConfig


@lru_cache
def parse_config_file() -> dict:
    if environ.get('CONFIG_FILE_PATH') is not None:
        file_path = environ.get('CONFIG_FILE_PATH')
    else:
        file_path = "config.toml"

    if file_path is None:
        error = "Could not find settings file"
        raise ValueError(error)
    
    with open(file_path, "rb") as file:
        config_data = load(file)
    return config_data


@lru_cache
def get_config(model: Type[ConfigType], root_key: str) -> ConfigType:
    config_dict = parse_config_file()
    if root_key not in config_dict:
        error = f"Key {root_key} not found"
        raise ValueError(error)
    return model.model_validate(config_dict[root_key])