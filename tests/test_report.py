from __future__ import annotations

import json
import os
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

import pytest
from conftest import FakeTransport, ecm

from ironmark import cli
from ironmark.analyze import load_csv
from ironmark.obd import Obd
from ironmark.report import SCHEMA, assess, collect, figures, render_report
from ironmark.report.assess import (
    FAULT,
    FINE,
    NOT_TESTED,
    WATCH,
    assess_battery,
    mask_vin,
    model_year,
    system_for_code,
)

GOLDEN = Path(__file__).parent / "data" / "report-golden.html"
TODAY = date(2026, 12, 11)


def _snapshot(car: FakeTransport) -> dict[str, Any]:
    ticks = iter(range(1000))
    return collect(
        Obd(car),
        sample_seconds=2,
        clock=lambda: float(next(ticks)),
        now=lambda: datetime(2026, 12, 11, 9, 30, tzinfo=timezone.utc),
    )


@pytest.fixture
def snapshot(car: FakeTransport) -> dict[str, Any]:
    return _snapshot(car)


def _test(mid: str, value: float, lo: float, hi: float, passed: bool = True) -> dict[str, Any]:
    return {
        "mid": mid,
        "tid": "0x80",
        "value": value,
        "min": lo,
        "max": hi,
        "unit": "",
        "passed": passed,
        "uasid": 1,
        "raw_min": 0 if lo == 0 else 1,
        "raw_max": 0xFFFF if hi >= 0xFFFF else 100,
    }


def _minimal(**overrides: Any) -> dict[str, Any]:
    snap: dict[str, Any] = {
        "schema": SCHEMA,
        "taken_at": "2026-12-11T09:30:00+00:00",
        "adapter": {"battery_v": 12.7, "engine_running": False},
        "vehicle": {"vin": "YV1AB12C3D4567890", "name": None},
        "supported": {"18DAF110": [0x05, 0x0C]},
        "status": [
            {
                "ecu": "18DAF110",
                "mil_on": False,
                "stored_count": 0,
                "since_cleared": [{"name": "Catalyst", "complete": True}],
                "this_drive": [],
            }
        ],
        "codes": [],
        "freeze_frame": {"trigger": None, "readings": []},
        "readings": {},
        "samples": {},
        "tests": {},
        "modules": {},
        "raw": [],
    }
    snap.update(overrides)
    return snap


# --- collect -------------------------------------------------------------------------------


def test_collect_reads_everything(snapshot: dict[str, Any]) -> None:
    assert snapshot["schema"] == SCHEMA
    assert snapshot["vehicle"]["vin"] == "YV1AB12C3D4567890"
    assert snapshot["adapter"]["protocol"].startswith("ISO 15765-4")
    assert snapshot["adapter"]["engine_running"] is True
    assert [c["code"] for c in snapshot["codes"]] == ["P0420"]
    assert snapshot["freeze_frame"]["trigger"] == "P0420"
    assert snapshot["tests"]["18DAF110"]
    assert snapshot["modules"]["18DAF110"]["calibration_ids"]
    # sampling ran until the clock passed two seconds, and isn't in the raw log
    assert snapshot["samples"]["18DAF110"]["t_s"] == [0.0, 1.0]
    requests = [r["request"] for r in snapshot["raw"]]
    assert "0100" in requests
    assert requests.count("010C") <= 1
    json.dumps(snapshot)  # JSON-ready


# --- assess --------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("volts", "running", "status", "label"),
    [
        (12.7, False, FINE, "12.7 V"),
        (12.4, False, WATCH, "12.4 V, low"),
        (12.1, False, WATCH, "12.1 V, very low"),
        (14.2, True, FINE, "14.2 V running"),
        (12.9, True, WATCH, "12.9 V running, check charging"),
        (None, False, NOT_TESTED, "not read"),
    ],
)
def test_battery_rules(volts: float | None, running: bool, status: str, label: str) -> None:
    battery = assess_battery({"adapter": {"battery_v": volts, "engine_running": running}})
    assert (battery.status, battery.label) == (status, label)


def test_quiet_stored_code_with_passing_test_is_watch(snapshot: dict[str, Any]) -> None:
    a = assess(snapshot)
    cat = a.system("catalyst")
    assert cat.status == WATCH
    assert cat.passing_since
    assert a.headline.startswith("The check-engine light is off. One stored code, P0420")
    assert a.headline.endswith("it passes.")
    assert a.advice_style == "watch"
    assert a.systems[0].status == WATCH  # worst first


def test_failed_test_is_fault() -> None:
    snap = _minimal(tests={"18DAF110": [_test("0x21", 250, 300, 65535, passed=False)]})
    a = assess(snap)
    assert a.system("catalyst").status == FAULT
    assert a.failed == 1
    assert a.advice == "Have it checked soon."


def test_near_limit_test_is_watch() -> None:
    snap = _minimal(tests={"18DAF110": [_test("0x21", 0.85, 0, 1)]})
    a = assess(snap)
    assert a.system("catalyst").status == WATCH
    assert a.near_limit == 1
    assert a.headline == "No trouble codes. 1 thing worth watching, below."


def test_clean_car() -> None:
    a = assess(_minimal(tests={"18DAF110": [_test("0x21", 0.2, 0, 1)]}))
    assert a.headline == "No trouble codes, and every self-test the car reports passes."
    assert a.advice == "No action needed."
    assert a.system("evap").status == NOT_TESTED


def test_light_on_headline() -> None:
    snap = _minimal(
        status=[
            {
                "ecu": "18DAF110",
                "mil_on": True,
                "stored_count": 1,
                "since_cleared": [],
                "this_drive": [],
            }
        ],
        codes=[
            {
                "kind": "stored",
                "ecu": "18DAF110",
                "code": "P0171",
                "description": "System too lean (bank 1)",
            }
        ],
    )
    a = assess(snap)
    assert a.headline == "The check-engine light is on: P0171, system too lean (bank 1)."
    assert a.system("fuel").status == FAULT


def test_misfire_with_light_on() -> None:
    snap = _minimal(
        status=[
            {
                "ecu": "18DAF110",
                "mil_on": True,
                "stored_count": 1,
                "since_cleared": [],
                "this_drive": [],
            }
        ],
        codes=[
            {
                "kind": "stored",
                "ecu": "18DAF110",
                "code": "P0302",
                "description": "Cylinder 2 misfire",
            }
        ],
    )
    assert "misfire" in assess(snap).headline


def test_pending_code_headline() -> None:
    snap = _minimal(
        codes=[{"kind": "pending", "ecu": "18DAF110", "code": "P0455", "description": ""}]
    )
    a = assess(snap)
    assert "P0455 is pending" in a.headline
    assert a.system("evap").status == FAULT


def test_unfinished_monitor_alone_does_not_raise_status() -> None:
    snap = _minimal()
    snap["status"][0]["since_cleared"] = [{"name": "Evaporative system", "complete": False}]
    assert assess(snap).system("evap").status == NOT_TESTED


def test_out_of_range_sensor_is_watch() -> None:
    reading = {
        "pid": "0x07",
        "name": "Long-term fuel trim, bank 1",
        "text": None,
        "values": {"ltft_b1_pct": {"value": 14.0}},
    }
    coolant = {
        "pid": "0x05",
        "name": "Coolant",
        "text": None,
        "values": {"coolant_c": {"value": 90.0}},
    }
    snap = _minimal(
        readings={"18DAF110": [reading, coolant]},
        adapter={"battery_v": 14.1, "engine_running": True},
    )
    fuel = assess(snap).system("fuel")
    assert fuel.status == WATCH
    assert "outside its usual range" in fuel.evidence[0]


def test_system_for_code() -> None:
    assert system_for_code("P0420").key == "catalyst"
    assert system_for_code("P0304").key == "misfire"
    assert system_for_code("P0715", "18DAF118").key == "transmission"
    assert system_for_code("P1234").key == "engine"


def test_vin_helpers() -> None:
    assert mask_vin("YV1AB12C3D4567890") == "YV1•••••••••67890"
    assert model_year("YV1AB12C3D4567890", TODAY) == 2013
    assert model_year("YV1AB12C3A4567890", TODAY) == 2010
    assert model_year("short") is None


# --- figures -------------------------------------------------------------------------------


def test_sparkline() -> None:
    assert figures.sparkline([1.0]) == ""
    line = figures.sparkline([650.0, 651.0, None, 652.0], min_span=100)
    assert line.startswith("<svg")
    assert "polyline" in line
    # a 2 rpm wobble inside a 100 rpm span stays near the middle
    ys = [float(p.split(",")[1]) for p in line.split('points="')[1].split('"')[0].split()]
    assert max(ys) - min(ys) < 1


def test_word_graphics_clamp() -> None:
    assert 'cx="92.0"' in figures.bullet(1.5)
    assert "out" in figures.range_bar(120, 80, 105, (40, 120))
    assert "left:100.0%" in figures.dot_plot(3.0)
    assert "low" in figures.ratio_bar(0.1, 0.336)
    assert figures.drive_traces([], [1]) == ""


# --- render --------------------------------------------------------------------------------


def test_render_matches_golden(snapshot: dict[str, Any]) -> None:
    page = render_report(snapshot, snapshot_name="snapshot.json", today=TODAY)
    if os.environ.get("IRONMARK_UPDATE_GOLDEN") or not GOLDEN.exists():
        GOLDEN.parent.mkdir(exist_ok=True)
        GOLDEN.write_text(page, encoding="utf-8")
    assert page == GOLDEN.read_text(encoding="utf-8"), "set IRONMARK_UPDATE_GOLDEN=1 to accept"


def test_render_sections_and_privacy(snapshot: dict[str, Any], example_csv: Path) -> None:
    page = render_report(snapshot, drive=load_csv(example_csv), drive_name="drive.csv", today=TODAY)
    for section in ("verdict", "systems", "codes", "tests", "sensors", "drive", "record", "raw"):
        assert f'id="{section}"' in page
    assert "YV1AB12C3D4567890" not in page
    assert "YV1•••••••••67890" in page
    assert "<script" in page
    assert "http://" not in page.replace("http://www.w3.org", "")
    assert "YV1AB12C3D4567890" in render_report(snapshot, show_vin=True)


def test_render_without_tests_or_codes() -> None:
    page = render_report(_minimal(), today=TODAY)
    assert "None stored, pending or permanent." in page
    assert "reported no self-test results" in page
    assert 'id="drive"' not in page
    assert 'href="#drive"' not in page


def test_render_escapes_car_text() -> None:
    page = render_report(_minimal(vehicle={"vin": None, "name": "<b>Mine</b>"}))
    assert "&lt;b&gt;Mine&lt;/b&gt;" in page
    assert "<b>Mine</b>" not in page


def test_misfire_rows_collapse() -> None:
    tests = [_test(f"0x{0xA2 + i:02X}", 0, 0, 30) for i in range(6)]
    page = render_report(_minimal(tests={"18DAF110": tests}))
    assert page.count("Cylinders 1\u20136") == 1


# --- command -------------------------------------------------------------------------------


def test_report_command(
    car: FakeTransport, tmp_path: Path, example_csv: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(cli, "open_adapter", lambda port, trace=None: (car, "ELM327 v2.3"))
    opened: list[str] = []
    monkeypatch.setattr(cli.webbrowser, "open", opened.append)
    code = cli.main(
        [
            "report",
            "--sample",
            "0",
            "--out",
            str(tmp_path),
            "--log",
            str(example_csv),
            "--name",
            "Test car",
        ]
    )
    assert code == 0
    html_file = next(tmp_path.glob("ironmark-*.html"))
    json_file = html_file.with_suffix(".json")
    assert json.loads(json_file.read_text())["schema"] == SCHEMA
    assert "Test car" in html_file.read_text()
    assert opened == [html_file.resolve().as_uri()]

    # re-render from the saved snapshot without the car
    out = tmp_path / "again"
    assert cli.main(["report", "--from", str(json_file), "--out", str(out), "--no-open"]) == 0
    assert (out / html_file.name).exists()


def test_report_from_bad_file(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    bad = tmp_path / "x.json"
    bad.write_text('{"hello": 1}')
    assert cli.main(["report", "--from", str(bad), "--no-open"]) == 2
    assert "not an ironmark snapshot" in capsys.readouterr().err


def test_engine_off_snapshot(car: FakeTransport) -> None:
    car.replies["010C"] = [ecm("04 41 0C 00 00")]
    snap = _snapshot(car)
    assert snap["adapter"]["engine_running"] is False
