from evalops.evaluation.calibration import CalibrationStatus, LabelPair, calibrate


def pairs(human: list[str], judge: list[str]) -> list[LabelPair]:
    return [LabelPair(case_key=f"c{i}", human=h, judge=j) for i, (h, j) in enumerate(zip(human, judge, strict=True))]


def test_too_few_pairs_is_insufficient_however_well_they_agree() -> None:
    report = calibrate(pairs(["pass", "fail"] * 10, ["pass", "fail"] * 10), "categorical")
    assert report.status is CalibrationStatus.INSUFFICIENT_DATA
    assert report.exact_agreement == 1.0


def test_agreement_bands() -> None:
    human = ["pass", "fail"] * 20
    assert calibrate(pairs(human, human), "categorical").status is CalibrationStatus.CALIBRATED
    flipped = ["fail" if label == "pass" else "pass" for label in human]
    report = calibrate(pairs(human, flipped), "categorical")
    assert report.status is CalibrationStatus.UNCALIBRATED
    assert len(report.disagreements) == 40


def test_ordinal_uses_the_scale_order() -> None:
    scale = ["poor", "fair", "good"]
    human = ["poor", "fair", "good"] * 12
    report = calibrate(pairs(human, human), "ordinal", scale)
    assert report.measure == "weighted_kappa_quadratic"
    assert report.status is CalibrationStatus.CALIBRATED


def test_numeric_matches_within_tolerance() -> None:
    data = [LabelPair(case_key=f"c{i}", human=i / 40, judge=i / 40 + 0.05) for i in range(40)]
    report = calibrate(data, "numeric", tolerance=0.1)
    assert report.exact_agreement == 1.0
    assert report.measure == "spearman"
