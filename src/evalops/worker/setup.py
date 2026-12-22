"""Builds what a run needs from its experiment's snapshot. Secrets are resolved now, never stored."""

import uuid
from typing import Any

import httpx

from evalops.adapters.application import Application
from evalops.adapters.http import HttpApplication, HttpApplicationConfig
from evalops.adapters.python import PythonApplication, load_target
from evalops.adapters.traced import HubTracedApplication
from evalops.core.config import Settings
from evalops.core.secrets import SecretResolver
from evalops.domain.experiments import SideEffects
from evalops.evaluation.engine.base import EvaluationContext, Evaluator
from evalops.evaluation.engine.registry import build
from evalops.evaluation.judges.config import JudgeConfig
from evalops.evaluation.judges.factory import build_provider
from evalops.evaluation.judges.judge import Judge
from evalops.infrastructure.database.session import Database
from evalops.traces.hub import HubTraceSource
from evalops.worker.budget import ExperimentBudget


class RunSetup:
    def __init__(self, settings: Settings, client: httpx.AsyncClient) -> None:
        self._settings = settings
        self._client = client
        self._secrets = SecretResolver(settings.credential_env_prefix)

    def application(self, integration: dict[str, Any]) -> Application:
        config = integration["config"]
        if integration["kind"] == "python":
            function = load_target(config["target"], self._settings.allowed_python_targets)
            application: Application = PythonApplication(function, SideEffects(integration["side_effects"]))
        else:
            application = HttpApplication(HttpApplicationConfig.model_validate(config), self._client, self._secrets)
        hub = integration.get("hub")
        if hub:
            source = HubTraceSource(self._client, hub["base_url"], self._secrets.resolve(hub["credential"]))
            application = HubTracedApplication(application, source)
        return application

    @staticmethod
    def evaluators(snapshot: dict[str, Any]) -> list[Evaluator[Any]]:
        return [build(ref["name"], ref["version"], ref["config"]) for ref in snapshot["suite"]["evaluators"]]

    def context(
        self, snapshot: dict[str, Any], database: Database, organization_id: uuid.UUID, experiment_id: uuid.UUID
    ) -> EvaluationContext:
        prices = {model: (float(p[0]), float(p[1])) for model, p in snapshot.get("prices", {}).items()}
        context = EvaluationContext(prices=prices)
        if snapshot.get("judge"):
            config = JudgeConfig.model_validate(snapshot["judge"])
            provider = build_provider(config, self._client, self._secrets)
            context.judge = Judge(config, provider, ExperimentBudget(database, organization_id, experiment_id))
        return context
