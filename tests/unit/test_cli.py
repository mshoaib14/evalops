import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from evalops.cli.main import app

ROOT = Path(__file__).resolve().parents[2]
EXAMPLES = ROOT / "examples"
runner = CliRunner()


@pytest.fixture(autouse=True)
def allow_examples(monkeypatch: pytest.MonkeyPatch) -> None:
    targets = ["examples.rag_regression.app:*", "examples.mcp_agent.agents:*"]
    monkeypatch.setenv("EVALOPS_ALLOWED_PYTHON_TARGETS", json.dumps(targets))


def run(suite: Path, out: Path) -> int:
    return runner.invoke(
        app, ["run", str(suite), "-o", str(out / "results.json"), "--report", str(out / "r.md")]
    ).exit_code


def test_gate_exit_codes_on_the_agent_example(tmp_path: Path) -> None:
    assert run(EXAMPLES / "mcp_agent" / "suite_careful.yaml", tmp_path) == 0
    assert run(EXAMPLES / "mcp_agent" / "suite_shortcut.yaml", tmp_path) == 1
    assert "no-approval-bypass" in (tmp_path / "r.md").read_text()


def test_rag_v2_beats_its_baseline(tmp_path: Path) -> None:
    assert run(EXAMPLES / "rag_regression" / "suite_v2.yaml", tmp_path) == 0
    results = json.loads((tmp_path / "results.json").read_text())
    assert len(results["cases"]) == 32


def write_gate(path: Path, rule: dict[str, object]) -> Path:
    path.write_text(json.dumps({"name": "g", "conditions": [rule]}))
    return path


def test_inconclusive_and_error_exit_codes(tmp_path: Path) -> None:
    results = EXAMPLES / "rag_regression" / "results" / "v2.json"
    small = write_gate(
        tmp_path / "small.json",
        {"id": "r", "metric": "rag.recall_at_k", "operator": "gte", "threshold": 0.5, "min_sample": 1000},
    )
    assert runner.invoke(app, ["gate", "evaluate", "--results", str(results), "--gate", str(small)]).exit_code == 2
    other = json.loads(results.read_text())
    other["dataset_checksum"] = "another-dataset"
    (tmp_path / "other.json").write_text(json.dumps(other))
    delta = write_gate(
        tmp_path / "delta.json",
        {"id": "d", "metric": "rag.recall_at_k", "operator": "gte", "threshold": 0, "compare_to": "baseline_delta"},
    )
    command = [
        "gate",
        "evaluate",
        "--results",
        str(results),
        "--gate",
        str(delta),
        "--baseline",
        str(tmp_path / "other.json"),
    ]
    assert runner.invoke(app, command).exit_code == 3


def test_validate_reports_bad_lines(tmp_path: Path) -> None:
    good = runner.invoke(app, ["validate", str(EXAMPLES / "mcp_agent" / "cases.jsonl")])
    assert good.exit_code == 0
    assert "32 valid cases" in good.output
    bad = tmp_path / "bad.jsonl"
    bad.write_text('{"case_key": "a", "input": {}}\n{"case_key": "a", "input": {}}\n')
    assert runner.invoke(app, ["validate", str(bad)]).exit_code != 0
