"""Secrets are referenced by name and resolved from the environment at call time; values are never stored."""

import os
import re

from evalops.core.errors import InvalidInputError

_NAME = re.compile(r"^[A-Z][A-Z0-9_]{0,63}$")


class SecretResolver:
    def __init__(self, prefix: str) -> None:
        self._prefix = prefix

    def resolve(self, name: str) -> str:
        if not _NAME.match(name):
            raise InvalidInputError("secret names are upper case letters, digits and underscores")
        value = os.environ.get(f"{self._prefix}{name}")
        if not value:
            raise InvalidInputError(f"secret '{name}' is not set on this deployment")
        return value
