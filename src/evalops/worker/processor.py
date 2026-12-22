"""Processes one claimed run. Each stage commits on its own, so a crash leaves a state the sweeper can judge:

CLAIMED -> EXECUTING (application call) -> EVALUATING (output saved) -> SUCCEEDED.

A stage writes only while this worker still holds the run's lease.
"""

import asyncio
import contextlib
import logging
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from evalops.application.experiments import finalize
from evalops.application.traces import store_trace
from evalops.core.config import Settings
from evalops.core.errors import ConflictError
from evalops.domain.datasets import EvaluationCase
from evalops.domain.evaluation import ApplicationOutput, MetricResult
from evalops.domain.experiments import EXPERIMENT_TRANSITIONS, ExperimentStatus, RunStatus, SideEffects
from evalops.evaluation.engine.runner import evaluate_case
from evalops.evaluation.execution import CallFailure, call_application
from evalops.infrastructure.database.models import (
    CasePayload,
    EvaluationResultRow,
    Experiment,
    ExperimentRun,
)
from evalops.infrastructure.database.session import Database
from evalops.worker.setup import RunSetup

logger = logging.getLogger(__name__)

# FOR NO KEY UPDATE: result rows inserted for a run take a key-share lock on their experiment, which plain
# FOR UPDATE would wait on. Two runs finishing together would then deadlock.
ROW_LOCK = {"key_share": True}
RETRY_BACKOFF_SECONDS = (5, 30, 120, 300)


class LeaseLostError(Exception):
    """Another worker owns the run now; this one stops touching it."""


@dataclass
class StagedRun:
    run_id: uuid.UUID
    organization_id: uuid.UUID
    experiment_id: uuid.UUID
    project_id: uuid.UUID
    snapshot: dict[str, Any]
    case: EvaluationCase
    correlation_id: str
    side_effects: SideEffects
    attempts: int
    max_attempts: int
    output: ApplicationOutput | None


class RunProcessor:
    def __init__(self, database: Database, settings: Settings, setup: RunSetup, worker_id: str) -> None:
        self._database = database
        self._settings = settings
        self._setup = setup
        self._worker_id = worker_id

    async def _owned_run(self, session: AsyncSession, run_id: uuid.UUID) -> ExperimentRun:
        run = await session.scalar(
            select(ExperimentRun).where(ExperimentRun.id == run_id).with_for_update(key_share=True)
        )
        if run is None or run.lease_owner != self._worker_id:
            raise LeaseLostError(str(run_id))
        return run

    def _lease(self) -> datetime:
        return datetime.now(UTC) + timedelta(seconds=self._settings.worker_lease_seconds)

    async def process(self, run_id: uuid.UUID, organization_id: uuid.UUID) -> None:
        try:
            staged = await self._start(run_id, organization_id)
            if staged is None:
                return
            heartbeat = asyncio.create_task(self._heartbeat(staged))
            try:
                await self._execute(staged)
            finally:
                heartbeat.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await heartbeat
        except LeaseLostError:
            logger.warning("lease lost; leaving the run to its new owner", extra={"run_id": str(run_id)})

    async def _execute(self, staged: StagedRun) -> None:
        if staged.output is None:
            application = self._setup.application(staged.snapshot["integration"])
            outcome = await call_application(application, staged.case, staged.correlation_id)
            if isinstance(outcome, CallFailure):
                await self._record_failure(staged, outcome)
                return
            await self._save_output(staged, outcome)
            staged.output = outcome
        context = self._setup.context(staged.snapshot, self._database, staged.organization_id, staged.experiment_id)
        evaluators = self._setup.evaluators(staged.snapshot)
        results = await evaluate_case(evaluators, staged.case, staged.output, context)
        await self._complete(staged, results)

    async def _start(self, run_id: uuid.UUID, organization_id: uuid.UUID) -> StagedRun | None:
        async with self._database.tenant_session(organization_id) as session:
            run = await self._owned_run(session, run_id)
            experiment = await session.get(Experiment, run.experiment_id, with_for_update=ROW_LOCK)
            if experiment is None:
                raise LeaseLostError(str(run_id))
            if experiment.status == ExperimentStatus.CANCELLING.value:
                run.status, run.finished_at, run.lease_owner = RunStatus.CANCELLED.value, datetime.now(UTC), None
                await finalize(session, experiment)
                return None
            if experiment.status == ExperimentStatus.QUEUED.value:
                EXPERIMENT_TRANSITIONS.check(ExperimentStatus.QUEUED, ExperimentStatus.RUNNING)
                experiment.status, experiment.started_at = ExperimentStatus.RUNNING.value, datetime.now(UTC)
            output = ApplicationOutput.model_validate(run.output) if run.status == RunStatus.EVALUATING.value else None
            if output is None:
                run.status, run.attempts, run.started_at = (
                    RunStatus.EXECUTING.value,
                    run.attempts + 1,
                    datetime.now(UTC),
                )
            run.lease_expires_at = self._lease()
            payload = await session.get(CasePayload, run.case_id)
            if payload is None:
                run.status, run.error, run.lease_owner = RunStatus.FAILED.value, "case content was purged", None
                await finalize(session, experiment)
                return None
            return StagedRun(
                run_id=run.id,
                organization_id=organization_id,
                experiment_id=experiment.id,
                project_id=experiment.project_id,
                snapshot=experiment.config_snapshot,
                case=EvaluationCase.model_validate(payload.payload),
                correlation_id=run.correlation_id,
                side_effects=SideEffects(run.side_effects),
                attempts=run.attempts,
                max_attempts=experiment.max_attempts,
                output=output,
            )

    async def _heartbeat(self, staged: StagedRun) -> None:
        while True:
            await asyncio.sleep(self._settings.worker_lease_seconds / 3)
            async with self._database.tenant_session(staged.organization_id) as session:
                run = await self._owned_run(session, staged.run_id)
                run.lease_expires_at = self._lease()

    async def _record_failure(self, staged: StagedRun, failure: CallFailure) -> None:
        retry = (
            failure.transient
            and failure.status is RunStatus.FAILED
            and staged.side_effects.retry_safe
            and staged.attempts < staged.max_attempts
        )
        async with self._database.tenant_session(staged.organization_id) as session:
            run = await self._owned_run(session, staged.run_id)
            run.error, run.lease_owner, run.lease_expires_at = failure.error, None, None
            if retry:
                delay = RETRY_BACKOFF_SECONDS[min(staged.attempts - 1, len(RETRY_BACKOFF_SECONDS) - 1)]
                run.status, run.available_at = RunStatus.PENDING.value, datetime.now(UTC) + timedelta(seconds=delay)
                return
            run.status, run.finished_at = failure.status.value, datetime.now(UTC)
            await self._finalize(session, staged)

    async def _save_output(self, staged: StagedRun, output: ApplicationOutput) -> None:
        async with self._database.tenant_session(staged.organization_id) as session:
            run = await self._owned_run(session, staged.run_id)
            run.status, run.output = RunStatus.EVALUATING.value, output.model_dump(mode="json")
            if output.trace is not None:
                with contextlib.suppress(ConflictError):
                    await store_trace(
                        session, staged.organization_id, staged.project_id, output.trace, "run", staged.run_id
                    )

    async def _complete(self, staged: StagedRun, results: list[MetricResult]) -> None:
        async with self._database.tenant_session(staged.organization_id) as session:
            run = await self._owned_run(session, staged.run_id)
            if results:
                # A re-evaluation after a lost lease keeps the first stored result.
                await session.execute(
                    insert(EvaluationResultRow)
                    .values([self._result_row(staged, result) for result in results])
                    .on_conflict_do_nothing(index_elements=["run_id", "metric"])
                )
            run.status, run.finished_at, run.lease_owner, run.lease_expires_at = (
                RunStatus.SUCCEEDED.value,
                datetime.now(UTC),
                None,
                None,
            )
            await self._finalize(session, staged)

    @staticmethod
    def _result_row(staged: StagedRun, result: MetricResult) -> dict[str, Any]:
        data = result.model_dump(mode="json")
        return {
            "id": uuid.uuid4(),
            "organization_id": staged.organization_id,
            "experiment_id": staged.experiment_id,
            "run_id": staged.run_id,
            **{key: data[key] for key in ("metric", "status", "score", "value", "verdict", "reason")},
            **{key: data[key] for key in ("evidence", "provenance", "error_category", "judge_tokens")},
            "judge_confidence": data["judge_confidence"],
        }

    async def _finalize(self, session: AsyncSession, staged: StagedRun) -> None:
        await session.flush()
        experiment = await session.get(Experiment, staged.experiment_id, with_for_update=ROW_LOCK)
        if experiment is not None:
            await finalize(session, experiment)
