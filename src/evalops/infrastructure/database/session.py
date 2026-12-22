"""Database engine and tenant-scoped sessions.

Every unit of work runs in a transaction that first sets
``app.current_organization``. Row security compares each row's
``organization_id`` with it, so a missing filter in code still cannot reach
another organization's rows.
"""

from collections.abc import AsyncIterator
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine

from evalops.core.errors import DependencyUnavailableError

TENANT_SETTING = "app.current_organization"
API_KEY_SETTING = "app.api_key_prefix"


class Database:
    def __init__(self, url: str, *, pool_size: int = 10) -> None:
        self.engine: AsyncEngine = create_async_engine(url, pool_size=pool_size, pool_pre_ping=True)
        self._sessions = async_sessionmaker(self.engine, expire_on_commit=False)

    @asynccontextmanager
    async def _transaction(self, settings: dict[str, str]) -> AsyncIterator[AsyncSession]:
        async with self._sessions() as session:
            try:
                async with session.begin():
                    for name, value in settings.items():
                        await session.execute(
                            text("SELECT set_config(:name, :value, true)"), {"name": name, "value": value}
                        )
                    yield session
            except (OSError, ConnectionError) as exc:
                raise DependencyUnavailableError("database unavailable") from exc

    def tenant_session(self, organization_id: UUID) -> AbstractAsyncContextManager[AsyncSession]:
        """A transaction bound to one organization. Commits on success, rolls back on error."""
        return self._transaction({TENANT_SETTING: str(organization_id)})

    def key_lookup_session(self, prefix: str) -> AbstractAsyncContextManager[AsyncSession]:
        """A transaction that can read exactly one API key row, by its lookup prefix, before the tenant is known."""
        return self._transaction({API_KEY_SETTING: prefix})

    def system_session(self) -> AbstractAsyncContextManager[AsyncSession]:
        """No tenant: row security hides every tenant row. Used by the worker to find claimable runs."""
        return self._transaction({})

    async def ping(self) -> bool:
        try:
            async with self.engine.connect() as connection:
                await connection.execute(text("SELECT 1"))
        except Exception:
            return False
        return True

    async def dispose(self) -> None:
        await self.engine.dispose()
