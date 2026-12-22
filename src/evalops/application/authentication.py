"""Turns a bearer credential into a principal: an OIDC access token, or a project API key."""

from datetime import UTC, datetime

from sqlalchemy import select

from evalops.core.errors import AuthenticationError
from evalops.domain.access import Scope
from evalops.infrastructure.database.models import ApiKey
from evalops.infrastructure.database.session import Database
from evalops.security.api_keys import digest_matches, looks_like_api_key, lookup_of
from evalops.security.principal import Principal
from evalops.security.tokens import TokenVerifier


async def principal_for_api_key(database: Database, plaintext: str) -> Principal:
    lookup = lookup_of(plaintext)
    async with database.key_lookup_session(lookup) as session:
        key = await session.scalar(select(ApiKey).where(ApiKey.key_prefix == lookup))
    if key is None or not digest_matches(plaintext, key.key_hash):
        raise AuthenticationError("invalid API key")
    now = datetime.now(UTC)
    if key.revoked_at is not None or (key.expires_at is not None and key.expires_at <= now):
        raise AuthenticationError("API key revoked or expired")
    return Principal(
        subject=f"api_key:{key.id}",
        organization_id=key.organization_id,
        kind="api_key",
        key_id=key.id,
        key_project_id=key.project_id,
        key_scopes=frozenset(Scope(scope) for scope in key.scopes),
    )


async def authenticate(database: Database, verifier: TokenVerifier | None, credential: str) -> Principal:
    if looks_like_api_key(credential):
        return await principal_for_api_key(database, credential)
    if verifier is None:
        raise AuthenticationError("sign-in is not configured on this deployment; use an API key")
    return await verifier.verify(credential)
