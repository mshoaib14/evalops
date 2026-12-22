"""Project API keys for CI and automation.

A key looks like ``eo_<lookup>_<secret>``. Only its SHA-256 hash is stored;
the lookup part finds the row, the hash comparison proves the key.
"""

import hashlib
import hmac
import re
import secrets
import string
from dataclasses import dataclass

from evalops.core.constants import API_KEYS
from evalops.core.errors import AuthenticationError

_LOOKUP_ALPHABET = string.ascii_lowercase + string.digits
_KEY_PATTERN = re.compile(rf"^{API_KEYS.prefix}_([a-z0-9]{{{API_KEYS.lookup_length}}})_([A-Za-z0-9_-]{{20,}})$")


@dataclass(frozen=True)
class IssuedKey:
    plaintext: str
    lookup: str
    digest: str


def key_digest(plaintext: str) -> str:
    return hashlib.sha256(plaintext.encode()).hexdigest()


def issue_key() -> IssuedKey:
    lookup = "".join(secrets.choice(_LOOKUP_ALPHABET) for _ in range(API_KEYS.lookup_length))
    plaintext = f"{API_KEYS.prefix}_{lookup}_{secrets.token_urlsafe(API_KEYS.secret_bytes)}"
    return IssuedKey(plaintext=plaintext, lookup=lookup, digest=key_digest(plaintext))


def lookup_of(plaintext: str) -> str:
    match = _KEY_PATTERN.match(plaintext)
    if match is None:
        raise AuthenticationError("malformed API key")
    return match.group(1)


def looks_like_api_key(token: str) -> bool:
    return token.startswith(f"{API_KEYS.prefix}_")


def digest_matches(plaintext: str, stored_digest: str) -> bool:
    return hmac.compare_digest(key_digest(plaintext), stored_digest)
