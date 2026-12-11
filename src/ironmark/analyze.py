"""Grade catalytic converters from a drive log, the way the engine computer does.

A healthy converter stores oxygen, so its rear (downstream) O2 sensor reads steady and
high (about 0.6-0.9 V) even while the front sensor swings around lambda 1. A worn one
passes the swings straight through. The comparison only counts *steady cruise* samples:
a warm engine at speed, under load, with the front sensors in closed-loop fuel control.
"""

from __future__ import annotations

import csv
import itertools
from dataclasses import dataclass
from pathlib import Path

Row = dict[str, float | None]

SWITCH_VOLTS = 0.45  #: narrowband sensors read rich above, lean below
STEADY_VOLTS = 0.60  #: a rear sensor behind a working converter sits above this
MIN_SAMPLES = 20

_REAR = {1: "o2_b1s2_v", 2: "o2_b2s2_v"}
_FRONT_LAMBDA = {1: "lambda_b1s1", 2: "lambda_b2s1"}


@dataclass(frozen=True)
class BankResult:
    bank: int
    samples: int
    mean_volts: float
    steady_share: float  #: share of readings above STEADY_VOLTS
    switch_share: float  #: share of consecutive readings that cross SWITCH_VOLTS
    histogram: tuple[int, ...]  #: counts in 0.1 V bins from 0.0 to 1.0 V
    verdict: str


@dataclass(frozen=True)
class Analysis:
    total_rows: int
    cruise_rows: int
    banks: tuple[BankResult, ...]


def load_csv(path: Path) -> list[Row]:
    with path.open(newline="") as handle:
        return [
            {k: (float(v) if v not in ("", None) else None) for k, v in row.items()}
            for row in csv.DictReader(handle)
        ]


def _banks(rows: list[Row]) -> list[int]:
    return [b for b, key in _REAR.items() if any(r.get(key) is not None for r in rows)]


def is_steady_cruise(row: Row, banks: list[int]) -> bool:
    """True for samples where the ECU would run its catalyst test."""

    def at_least(key: str, floor: float) -> bool:
        value = row.get(key)
        return value is not None and value >= floor

    if not (at_least("coolant_c", 80) and at_least("speed_kmh", 35) and at_least("load_pct", 15)):
        return False
    for bank in banks:
        if row.get(_REAR[bank]) is None:
            return False
        lam = row.get(_FRONT_LAMBDA[bank])
        if _FRONT_LAMBDA[bank] in row and (lam is None or not 0.95 <= lam <= 1.05):
            return False  # open loop or fuel cut-off: not a fair test
    return True


def classify(steady_share: float, switch_share: float, samples: int) -> str:
    """Heuristic verdict for one converter. Not a substitute for the ECU's own monitor."""
    if samples < MIN_SAMPLES:
        return "not enough data"
    if steady_share >= 0.70 and switch_share <= 0.35:
        return "working"
    if steady_share < 0.50 or switch_share >= 0.60:
        return "likely worn"  # the rear sensor is following the front one
    return "borderline"


def analyze(rows: list[Row]) -> Analysis:
    banks = _banks(rows)
    cruise = [r for r in rows if is_steady_cruise(r, banks)]
    results = []
    for bank in banks:
        volts = [v for r in cruise if (v := r[_REAR[bank]]) is not None]
        n = len(volts)
        switches = sum(
            (a < SWITCH_VOLTS) != (b < SWITCH_VOLTS) for a, b in itertools.pairwise(volts)
        )
        steady = sum(v > STEADY_VOLTS for v in volts) / n if n else 0.0
        switch = switches / (n - 1) if n > 1 else 0.0
        bins = [0] * 10
        for v in volts:
            bins[min(9, max(0, int(v * 10)))] += 1
        results.append(
            BankResult(
                bank=bank,
                samples=n,
                mean_volts=sum(volts) / n if n else 0.0,
                steady_share=steady,
                switch_share=switch,
                histogram=tuple(bins),
                verdict=classify(steady, switch, n),
            )
        )
    return Analysis(total_rows=len(rows), cruise_rows=len(cruise), banks=tuple(results))
