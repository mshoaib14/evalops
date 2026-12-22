import ipaddress
import time
import uuid

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from jwt.algorithms import RSAAlgorithm

from evalops.core.errors import AccessDeniedError, AuthenticationError, NotFoundError, UnsafeTargetError
from evalops.core.redaction import REDACTED, redact
from evalops.domain.access import Role, Scope
from evalops.security.access import grantable_scopes, project_scopes, require_scope
from evalops.security.api_keys import digest_matches, issue_key, looks_like_api_key, lookup_of
from evalops.security.egress import EgressPolicy
from evalops.security.principal import Principal
from evalops.security.tokens import StaticKeyResolver, TokenVerifier

ORG = uuid.uuid4()


@pytest.mark.parametrize(
    "url",
    [
        "http://app.example.com",
        "https://localhost/x",
        "https://127.0.0.1/",
        "https://169.254.169.254/latest/meta-data",
        "https://[::ffff:10.0.0.1]/",
        "https://user:pw@app.example.com/",
        "file:///etc/passwd",
    ],
)
def test_egress_refuses_internal_and_odd_urls(url: str) -> None:
    with pytest.raises(UnsafeTargetError):
        EgressPolicy().validate_url(url)


def test_trusted_hosts_pass_but_metadata_never_does() -> None:
    policy = EgressPolicy(allow_insecure_http=True, trusted_hosts=["rag.internal"])
    assert policy.validate_url("http://rag.internal:8000/ask")
    with pytest.raises(UnsafeTargetError):
        policy.check_address(ipaddress.ip_address("169.254.169.254"), "rag.internal")


async def test_dns_answers_are_checked_too() -> None:
    with pytest.raises(UnsafeTargetError):
        await EgressPolicy().resolve("10.1.2.3", 443)


def test_api_keys_are_hashed_and_looked_up_by_prefix() -> None:
    issued = issue_key()
    assert looks_like_api_key(issued.plaintext)
    assert lookup_of(issued.plaintext) == issued.lookup
    assert digest_matches(issued.plaintext, issued.digest)
    assert not digest_matches(issued.plaintext + "x", issued.digest)
    assert issued.plaintext not in issued.digest


def test_scopes_follow_role_key_and_ownership() -> None:
    project, other = uuid.uuid4(), uuid.uuid4()
    viewer = Principal(subject="v", organization_id=ORG)
    assert project_scopes(viewer, project, Role.VIEWER) == {Scope.PROJECTS_READ}
    key = Principal(
        subject="k",
        organization_id=ORG,
        kind="api_key",
        key_project_id=project,
        key_scopes=frozenset({Scope.EXPERIMENTS_RUN}),
    )
    assert project_scopes(key, other, None) == frozenset()
    with pytest.raises(NotFoundError):
        require_scope(frozenset(), Scope.PROJECTS_READ)
    with pytest.raises(AccessDeniedError):
        require_scope(frozenset({Scope.PROJECTS_READ}), Scope.DATASETS_WRITE)
    with pytest.raises(AccessDeniedError):
        grantable_scopes(frozenset({Scope.PROJECTS_READ}), frozenset({Scope.KEYS_MANAGE}))


def test_redaction_by_key_and_by_value() -> None:
    value = {"password": "x", "nested": [{"note": "Bearer abc.def.ghi"}], "count": 3}
    redacted = redact(value)
    assert redacted["password"] == REDACTED
    assert "abc.def.ghi" not in str(redacted)
    assert redacted["count"] == 3


@pytest.fixture(scope="module")
def signer() -> tuple[rsa.RSAPrivateKey, TokenVerifier]:
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    jwk = {**RSAAlgorithm.to_jwk(key.public_key(), as_dict=True), "kid": "k1"}
    verifier = TokenVerifier(
        StaticKeyResolver({"keys": [jwk]}), issuer="https://id.test", audience="evalops-api", algorithms=["RS256"]
    )
    return key, verifier


def token(key: rsa.RSAPrivateKey, **claims: object) -> str:
    now = int(time.time())
    body = {
        "iss": "https://id.test",
        "aud": "evalops-api",
        "sub": "u1",
        "iat": now,
        "exp": now + 60,
        "org_id": str(ORG),
        **claims,
    }
    return jwt.encode(body, key, algorithm="RS256", headers={"kid": "k1"})


async def test_valid_token_becomes_a_principal(signer: tuple[rsa.RSAPrivateKey, TokenVerifier]) -> None:
    key, verifier = signer
    principal = await verifier.verify(token(key, scope="evalops:owner"))
    assert principal.organization_id == ORG
    assert principal.owner


@pytest.mark.parametrize(
    "claims",
    [{"aud": "other"}, {"iss": "https://evil.test"}, {"exp": 1}, {"org_id": "not-a-uuid"}],
)
async def test_bad_tokens_are_refused(
    signer: tuple[rsa.RSAPrivateKey, TokenVerifier], claims: dict[str, object]
) -> None:
    key, verifier = signer
    with pytest.raises(AuthenticationError):
        await verifier.verify(token(key, **claims))


async def test_unsigned_and_foreign_tokens_are_refused(signer: tuple[rsa.RSAPrivateKey, TokenVerifier]) -> None:
    _, verifier = signer
    unsigned = jwt.encode({"sub": "u"}, None, algorithm="none", headers={"kid": "k1"})
    with pytest.raises(AuthenticationError):
        await verifier.verify(unsigned)
    stranger = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    with pytest.raises(AuthenticationError):
        await verifier.verify(token(stranger))
    with pytest.raises(ValueError, match="unsafe"):
        TokenVerifier(StaticKeyResolver({"keys": []}), issuer="i", audience="a", algorithms=["none"])
