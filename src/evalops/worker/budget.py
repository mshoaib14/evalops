"""The judge token budget of one experiment, held in the database so every worker shares it."""

import uuid

from sqlalchemy import or_, update

from evalops.core.errors import BudgetExceededError
from evalops.infrastructure.database.models import Experiment
from evalops.infrastructure.database.session import Database


class ExperimentBudget:
    def __init__(self, database: Database, organization_id: uuid.UUID, experiment_id: uuid.UUID) -> None:
        self._database = database
        self._organization_id = organization_id
        self._experiment_id = experiment_id

    async def reserve(self, tokens: int) -> None:
        async with self._database.tenant_session(self._organization_id) as session:
            reserved = await session.scalar(
                update(Experiment)
                .where(
                    Experiment.id == self._experiment_id,
                    or_(
                        Experiment.judge_budget_tokens.is_(None),
                        Experiment.judge_tokens_used + Experiment.judge_tokens_reserved + tokens
                        <= Experiment.judge_budget_tokens,
                    ),
                )
                .values(judge_tokens_reserved=Experiment.judge_tokens_reserved + tokens)
                .returning(Experiment.id)
            )
        if reserved is None:
            raise BudgetExceededError("the experiment's judge token budget is exhausted")

    async def settle(self, reserved: int, used: int) -> None:
        async with self._database.tenant_session(self._organization_id) as session:
            await session.execute(
                update(Experiment)
                .where(Experiment.id == self._experiment_id)
                .values(
                    judge_tokens_reserved=Experiment.judge_tokens_reserved - reserved,
                    judge_tokens_used=Experiment.judge_tokens_used + used,
                )
            )
