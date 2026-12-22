"""Report formats: JSON, CSV (one row per case and metric), Markdown and HTML."""

import csv
import io
from collections.abc import Callable

from jinja2 import Environment, PackageLoader, select_autoescape

from evalops.evaluation.results import ResultSet
from evalops.reporting.report import Report

_ENVIRONMENT = Environment(
    loader=PackageLoader("evalops.reporting", "templates"),
    # Templates are named report.html.j2, so the double extension must be listed or nothing is escaped.
    autoescape=select_autoescape(["html", "html.j2"]),
    trim_blocks=True,
    lstrip_blocks=True,
)


def _number(value: float | None, digits: int = 3) -> str:
    return "—" if value is None else f"{value:.{digits}f}"


_ENVIRONMENT.filters["number"] = _number


def to_json(report: Report) -> str:
    return report.model_dump_json(indent=2)


def to_markdown(report: Report) -> str:
    return _ENVIRONMENT.get_template("report.md.j2").render(report=report)


def to_html(report: Report) -> str:
    return _ENVIRONMENT.get_template("report.html.j2").render(report=report)


def to_csv(results: ResultSet) -> str:
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(["case_key", "run_status", "metric", "status", "score", "value", "verdict", "judge", "reason"])
    for case in results.cases:
        if not case.metrics:
            writer.writerow([case.case_key, case.status.value, "", "", "", "", "", "", case.error or ""])
        for r in case.metrics:
            writer.writerow(
                [
                    case.case_key,
                    case.status.value,
                    r.metric,
                    r.status.value,
                    r.score,
                    r.value,
                    r.verdict or "",
                    r.provenance.judge or "",
                    r.reason,
                ]
            )
    return buffer.getvalue()


RENDERERS: dict[str, Callable[[Report], str]] = {"json": to_json, "markdown": to_markdown, "html": to_html}
