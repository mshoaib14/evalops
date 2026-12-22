"""Judge calibration: how often a judge agrees with people on the same cases.

This is empirical agreement. It is kept apart from the judge's self-reported
confidence and from sampling uncertainty, which are different things.
"""

from collections.abc import Sequence
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel

from evalops.core.constants import CALIBRATION
from evalops.evaluation.statistics import cohen_kappa, spearman, weighted_kappa

LabelType = Literal["categorical", "ordinal", "numeric"]


class CalibrationStatus(StrEnum):
    CALIBRATED = "calibrated"
    WEAK = "weak"
    UNCALIBRATED = "uncalibrated"
    INSUFFICIENT_DATA = "insufficient_data"


class LabelPair(BaseModel):
    case_key: str
    human: str | float
    judge: str | float


class Disagreement(BaseModel):
    case_key: str
    human: str | float
    judge: str | float


class CalibrationReport(BaseModel):
    pairs: int
    label_type: LabelType
    measure: str
    agreement: float | None
    exact_agreement: float
    status: CalibrationStatus
    disagreements: list[Disagreement]


def _status(pairs: int, agreement: float | None) -> CalibrationStatus:
    if pairs < CALIBRATION.min_pairs or agreement is None:
        return CalibrationStatus.INSUFFICIENT_DATA
    if agreement >= CALIBRATION.agreement_good:
        return CalibrationStatus.CALIBRATED
    if agreement >= CALIBRATION.agreement_weak:
        return CalibrationStatus.WEAK
    return CalibrationStatus.UNCALIBRATED


def _measure(pairs: Sequence[LabelPair], label_type: LabelType, scale: Sequence[str]) -> tuple[str, float | None]:
    if label_type == "categorical":
        return "cohen_kappa", cohen_kappa([str(p.human) for p in pairs], [str(p.judge) for p in pairs])
    if label_type == "ordinal":
        index = {label: position for position, label in enumerate(scale)}
        human = [index[str(p.human)] for p in pairs]
        judge = [index[str(p.judge)] for p in pairs]
        return "weighted_kappa_quadratic", weighted_kappa(human, judge, categories=len(scale))
    return "spearman", spearman([float(p.human) for p in pairs], [float(p.judge) for p in pairs])


def calibrate(
    pairs: Sequence[LabelPair], label_type: LabelType, scale: Sequence[str] = (), tolerance: float = 0.1
) -> CalibrationReport:
    """``scale`` orders ordinal labels from worst to best; ``tolerance`` is the numeric match window."""

    def matches(pair: LabelPair) -> bool:
        if label_type == "numeric":
            return abs(float(pair.human) - float(pair.judge)) <= tolerance
        return str(pair.human) == str(pair.judge)

    measure, agreement = _measure(pairs, label_type, scale) if len(pairs) >= 2 else ("none", None)
    misses = [Disagreement(case_key=p.case_key, human=p.human, judge=p.judge) for p in pairs if not matches(p)]
    return CalibrationReport(
        pairs=len(pairs),
        label_type=label_type,
        measure=measure,
        agreement=None if agreement is None else round(agreement, 4),
        exact_agreement=round(1 - len(misses) / len(pairs), 4) if pairs else 0.0,
        status=_status(len(pairs), agreement),
        disagreements=misses,
    )
