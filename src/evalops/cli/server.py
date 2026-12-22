"""``evalops server ...``: run experiments and gates on an EvalOps deployment."""

import asyncio
from pathlib import Path
from typing import Annotated, Any

import typer

from evalops.core.constants import GATE_EXIT_CODES
from evalops.sdk.client import AsyncEvalOps

server_app = typer.Typer(help="Work with an EvalOps server (EVALOPS_URL, EVALOPS_TOKEN).", no_args_is_help=True)

Url = Annotated[str, typer.Option(envvar="EVALOPS_URL", help="Server URL.")]
Token = Annotated[str, typer.Option(envvar="EVALOPS_TOKEN", help="Project API key or access token.")]
Project = Annotated[str, typer.Option(help="Project id.")]


def _run(url: str, token: str, work: Any) -> Any:
    async def call() -> Any:
        async with AsyncEvalOps(url, token) as client:
            return await work(client)

    return asyncio.run(call())


@server_app.command("push-dataset")
def push_dataset(
    file: Annotated[Path, typer.Argument(exists=True, dir_okay=False)],
    project: Project,
    dataset: Annotated[str, typer.Option(help="Dataset id.")],
    url: Url,
    token: Token,
) -> None:
    """Upload a JSON Lines file as a new dataset version."""
    version = _run(url, token, lambda c: c.import_cases(project, dataset, file.read_text(encoding="utf-8")))
    typer.echo(f"version {version['number']} ({version['case_count']} cases) id {version['id']}")


@server_app.command("experiment")
def experiment(
    project: Project,
    suite: Annotated[str, typer.Option(help="Suite id.")],
    dataset_version: Annotated[str, typer.Option(help="Dataset version id.")],
    integration: Annotated[str, typer.Option(help="Integration id.")],
    url: Url,
    token: Token,
    name: Annotated[str, typer.Option()] = "ci",
    idempotency_key: Annotated[
        str | None, typer.Option(help="Reuse to make retries safe, e.g. the commit SHA.")
    ] = None,
    wait: Annotated[bool, typer.Option(help="Wait until it finishes.")] = True,
) -> None:
    """Start an experiment and print its id."""
    body = {"name": name, "suite_id": suite, "dataset_version_id": dataset_version, "integration_id": integration}

    async def work(client: AsyncEvalOps) -> Any:
        started = await client.start_experiment(project, body, idempotency_key)
        return await client.wait(project, started["id"]) if wait else started

    result = _run(url, token, work)
    typer.echo(f"{result['id']} {result['status']} {result['runs']}")


@server_app.command("gate")
def gate(
    project: Project,
    gate_id: Annotated[str, typer.Option("--gate", help="Quality gate id.")],
    experiment_id: Annotated[str, typer.Option("--experiment", help="Experiment id.")],
    url: Url,
    token: Token,
    baseline: Annotated[str | None, typer.Option(help="Active baseline name.")] = None,
) -> None:
    """Evaluate a gate on the server. Exit 0 PASSED, 1 FAILED, 2 INCONCLUSIVE, 3 ERROR."""
    evaluation = _run(url, token, lambda c: c.evaluate_gate(project, gate_id, experiment_id, baseline))
    report = evaluation["report"]
    typer.echo(f"gate {report['gate']}: {report['outcome']} ({report['reason']})")
    raise typer.Exit(GATE_EXIT_CODES[report["outcome"]])


@server_app.command("report")
def report(
    project: Project,
    experiment_id: Annotated[str, typer.Option("--experiment")],
    url: Url,
    token: Token,
    output: Annotated[str, typer.Option("--format")] = "markdown",
    baseline: Annotated[str | None, typer.Option()] = None,
    out: Annotated[Path | None, typer.Option()] = None,
) -> None:
    """Download an experiment report."""
    params = {"baseline": baseline} if baseline else {}
    text = _run(url, token, lambda c: c.report(project, experiment_id, output, **params))
    if out is None:
        typer.echo(text)
    else:
        out.write_text(text, encoding="utf-8")
