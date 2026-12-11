from pathlib import Path

import pytest

from ironmark.analyze import Row, analyze, classify, is_steady_cruise, load_csv


def test_example_drive(example_csv: Path) -> None:
    result = analyze(load_csv(example_csv))
    assert result.total_rows == 777
    assert result.cruise_rows == 69
    b1, b2 = result.banks
    assert (b1.bank, b2.bank) == (1, 2)
    assert b1.steady_share == pytest.approx(0.86, abs=0.01)
    assert b2.steady_share == pytest.approx(0.75, abs=0.01)
    assert b1.switch_share == pytest.approx(0.12, abs=0.01)
    assert b1.verdict == b2.verdict == "working"
    assert sum(b1.histogram) == b1.samples == 69


def _cruise(rear: float) -> Row:
    return {
        "coolant_c": 90.0,
        "speed_kmh": 60.0,
        "load_pct": 30.0,
        "lambda_b1s1": 1.0,
        "o2_b1s2_v": rear,
    }


def test_worn_converter_mirrors_front_sensor() -> None:
    rows = [_cruise(0.1 if i % 2 else 0.8) for i in range(40)]
    (bank,) = analyze(rows).banks
    assert bank.switch_share == 1.0
    assert bank.verdict == "likely worn"


def test_steady_cruise_filter() -> None:
    assert is_steady_cruise(_cruise(0.7), [1])
    assert not is_steady_cruise({**_cruise(0.7), "speed_kmh": 0.0}, [1])  # idling
    assert not is_steady_cruise({**_cruise(0.7), "lambda_b1s1": 1.27}, [1])  # fuel cut-off
    assert not is_steady_cruise({**_cruise(0.7), "coolant_c": None}, [1])


@pytest.mark.parametrize(
    ("steady", "switch", "n", "verdict"),
    [
        (0.9, 0.1, 50, "working"),
        (0.6, 0.4, 50, "borderline"),
        (0.2, 0.8, 50, "likely worn"),
        (0.9, 0.1, 5, "not enough data"),
    ],
)
def test_classify(steady: float, switch: float, n: int, verdict: str) -> None:
    assert classify(steady, switch, n) == verdict


def test_no_rear_sensor_columns() -> None:
    assert analyze([{"speed_kmh": 50.0}]).banks == ()
