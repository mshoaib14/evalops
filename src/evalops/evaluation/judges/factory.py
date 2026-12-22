"""Builds a judge's provider from its configuration. Every outbound call uses the guarded transport."""

from pathlib import Path

import httpx

from evalops.core.errors import InvalidInputError
from evalops.core.secrets import SecretResolver
from evalops.evaluation.judges.config import JudgeConfig
from evalops.evaluation.judges.providers import (
    AnthropicProvider,
    CompletionProvider,
    OpenAICompatibleProvider,
    RecordedProvider,
)


def build_provider(
    config: JudgeConfig,
    client: httpx.AsyncClient,
    secrets: SecretResolver,
    recordings: Path | None = None,
) -> CompletionProvider:
    if config.provider == "recorded":
        if recordings is None:
            raise InvalidInputError("a recorded judge needs a recordings file")
        return RecordedProvider.from_file(recordings)
    api_key = secrets.resolve(config.credential) if config.credential else None
    if config.provider == "anthropic":
        if api_key is None:
            raise InvalidInputError("an Anthropic judge needs a credential")
        return AnthropicProvider(client, api_key, config.base_url)
    if config.base_url is None:
        raise InvalidInputError("an OpenAI-compatible judge needs a base_url")
    return OpenAICompatibleProvider(client, api_key, config.base_url)
