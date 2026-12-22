"""Who is calling: a person signed in through the identity provider, or a project API key."""

from dataclasses import dataclass, field
from typing import Literal
from uuid import UUID

from evalops.domain.access import Scope


@dataclass(frozen=True)
class Principal:
    subject: str
    organization_id: UUID
    kind: Literal["user", "api_key"] = "user"
    owner: bool = False
    email: str | None = None
    key_id: UUID | None = None
    key_project_id: UUID | None = None
    key_scopes: frozenset[Scope] = field(default_factory=frozenset)

    @property
    def actor(self) -> str:
        """The name written to audit events and to ``created_by`` columns."""
        return f"key:{self.key_id}" if self.kind == "api_key" else f"user:{self.subject}"
