"""The worker loop: sweep expired leases, claim a batch, process it, repeat."""

import asyncio
import logging
import socket
import uuid

import httpx
from sqlalchemy import select, text

from evalops.application.experiments import finalize
from evalops.core.config import Settings
from evalops.infrastructure.database.models import Experiment
from evalops.infrastructure.database.session import Database
from evalops.security.egress import EgressPolicy, guarded_transport
from evalops.worker.processor import RunProcessor
from evalops.worker.setup import RunSetup

logger = logging.getLogger(__name__)


def worker_id() -> str:
    return f"{socket.gethostname()}-{uuid.uuid4().hex[:8]}"


class Worker:
    def __init__(self, database: Database, settings: Settings, client: httpx.AsyncClient | None = None) -> None:
        self.id = worker_id()
        self._database = database
        self._settings = settings
        self._client = client or httpx.AsyncClient(
            transport=guarded_transport(
                EgressPolicy(
                    allow_insecure_http=settings.allow_insecure_http, trusted_hosts=settings.trusted_internal_hosts
                )
            )
        )
        self._processor = RunProcessor(database, settings, RunSetup(settings, self._client), self.id)
        self._stopping = asyncio.Event()

    def stop(self) -> None:
        self._stopping.set()

    async def sweep(self) -> int:
        """Runs whose worker vanished mid-call: retried when safe, else FAILED or UNKNOWN_OUTCOME."""
        async with self._database.system_session() as session:
            rows = (await session.execute(text("SELECT * FROM sweep_expired_runs()"))).all()
        for row in rows:
            async with self._database.tenant_session(row.organization_id) as session:
                experiment = await session.scalar(
                    select(Experiment).where(Experiment.id == row.experiment_id).with_for_update(key_share=True)
                )
                if experiment is not None:
                    await finalize(session, experiment)
        if rows:
            logger.info("swept expired runs", extra={"count": len(rows)})
        return len(rows)

    async def claim(self) -> list[tuple[uuid.UUID, uuid.UUID]]:
        async with self._database.system_session() as session:
            rows = await session.execute(
                text("SELECT run_id, organization_id FROM claim_runs(:worker, :limit, :lease)"),
                {
                    "worker": self.id,
                    "limit": self._settings.worker_batch_size,
                    "lease": self._settings.worker_lease_seconds,
                },
            )
            return [(row.run_id, row.organization_id) for row in rows]

    async def run_once(self) -> int:
        await self.sweep()
        claimed = await self.claim()
        limit = asyncio.Semaphore(self._settings.worker_concurrency)

        async def one(run_id: uuid.UUID, organization_id: uuid.UUID) -> None:
            async with limit:
                try:
                    await self._processor.process(run_id, organization_id)
                except Exception:
                    logger.exception("run processing crashed; the lease will expire", extra={"run_id": str(run_id)})

        await asyncio.gather(*(one(run_id, org) for run_id, org in claimed))
        return len(claimed)

    async def run_forever(self) -> None:
        logger.info("worker started", extra={"worker": self.id})
        while not self._stopping.is_set():
            processed = await self.run_once()
            if not processed:
                try:
                    await asyncio.wait_for(self._stopping.wait(), timeout=self._settings.worker_poll_seconds)
                except TimeoutError:
                    continue
        await self._client.aclose()
