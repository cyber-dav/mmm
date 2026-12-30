"""Client configuration: one YAML file per client."""

from pathlib import Path
from typing import Literal, Self

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator


class StrictModel(BaseModel):
    """Base model that rejects unknown keys, so typos in the YAML surface."""

    model_config = ConfigDict(extra="forbid")


class ChannelConfig(StrictModel):
    """Settings of one paid channel."""

    name: str = Field(min_length=1)
    adstock: Literal["geometric", "weibull"] = "geometric"


class ClientConfig(StrictModel):
    """Everything that changes from one client to another."""

    client: str = Field(pattern=r"^[a-z0-9][a-z0-9_-]*$")
    frequency: Literal["weekly", "daily"] = "weekly"
    country: str = Field(default="ES", pattern=r"^[A-Z]{2}$")
    adstock_window: int = Field(default=8, gt=0)
    seed: int = 42
    channels: list[ChannelConfig] = Field(min_length=1)

    @model_validator(mode="after")
    def _unique_channels(self) -> Self:
        names = [channel.name for channel in self.channels]
        if len(names) != len(set(names)):
            raise ValueError("Hay canales repetidos en la configuración")
        return self


def load_config(path: Path) -> ClientConfig:
    """Read and validate a client configuration file."""
    return ClientConfig.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
