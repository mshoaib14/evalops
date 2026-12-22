"""Bearer token verification for tokens issued by an external OAuth 2.1 / OIDC provider.

EvalOps never issues tokens for people. It checks signature, issuer, audience,
expiry and the organization claim, and refuses everything else.
"""

import asyncio
from collections.abc import Mapping
from typing import Any, Protocol
from uuid import UUID

import jwt
from jwt import PyJWK, PyJWKClient

from evalops.core.constants import ORGANIZATION_OWNER_SCOPE, UNSAFE_TOKEN_ALGORITHMS
from evalops.core.errors import AuthenticationError
from evalops.security.principal import Principal


class SigningKeyResolver(Protocol):
    async def resolve(self, token: str) -> Any: ...


class JwksKeyResolver:
    """Fetches signing keys from the provider's JWKS endpoint, with caching."""

    def __init__(self, jwks_url: str, *, cache_seconds: int = 300) -> None:
        self._client = PyJWKClient(jwks_url, cache_keys=True, lifespan=cache_seconds, timeout=5)

    async def resolve(self, token: str) -> Any:
        try:
            signing_key = await asyncio.to_thread(self._client.get_signing_key_from_jwt, token)
        except jwt.PyJWKClientError as exc:
            raise AuthenticationError("signing key could not be resolved") from exc
        return signing_key.key


class StaticKeyResolver:
    """Resolves keys from a fixed JWKS document (tests, and providers without discovery)."""

    def __init__(self, jwks: Mapping[str, Any]) -> None:
        self._keys = {key["kid"]: PyJWK.from_dict(dict(key)).key for key in jwks["keys"]}

    async def resolve(self, token: str) -> Any:
        try:
            kid = jwt.get_unverified_header(token).get("kid")
        except jwt.InvalidTokenError as exc:
            raise AuthenticationError("malformed token") from exc
        if kid not in self._keys:
            raise AuthenticationError("unknown signing key")
        return self._keys[kid]


class TokenVerifier:
    def __init__(
        self,
        key_resolver: SigningKeyResolver,
        *,
        issuer: str,
        audience: str,
        algorithms: list[str],
        organization_claim: str = "org_id",
        leeway_seconds: int = 30,
    ) -> None:
        unsafe = set(algorithms) & UNSAFE_TOKEN_ALGORITHMS
        if unsafe:
            raise ValueError(f"refusing unsafe token algorithms: {sorted(unsafe)}")
        self._key_resolver = key_resolver
        self._issuer = issuer
        self._audience = audience
        self._algorithms = algorithms
        self._organization_claim = organization_claim
        self._leeway = leeway_seconds

    async def decode(self, token: str) -> dict[str, Any]:
        key = await self._key_resolver.resolve(token)
        try:
            claims: dict[str, Any] = jwt.decode(
                token,
                key,
                algorithms=self._algorithms,
                audience=self._audience,
                issuer=self._issuer,
                leeway=self._leeway,
                options={"require": ["exp", "iat", "iss", "aud", "sub"]},
            )
        except jwt.ExpiredSignatureError as exc:
            raise AuthenticationError("token expired") from exc
        except jwt.InvalidAudienceError as exc:
            raise AuthenticationError("token was not issued for this service") from exc
        except jwt.InvalidIssuerError as exc:
            raise AuthenticationError("token issuer is not trusted") from exc
        except jwt.InvalidTokenError as exc:
            raise AuthenticationError("invalid token") from exc
        return claims

    async def verify(self, token: str) -> Principal:
        claims = await self.decode(token)
        try:
            organization_id = UUID(str(claims.get(self._organization_claim)))
        except ValueError as exc:
            raise AuthenticationError("token has no valid organization claim") from exc
        raw_scopes = claims.get("scope", "")
        scopes = set(raw_scopes.split()) if isinstance(raw_scopes, str) else {str(item) for item in raw_scopes}
        return Principal(
            subject=str(claims["sub"]),
            organization_id=organization_id,
            owner=ORGANIZATION_OWNER_SCOPE in scopes,
            email=claims.get("email"),
        )


def parse_bearer(authorization: str | None) -> str:
    """Extract the token from an ``Authorization: Bearer`` header; nothing else is accepted."""
    if not authorization:
        raise AuthenticationError("missing bearer token")
    scheme, _, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        raise AuthenticationError("missing bearer token")
    return token.strip()
