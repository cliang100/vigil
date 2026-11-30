"""Monitors and alert channels, defined in one YAML file."""

import os
import re
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import urlparse

import yaml
from pydantic import BaseModel, Field, TypeAdapter, field_validator, model_validator

ENV_VAR = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}")


class MonitorBase(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    interval: int = Field(60, ge=10, le=86_400)
    timeout: float = Field(10, gt=0, le=60)
    # Consecutive results needed to open or close an incident, so one blip doesn't page anyone.
    fail_after: int = Field(3, ge=1, le=20)
    recover_after: int = Field(2, ge=1, le=20)


class HttpMonitor(MonitorBase):
    type: Literal["http"] = "http"
    url: str
    method: Literal["GET", "HEAD", "POST"] = "GET"
    expect_status: int | None = Field(None, ge=100, le=599)
    contains: str | None = None
    headers: dict[str, str] = {}

    @field_validator("url")
    @classmethod
    def http_url(cls, url: str) -> str:
        parts = urlparse(url)
        if parts.scheme not in ("http", "https") or not parts.netloc:
            raise ValueError("must be an http(s) URL")
        return url

    @property
    def target(self) -> str:
        return self.url


class TcpMonitor(MonitorBase):
    type: Literal["tcp"] = "tcp"
    host: str = Field(min_length=1)
    port: int = Field(ge=1, le=65_535)

    @property
    def target(self) -> str:
        return f"{self.host}:{self.port}"


class TlsMonitor(MonitorBase):
    type: Literal["tls"] = "tls"
    host: str = Field(min_length=1)
    port: int = Field(443, ge=1, le=65_535)
    min_days: int = Field(14, ge=0, le=365)

    @property
    def target(self) -> str:
        return f"{self.host}:{self.port}"


MonitorSpec = Annotated[HttpMonitor | TcpMonitor | TlsMonitor, Field(discriminator="type")]
monitor_spec = TypeAdapter(MonitorSpec)


class Alert(BaseModel):
    type: Literal["webhook", "slack", "discord"]
    url: str


class Config(BaseModel):
    monitors: list[MonitorSpec] = []
    alerts: list[Alert] = []

    @model_validator(mode="after")
    def unique_names(self) -> "Config":
        names = [m.name for m in self.monitors]
        dupes = sorted({n for n in names if names.count(n) > 1})
        if dupes:
            raise ValueError(f"duplicate monitor names: {', '.join(dupes)}")
        return self


def expand_env(text: str) -> str:
    """Replaces ${VAR} with its value, so webhook URLs and tokens stay out of the file."""

    def sub(match: re.Match[str]) -> str:
        value = os.environ.get(match[1])
        if value is None:
            raise ValueError(f"environment variable {match[1]} is not set")
        return value

    return ENV_VAR.sub(sub, text)


def load_config(path: str | Path) -> Config:
    raw = yaml.safe_load(expand_env(Path(path).read_text())) or {}
    return Config.model_validate(raw)
