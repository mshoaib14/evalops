"""A judge is a versioned configuration: provider, model, prompt version and limits.

Changing any of these makes a new judge version, so results stay comparable
only with results from the same judge.
"""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

ProviderKind = Literal["anthropic", "openai_compatible", "recorded"]


class JudgeConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=120)
    version: str = Field(pattern=r"^\d+\.\d+\.\d+$")
    provider: ProviderKind
    model: str = Field(min_length=1, max_length=200)
    model_version: str | None = None
    base_url: str | None = Field(default=None, description="Defaults to the provider's public API.")
    credential: str | None = Field(
        default=None, description="Name of the secret holding the API key, never the key itself."
    )
    effort: Literal["low", "medium", "high", "xhigh", "max"] | None = Field(
        default=None, description="Anthropic effort level; omitted means the model's default."
    )
    temperature: float | None = Field(
        default=None, ge=0, le=2, description="OpenAI-compatible providers only; current Anthropic models refuse it."
    )
    max_output_tokens: int = Field(default=8000, ge=256, le=64000)
    timeout_seconds: float = Field(default=120.0, gt=0, le=600)
    price_per_million_input: float | None = Field(default=None, ge=0)
    price_per_million_output: float | None = Field(default=None, ge=0)

    @property
    def key(self) -> str:
        return f"{self.name}@{self.version}"
