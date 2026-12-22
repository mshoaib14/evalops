"""The ``evalops`` command line: local runs, comparisons, gates and reports, and server experiments."""

import asyncio
import json
from pathlib import Path
from typing import Annotated, Literal

import typer
import yaml

from evalops.cli.server import server_app
from evalops.core.constants import GATE_EXIT_CODES
from evalops.domain.gates import GateDefinition
from evalops.evaluation.calibration import LabelPair, LabelType, calibrate
from evalops.evaluation.compare import compare as compare_results
from evalops.evaluation.engine.registry import catalog
from evalops.evaluation.gating import GateReport, evaluate_gate
from evalops.evaluation.results import ResultSet
from evalops.local.datasets import load_jsonl
from evalops.local.runner import run_suite
from evalops.local.suite import load_suite
from evalops.reporting.render import RENDERERS, to_csv
from evalops.reporting.report import build_report

app = typer.Typer(help="Evaluate LLM, RAG and agent systems, and gate releases on the results.", no_args_is_help=True)
gate_app = typer.Typer(help="Quality gates.", no_args_is_help=True)
app.add_typer(gate_app, name="gate")
app.add_typer(server_app, name="server")

Format = Literal["markdown", "html", "json", "csv"]


def _load_results(path: Path) -> ResultSet:
    return ResultSet.model_validate_json(path.read_text(encoding="utf-8"))


def _write(text: str, out: Path | None) -> None:
    if out is None:
        typer.echo(text)
    else:
        out.write_text(text, encoding="utf-8")
        typer.echo(f"wrote {out}", err=True)


def _render(results: ResultSet, output: Format, baseline: ResultSet | None, gate: GateReport | None) -> str:
    if output == "csv":
        return to_csv(results)
    comparison = compare_results(results, baseline) if baseline is not None else None
    return RENDERERS[output](build_report(results, comparison, gate))


def _exit_for(gate: GateReport) -> None:
    typer.echo(f"gate {gate.gate}: {gate.outcome.value} ({gate.reason})", err=True)
    raise typer.Exit(GATE_EXIT_CODES[gate.outcome.value])


@app.command()
def run(
    suite: Annotated[Path, typer.Argument(help="Suite file (YAML).", exists=True, dir_okay=False)],
    results: Annotated[Path, typer.Option("--results", "-o", help="Where to write the result set (JSON).")] = Path(
        "evalops-results.json"
    ),
    report: Annotated[Path | None, typer.Option(help="Also write a report here.")] = None,
    output: Annotated[str, typer.Option("--format", help="Report format: markdown, html, json or csv.")] = "markdown",
) -> None:
    """Run a suite on this machine. If the suite has a gate, the exit code is the gate's outcome."""
    definition = load_suite(suite)
    result_set = asyncio.run(run_suite(suite))
    results.write_text(result_set.model_dump_json(indent=2), encoding="utf-8")
    typer.echo(f"{len(result_set.cases)} cases, results in {results}", err=True)
    baseline = _load_results(suite.parent / definition.baseline) if definition.baseline else None
    gate = evaluate_gate(definition.gate, result_set, baseline) if definition.gate else None
    if report is not None:
        _write(_render(result_set, _format(output), baseline, gate), report)
    if gate is not None:
        _exit_for(gate)


def _format(value: str) -> Format:
    if value not in ("markdown", "html", "json", "csv"):
        raise typer.BadParameter("format must be markdown, html, json or csv")
    return value  # type: ignore[return-value]


@app.command()
def compare(
    current: Annotated[Path, typer.Argument(exists=True, dir_okay=False)],
    baseline: Annotated[Path, typer.Argument(exists=True, dir_okay=False)],
    output: Annotated[str, typer.Option("--format")] = "markdown",
    out: Annotated[Path | None, typer.Option("--out")] = None,
) -> None:
    """Compare two result sets on the same dataset and evaluators."""
    _write(_render(_load_results(current), _format(output), _load_results(baseline), None), out)


@app.command()
def report(
    results: Annotated[Path, typer.Argument(exists=True, dir_okay=False)],
    output: Annotated[str, typer.Option("--format")] = "markdown",
    out: Annotated[Path | None, typer.Option("--out")] = None,
) -> None:
    """Render a report from a result set."""
    _write(_render(_load_results(results), _format(output), None, None), out)


@gate_app.command("evaluate")
def gate_evaluate(
    results: Annotated[Path, typer.Option(exists=True, dir_okay=False, help="Result set (JSON).")],
    gate: Annotated[Path, typer.Option(exists=True, dir_okay=False, help="Gate definition (YAML or JSON).")],
    baseline: Annotated[Path | None, typer.Option(exists=True, dir_okay=False)] = None,
) -> None:
    """Exit 0 PASSED, 1 FAILED, 2 INCONCLUSIVE, 3 ERROR."""
    definition = GateDefinition.model_validate(yaml.safe_load(gate.read_text(encoding="utf-8")))
    report_ = evaluate_gate(definition, _load_results(results), _load_results(baseline) if baseline else None)
    typer.echo(report_.model_dump_json(indent=2))
    _exit_for(report_)


@app.command()
def evaluators() -> None:
    """List the built-in evaluators and the metrics each one produces."""
    for evaluator in catalog():
        typer.echo(f"{evaluator.name}@{evaluator.version} [{evaluator.kind.value}]  {evaluator.description}")
        typer.echo(f"    metrics: {', '.join(evaluator.metrics)}")


@app.command()
def validate(dataset: Annotated[Path, typer.Argument(exists=True, dir_okay=False)]) -> None:
    """Check a JSON Lines dataset against the case schema and limits."""
    cases = load_jsonl(dataset)
    typer.echo(f"{len(cases)} valid cases")


@app.command("calibrate")
def calibrate_command(
    labels: Annotated[Path, typer.Argument(exists=True, dir_okay=False, help="JSONL: case_key, human, judge.")],
    label_type: Annotated[str, typer.Option(help="categorical, ordinal or numeric.")] = "categorical",
    scale: Annotated[str, typer.Option(help="Ordinal labels, worst first, comma separated.")] = "",
) -> None:
    """Measure how well a judge agrees with human labels."""
    if label_type not in ("categorical", "ordinal", "numeric"):
        raise typer.BadParameter("label type must be categorical, ordinal or numeric")
    lines = labels.read_text(encoding="utf-8").splitlines()
    pairs = [LabelPair.model_validate(json.loads(line)) for line in lines if line.strip()]
    kind: LabelType = label_type  # type: ignore[assignment]
    typer.echo(calibrate(pairs, kind, [item for item in scale.split(",") if item]).model_dump_json(indent=2))
