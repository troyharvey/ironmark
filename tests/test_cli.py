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
    assert "No USB serial adapter found" in capsys.readouterr().out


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
    assert "did not answer" in capsys.readouterr().out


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
