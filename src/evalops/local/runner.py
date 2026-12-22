"""Runs a suite file on this machine and returns a result set. No server or database needed."""

import asyncio
import uuid
from collections.abc import Sequence
from contextlib import AsyncExitStack
from pathlib import Path
from typing import Any

import httpx

from evalops.adapters.application import Application
from evalops.adapters.http import HttpApplication
from evalops.adapters.python import PythonApplication, load_target
from evalops.adapters.recorded import RecordedOutputs
from evalops.core.config import Settings
from evalops.core.secrets import SecretResolver
from evalops.domain.datasets import EvaluationCase, dataset_checksum
from evalops.evaluation.engine.base import EvaluationContext, Evaluator
from evalops.evaluation.engine.registry import build
from evalops.evaluation.execution import run_case
from evalops.evaluation.judges.budget import MemoryBudget
from evalops.evaluation.judges.embeddings import OpenAICompatibleEmbedder
from evalops.evaluation.judges.factory import build_provider
from evalops.evaluation.judges.judge import Judge
from evalops.evaluation.judges.providers import RecordingProvider
from evalops.evaluation.results import EvaluatorRef, ResultSet
from evalops.local.datasets import load_jsonl
from evalops.local.suite import HttpTarget, PythonTarget, SuiteFile, load_suite
from evalops.security.egress import EgressPolicy, guarded_transport


class LocalRun:
    def __init__(self, suite: SuiteFile, base: Path, settings: Settings) -> None:
        self.suite = suite
        self.base = base
        self.settings = settings
        self.secrets = SecretResolver(settings.credential_env_prefix)

    def guarded_client(self) -> httpx.AsyncClient:
        policy = EgressPolicy(
            allow_insecure_http=self.settings.allow_insecure_http, trusted_hosts=self.settings.trusted_internal_hosts
        )
        return httpx.AsyncClient(transport=guarded_transport(policy), timeout=60.0)

    def application(self, client: httpx.AsyncClient) -> Application:
        target = self.suite.application
        if isinstance(target, HttpTarget):
            return HttpApplication(target.http, client, self.secrets)
        if isinstance(target, PythonTarget):
            function = load_target(target.target, self.settings.allowed_python_targets)
            return PythonApplication(function, target.side_effects)
        return RecordedOutputs.from_file(self.base / target.path)

    def context(self, client: httpx.AsyncClient) -> EvaluationContext:
        context = EvaluationContext()
        entry = self.suite.judge
        if entry is not None:
            recordings = self.base / entry.recordings if entry.recordings else None
            provider = build_provider(entry.config, client, self.secrets, None if entry.record else recordings)
            if entry.record and recordings is not None:
                provider = RecordingProvider(provider, recordings)
            context.judge = Judge(entry.config, provider, MemoryBudget(entry.budget_tokens))
        if self.suite.embedder is not None:
            embedder = self.suite.embedder
            key = self.secrets.resolve(embedder.credential) if embedder.credential else None
            context.embedder = OpenAICompatibleEmbedder(client, embedder.base_url, embedder.model, key)
        return context

    def evaluators(self, extra: Sequence[Evaluator[Any]]) -> list[Evaluator[Any]]:
        built = [build(entry.name, entry.version, entry.config) for entry in self.suite.evaluators]
        return [*built, *extra]


async def run_cases(
    application: Application,
    evaluators: Sequence[Evaluator[Any]],
    cases: Sequence[EvaluationCase],
    context: EvaluationContext,
    concurrency: int,
) -> list[Any]:
    limit = asyncio.Semaphore(concurrency)
    run_id = uuid.uuid4().hex[:12]

    async def one(case: EvaluationCase) -> Any:
        async with limit:
            return await run_case(application, evaluators, case, context, f"evalops-{run_id}-{case.case_key}")

    return list(await asyncio.gather(*(one(case) for case in cases)))


async def run_suite(
    path: Path, settings: Settings | None = None, extra_evaluators: Sequence[Evaluator[Any]] = ()
) -> ResultSet:
    suite_run = LocalRun(load_suite(path), path.parent, settings or Settings())
    cases = load_jsonl(suite_run.base / suite_run.suite.dataset)
    async with AsyncExitStack() as stack:
        client = await stack.enter_async_context(suite_run.guarded_client())
        evaluators = suite_run.evaluators(extra_evaluators)
        context = suite_run.context(client)
        results = await run_cases(
            suite_run.application(client), evaluators, cases, context, suite_run.suite.concurrency
        )
    judge = suite_run.suite.judge
    return ResultSet(
        name=suite_run.suite.name,
        dataset_checksum=dataset_checksum(cases),
        evaluators=[EvaluatorRef(name=e.name, version=e.version, config=e.config.model_dump()) for e in evaluators],
        judges=[judge.config.key] if judge else [],
        application={"kind": suite_run.suite.application.kind},
        cases=results,
    )
