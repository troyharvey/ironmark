import json
from pathlib import Path

import pytest
from conftest import FakeTransport

from ironmark import cli


def test_analyze_command(example_csv: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["analyze", str(example_csv)]) == 0
    out = capsys.readouterr().out
    assert "69 of 777 samples" in out
    assert "Bank 1" in out
    assert "working" in out


def test_no_command_prints_help(capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main([]) == 0
    assert "usage: ironmark" in capsys.readouterr().out


def test_missing_adapter_is_a_clean_error(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr("ironmark.elm.candidate_ports", lambda: [])
    assert cli.main(["scan"]) == 2
    assert "No USB serial adapter found" in capsys.readouterr().err


def test_ports_lists_candidates(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(cli, "candidate_ports", lambda: ["/dev/cu.usbserial-TEST"])
    assert cli.main(["ports"]) == 0
    assert "/dev/cu.usbserial-TEST" in capsys.readouterr().out


def test_clear_requires_confirmation(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("builtins.input", lambda _: "no")
    assert cli.main(["clear"]) == 1


@pytest.fixture
def plugged_in(monkeypatch: pytest.MonkeyPatch, car: FakeTransport) -> FakeTransport:
    monkeypatch.setattr(cli, "open_adapter", lambda port, trace=None: (car, "ELM327 v2.3"))
    return car


def test_scan_reports_code_freeze_frame_and_readiness(
    plugged_in: FakeTransport, capsys: pytest.CaptureFixture[str]
) -> None:
    assert cli.main(["scan"]) == 0
    out = capsys.readouterr().out
    assert "P0420" in out
    assert "Catalyst efficiency below threshold (bank 1)" in out
    assert "conditions when P0420 was set" in out
    assert "not complete" in out  # O2 sensor monitor
    assert "YV1AB12C3D4567890" in out
    assert "12.1 V" in out


def test_scan_can_hide_vin(plugged_in: FakeTransport, capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["scan", "--hide-vin"]) == 0
    assert "YV1AB12C3D4567890" not in capsys.readouterr().out


def test_scan_with_ignition_off(
    monkeypatch: pytest.MonkeyPatch, fake: FakeTransport, capsys: pytest.CaptureFixture[str]
) -> None:
    fake.replies["0100"] = ["UNABLE TO CONNECT"]
    monkeypatch.setattr(cli, "open_adapter", lambda port, trace=None: (fake, "ELM327 v2.3"))
    assert cli.main(["scan"]) == 3
    assert "did not answer" in capsys.readouterr().err


def test_log_writes_csv(plugged_in: FakeTransport, tmp_path: Path) -> None:
    out = tmp_path / "drive.csv"
    assert cli.main(["log", "--minutes", "0.0001", "--out", str(out)]) == 0
    assert out.read_text().startswith("t_s,speed_kmh,rpm,coolant_c")


def test_clear_with_yes(plugged_in: FakeTransport, capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["clear", "--yes"]) == 0
    assert "Codes cleared" in capsys.readouterr().out
    assert "04" in plugged_in.sent


def test_version(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit):
        cli.main(["--version"])
    assert "ironmark" in capsys.readouterr().out


def test_scan_json(plugged_in: FakeTransport, capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["scan", "--json", "--hide-vin"]) == 0
    captured = capsys.readouterr()
    data = json.loads(captured.out)
    assert data["vin"] is None
    assert data["protocol"] == "ISO 15765-4 (CAN 29/500)"
    assert data["codes"] == [
        {
            "kind": "stored",
            "ecu": "18DAF110",
            "code": "P0420",
            "description": "Catalyst efficiency below threshold (bank 1)",
        }
    ]
    assert data["freeze_frame"]["trigger"] == "P0420"
    assert data["ecus"][0]["monitors"]
    assert "Adapter" in captured.err  # progress goes to stderr, keeping stdout pure JSON


def test_live(plugged_in: FakeTransport, capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["live"]) == 0
    out = capsys.readouterr().out
    assert "Engine speed" in out
    assert "650 rpm" in out
    assert "Coolant temp" in out


def test_live_selected_pids_json(
    plugged_in: FakeTransport, capsys: pytest.CaptureFixture[str]
) -> None:
    assert cli.main(["live", "--pid", "rpm", "--pid", "05", "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    readings = data["18DAF110"]["readings"]
    assert [r["pid"] for r in readings] == ["0x05", "0x0C"]
    assert readings[1]["values"]["rpm"] == {"value": 650.0, "unit": "rpm"}


def test_live_nothing_answers(
    plugged_in: FakeTransport, capsys: pytest.CaptureFixture[str]
) -> None:
    assert cli.main(["live", "--pid", "odometer_km"]) == 0
    assert "No ECU answered" in capsys.readouterr().out


def test_live_unknown_pid(plugged_in: FakeTransport, capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["live", "--pid", "warp_factor"]) == 2
    assert "unknown PID" in capsys.readouterr().err


def test_monitors(plugged_in: FakeTransport, capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["monitors"]) == 0
    out = capsys.readouterr().out
    assert "Monitors this drive" in out
    assert "Catalyst, bank 1" in out
    assert "≥ 300" in out
    assert "75%" in out
    assert "Rich-to-lean switch time" in out


def test_monitors_json(plugged_in: FakeTransport, capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["monitors", "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    (catalyst,) = [t for t in data["tests"]["18DAF110"] if t["mid"] == "0x21"]
    assert catalyst["limit_used"] == 0.75
    assert {"name": "O2 sensor", "complete": False} in data["this_drive"]


def test_monitors_without_mode_06(
    monkeypatch: pytest.MonkeyPatch, car: FakeTransport, capsys: pytest.CaptureFixture[str]
) -> None:
    del car.replies["0600"]
    monkeypatch.setattr(cli, "open_adapter", lambda port, trace=None: (car, "ELM327 v2.3"))
    assert cli.main(["monitors"]) == 0
    assert "No on-board test results" in capsys.readouterr().out


def test_info(plugged_in: FakeTransport, capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["info"]) == 0
    out = capsys.readouterr().out
    assert "ECM (EngineControl)" in out
    assert "07970000AA" in out
    assert "1A2B3C4D" in out
    assert "YV1AB12C3D4567890" in out
    assert "Catalyst, bank 1" in out


def test_info_json_hides_vin(plugged_in: FakeTransport, capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["info", "--json", "--hide-vin"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["18DAF110"]["vin"] is None
    assert data["18DAF110"]["in_use"]["ratios"][0]["ratio"] == 0.75


def test_pids(capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["pids"]) == 0
    assert "odometer_km" in capsys.readouterr().out
    assert cli.main(["pids", "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert {"key": "rpm", "name": "Engine speed", "unit": "rpm"} in [
        f for p in data for f in p["fields"]
    ]


def test_shell_command(
    plugged_in: FakeTransport, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    lines = iter(["01 0C", "quit"])
    monkeypatch.setattr("builtins.input", lambda _: next(lines))
    assert cli.main(["shell"]) == 0
    assert "Engine speed: 650 rpm" in capsys.readouterr().out


def test_clear_refused_while_moving(
    plugged_in: FakeTransport, capsys: pytest.CaptureFixture[str]
) -> None:
    plugged_in.replies["010D"] = ["18 DA F1 10 03 41 0D 2B"]
    assert cli.main(["clear", "--yes"]) == 4
    assert "moving" in capsys.readouterr().err
