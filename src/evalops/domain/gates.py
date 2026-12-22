"""Quality gate rules. A missing metric never passes."""

from enum import StrEnum
from typing import Literal, Self

from pydantic import BaseModel, Field, model_validator


class GateOutcome(StrEnum):
    PASSED = "PASSED"
    FAILED = "FAILED"
    INCONCLUSIVE = "INCONCLUSIVE"
    ERROR = "ERROR"


Aggregation = Literal["mean", "median", "p95", "min", "max", "sum", "pass_rate", "failed_count"]
Operator = Literal["gte", "gt", "lte", "lt", "eq", "ne"]


class GateRule(BaseModel):
    id: str = Field(min_length=1, max_length=80)
    metric: str
    aggregation: Aggregation = "mean"
    operator: Operator
    threshold: float
    compare_to: Literal["absolute", "baseline_delta"] = Field(
        default="absolute", description="baseline_delta compares (current - baseline) with the threshold."
    )
    min_sample: int = Field(default=1, ge=1)
    on_missing: Literal["fail", "inconclusive"] = "fail"
    hard_fail: bool = False
    require_calibrated_judge: bool = False


class GateGroup(BaseModel):
    combine: Literal["all", "any"] = "all"
    conditions: list["GateRule | GateGroup"] = Field(min_length=1)


class GateDefinition(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    combine: Literal["all", "any"] = "all"
    conditions: list[GateRule | GateGroup] = Field(min_length=1)
    max_failed_runs: int | None = Field(default=None, ge=0, description="More failed or unknown runs is FAILED.")
    allow_inconclusive: bool = False

    @model_validator(mode="after")
    def _unique_rule_ids(self) -> Self:
        ids = [rule.id for rule in iter_rules(self.conditions)]
        if len(ids) != len(set(ids)):
            raise ValueError("rule ids must be unique within a gate")
        return self


def iter_rules(conditions: list[GateRule | GateGroup]) -> list[GateRule]:
    rules: list[GateRule] = []
    for condition in conditions:
        rules.extend([condition] if isinstance(condition, GateRule) else iter_rules(condition.conditions))
    return rules
