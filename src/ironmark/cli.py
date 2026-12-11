"""Command-line interface.

``ironmark scan | live | monitors | info | shell | log | analyze | clear | pids | ports``
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import webbrowser
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from ironmark import __version__
from ironmark.analyze import Analysis, analyze, load_csv
from ironmark.codes import describe
from ironmark.elm import AdapterError, candidate_ports, open_adapter
from ironmark.logger import default_log_path, log_drive
from ironmark.monitor_tests import TestResult
from ironmark.obd import (
    PENDING,
    PERMANENT,
    STORED,
    Monitor,
    Obd,
    VehicleNotRespondingError,
    WriteRefusedError,
)
from ironmark.pids import PIDS, SNAPSHOT, Reading, format_value, lookup
from ironmark.protocol import ecu_name
from ironmark.shell import Shell

console = Console(highlight=False)
err_console = Console(highlight=False, stderr=True)

VERDICT_STYLE = {
    "working": "green",
    "borderline": "yellow",
    "likely worn": "red",
    "not enough data": "dim",
}


# --- helpers -----------------------------------------------------------------------------


def _say(args: argparse.Namespace) -> Console:
    """Where progress messages go: stderr when stdout is reserved for JSON."""
    return err_console if getattr(args, "json", False) else console


def _emit_json(data: Any) -> None:
    print(json.dumps(data, indent=2, ensure_ascii=False))


def _readings(readings: Sequence[Reading]) -> Table:
    table = Table(box=None, show_header=False, pad_edge=False)
    for reading in readings:
        for label, value in reading.rows():
            table.add_row(label, value)
    return table


def _monitor_table(title: str, monitors: Sequence[Monitor]) -> Table:
    table = Table(title, "Status", box=None, pad_edge=False)
    for m in monitors:
        table.add_row(m.name, "complete" if m.complete else "[yellow]not complete[/]")
    return table


def _connect(args: argparse.Namespace) -> Obd:
    say = _say(args)
    trace = None
    if args.trace:

        def trace(command: str, lines: list[str]) -> None:
            err_console.print(f"[dim]  >> {command!r} -> {lines}[/dim]")

    elm, ident = open_adapter(args.port, trace=trace)
    say.print(f"[bold]Adapter[/bold]  {ident} on {elm.port} @ {elm.baud}")
    obd = Obd(elm)
    obd.adapter = ident
    return obd


def _start(obd: Obd, say: Console) -> float | None:
    volts = obd.battery_voltage()
    protocol = obd.initialize()
    say.print(f"[bold]Protocol[/bold] {protocol}")
    if volts is not None:
        say.print(f"[bold]Battery[/bold]  {volts:.1f} V at the OBD port")
    return volts


# --- commands ----------------------------------------------------------------------------


def cmd_ports(args: argparse.Namespace) -> int:
    ports = candidate_ports()
    if not ports:
        console.print("No serial ports found. Plug in the adapter and try again.")
        return 1
    for port in ports:
        console.print(port)
    return 0


def cmd_pids(args: argparse.Namespace) -> int:
    if args.json:
        _emit_json(
            [
                {
                    "pid": f"0x{p.pid:02X}",
                    "fields": [{"key": f.key, "name": f.name, "unit": f.unit} for f in p.fields],
                }
                for p in PIDS.values()
            ]
        )
        return 0
    table = Table("PID", "Key", "Name", "Unit", box=None, pad_edge=False)
    for p in PIDS.values():
        for i, f in enumerate(p.fields):
            table.add_row(f"{p.pid:02X}" if i == 0 else "", f.key, f.name, f.unit)
    console.print(table)
    console.print(f"\n{len(PIDS)} standard PIDs. Use a key or number with ironmark live --pid.")
    return 0


def cmd_scan(args: argparse.Namespace) -> int:
    say = _say(args)
    with _connect(args) as obd:
        volts = _start(obd, say)
        vin = None if args.hide_vin else obd.vin()
        statuses = obd.status()
        codes: list[dict[str, str]] = []
        for mode, kind in ((STORED, "stored"), (PENDING, "pending"), (PERMANENT, "permanent")):
            for header, dtcs in obd.dtcs(mode).items():
                codes += [
                    {"kind": kind, "ecu": header, "code": c, "description": describe(c) or ""}
                    for c in dtcs
                ]
        frame = obd.freeze_frame()
        supported = obd.supported_pids()
        snapshot = [r for p in SNAPSHOT if p in supported and (r := obd.read(p))]

    if args.json:
        _emit_json(
            {
                "adapter": obd.adapter,
                "protocol": obd.protocol,
                "battery_v": volts,
                "vin": vin,
                "ecus": [
                    {
                        "header": s.header,
                        "name": ecu_name(s.header),
                        "mil_on": s.mil_on,
                        "stored_count": s.stored_count,
                        "monitors": [{"name": m.name, "complete": m.complete} for m in s.monitors],
                    }
                    for s in statuses
                ],
                "codes": codes,
                "freeze_frame": {
                    "trigger": frame.trigger,
                    "readings": [r.as_dict() for r in frame.readings.values()],
                },
                "readings": [r.as_dict() for r in snapshot],
            }
        )
        return 0

    if vin:
        console.print(f"[bold]VIN[/bold]      {vin}")
    for status in statuses:
        light = "[red]ON[/red]" if status.mil_on else "[green]off[/green]"
        console.print(
            f"\n[bold]{ecu_name(status.header)}[/bold]: check-engine light {light}, "
            f"{status.stored_count} stored emission code(s)"
        )
        if status.monitors:
            console.print(_monitor_table("Readiness monitor", status.monitors))

    console.print("\n[bold]Trouble codes[/bold]")
    if codes:
        table = Table("Kind", "ECU", "Code", "Meaning")
        for c in codes:
            table.add_row(c["kind"], ecu_name(c["ecu"]), f"[bold]{c['code']}[/]", c["description"])
        console.print(table)
    else:
        console.print("[green]None stored, pending or permanent.[/]")

    if frame.trigger:
        console.print(f"\n[bold]Freeze frame[/bold]: conditions when {frame.trigger} was set")
        console.print(_readings(list(frame.readings.values())))

    console.print("\n[bold]Current readings[/bold]")
    console.print(_readings(snapshot))
    if codes:
        console.print(
            "\nNext: [bold]ironmark report[/bold] shows it all as a page; "
            "[bold]ironmark log[/bold] records a drive."
        )
    return 0


def cmd_live(args: argparse.Namespace) -> int:
    wanted = {lookup(name).pid for name in args.pid} if args.pid else None
    with _connect(args) as obd:
        _start(obd, _say(args))
        supported = obd.supported_by_ecu()
        if wanted is not None:
            supported = {h: ids & wanted for h, ids in supported.items()}
        readings = obd.read_all(supported)

    if args.json:
        _emit_json(
            {
                header: {
                    "name": ecu_name(header),
                    "readings": [r.as_dict() for r in by_pid.values()],
                }
                for header, by_pid in readings.items()
                if by_pid
            }
        )
        return 0
    if not any(readings.values()):
        console.print("[yellow]No ECU answered those PIDs.[/]")
    for header, by_pid in readings.items():
        if not by_pid:
            continue
        console.print(f"\n[bold]{ecu_name(header)}[/bold] [dim]{header}[/dim]")
        table = Table("PID", "Reading", "Value", box=None, pad_edge=False)
        for pid, reading in by_pid.items():
            for i, (label, value) in enumerate(reading.rows()):
                table.add_row(f"{pid:02X}" if i == 0 else "", label, value)
        console.print(table)
    return 0


def _limits(r: TestResult) -> str:
    low, high = format_value(r.minimum, r.unit), format_value(r.maximum, r.unit)
    return {"max": f"≤ {high}", "min": f"≥ {low}", "none": "none"}.get(r.bound, f"{low} to {high}")


def _used(r: TestResult) -> str:
    used = r.limit_used
    if used is None:
        return ""
    style = "red" if used >= 0.9 else "yellow" if used >= 0.7 else "green"
    return f"[{style}]{used:.0%}[/]"


def cmd_monitors(args: argparse.Namespace) -> int:
    with _connect(args) as obd:
        _start(obd, _say(args))
        statuses = obd.status()
        this_drive = obd.monitors_this_drive()
        results = obd.test_results()

    since_cleared = next((s.monitors for s in statuses if s.monitors), ())
    if args.json:
        _emit_json(
            {
                "since_cleared": [{"name": m.name, "complete": m.complete} for m in since_cleared],
                "this_drive": [{"name": m.name, "complete": m.complete} for m in this_drive],
                "tests": {h: [r.as_dict() for r in rs] for h, rs in results.items()},
            }
        )
        return 0

    if since_cleared:
        console.print()
        console.print(_monitor_table("Readiness since codes cleared", since_cleared))
    if this_drive:
        console.print()
        console.print(_monitor_table("Monitors this drive", this_drive))
    if not results:
        console.print("\n[yellow]No on-board test results (mode 06) reported.[/]")
        return 0
    for header, tests in results.items():
        console.print(f"\n[bold]Self-test results[/bold]: {ecu_name(header)}")
        table = Table("Monitor", "Test", "Value", "Limit", "Used", "Result", pad_edge=False)
        for r in tests:
            table.add_row(
                r.monitor,
                r.test,
                format_value(r.value, r.unit),
                _limits(r),
                _used(r),
                "pass" if r.passed else "[red bold]FAIL[/]",
            )
        console.print(table)
    console.print(
        "\n[dim]Used: how close each result is to its limit (100% fails). Tests numbered "
        "0x80 and up are defined by the car maker; their units may be raw counts.[/dim]"
    )
    return 0


def cmd_info(args: argparse.Namespace) -> int:
    with _connect(args) as obd:
        _start(obd, _say(args))
        info = obd.vehicle_info()
    if args.hide_vin:
        for entry in info.values():
            entry.vin = None

    if args.json:
        _emit_json(
            {header: {"name": ecu_name(header), **e.as_dict()} for header, e in info.items()}
        )
        return 0
    if not info:
        console.print("[yellow]No vehicle information reported.[/]")
    for header, e in info.items():
        console.print(f"\n[bold]{ecu_name(header)}[/bold] [dim]{header}[/dim]")
        table = Table(box=None, show_header=False, pad_edge=False)
        if e.ecu_name:
            table.add_row("Name", e.ecu_name)
        if e.vin:
            table.add_row("VIN", e.vin)
        for cal in e.calibration_ids:
            table.add_row("Calibration ID", cal)
        for cvn in e.cvns:
            table.add_row("Verification no.", cvn)
        console.print(table)
        if e.in_use:
            console.print(
                f"In-use monitor ratios: {e.in_use.ignition_cycles} ignition cycles, "
                f"{e.in_use.obd_conditions} drives met the general conditions"
            )
            ratios = Table("Monitor", "Ran", "Could have", "Ratio", pad_edge=False)
            for r in e.in_use.ratios:
                if r.conditions or r.completions:
                    ratio = "" if r.ratio is None else f"{r.ratio:.2f}"
                    ratios.add_row(r.monitor, str(r.completions), str(r.conditions), ratio)
            console.print(ratios)
    return 0


def cmd_report(args: argparse.Namespace) -> int:
    from ironmark.report import SCHEMA, collect, render_report

    if args.source:
        snapshot = json.loads(args.source.read_text(encoding="utf-8"))
        if not str(snapshot.get("schema", "")).startswith(SCHEMA.split("/")[0]):
            err_console.print(f"[red]{args.source} is not an ironmark snapshot.[/]")
            return 2
        stem = args.source.stem
        snapshot_name = args.source.name
    else:
        with _connect(args) as obd:
            snapshot = collect(
                obd,
                sample_seconds=args.sample,
                progress=lambda msg: console.print(f"[dim]{msg}…[/dim]"),
            )
        stem = time.strftime("ironmark-%Y%m%d-%H%M%S")
        args.out.mkdir(parents=True, exist_ok=True)
        json_path = args.out / f"{stem}.json"
        json_path.write_text(json.dumps(snapshot, indent=1, ensure_ascii=False), encoding="utf-8")
        snapshot_name = json_path.name
        console.print(f"Saved the reading to [bold]{json_path}[/bold]")
    if args.name:
        snapshot.setdefault("vehicle", {})["name"] = args.name

    drive = load_csv(args.log) if args.log else None
    page = render_report(
        snapshot,
        drive=drive,
        drive_name=args.log.name if args.log else "",
        show_vin=args.show_vin,
        snapshot_name=snapshot_name,
    )
    args.out.mkdir(parents=True, exist_ok=True)
    html_path = args.out / f"{stem}.html"
    html_path.write_text(page, encoding="utf-8")
    console.print(f"Wrote the report to [bold]{html_path}[/bold]")
    if not args.no_open:
        webbrowser.open(html_path.resolve().as_uri())
    return 0


def cmd_shell(args: argparse.Namespace) -> int:
    with _connect(args) as obd:
        _start(obd, console)
        history = Path.home() / ".ironmark_history" if sys.stdin.isatty() else None
        return Shell(obd, console, history=history).run()


def cmd_log(args: argparse.Namespace) -> int:
    path = args.out or default_log_path()
    with _connect(args) as obd:
        _start(obd, console)
        supported = obd.supported_pids()
        console.print(
            f"Logging to [bold]{path}[/bold] for up to {args.minutes:g} minutes. "
            "Ctrl-C stops early; every row is saved as it is read.\n"
        )
        show = ("speed_kmh", "rpm", "coolant_c", "o2_b1s2_v", "o2_b2s2_v")

        def on_row(t: float, values: dict[str, float | None]) -> None:
            cells = [f"{k}={values[k]:.2f}" for k in show if values.get(k) is not None]
            console.print(f"[dim]{t:6.0f}s[/dim] " + "  ".join(cells))

        rows = log_drive(obd, supported, args.minutes * 60, path, on_row=on_row)
    console.print(f"\nSaved {rows} rows to [bold]{path}[/bold]. Next: ironmark analyze {path}")
    return 0


def render_analysis(result: Analysis) -> None:
    console.print(
        f"{result.cruise_rows} of {result.total_rows} samples were steady cruise "
        "(warm, 35+ km/h, under load, closed-loop fuel control).\n"
    )
    if not result.banks:
        console.print("[yellow]No rear O2 sensor data in this log.[/]")
        return
    table = Table("Converter", "Samples", "Rear O2 mean", "Held > 0.6 V", "Switched", "Verdict")
    for b in result.banks:
        style = VERDICT_STYLE.get(b.verdict, "")
        table.add_row(
            f"Bank {b.bank}",
            str(b.samples),
            f"{b.mean_volts:.2f} V",
            f"{b.steady_share:.0%}",
            f"{b.switch_share:.0%}",
            f"[{style}]{b.verdict}[/]",
        )
    console.print(table)
    console.print(
        Panel.fit(
            "A working converter keeps its rear O2 sensor steady and high while the front sensor\n"
            "swings. A worn one lets the swings through. Samples are about 3 s apart, so this\n"
            "shows overall behaviour, not a lab-grade switching rate.",
            border_style="dim",
        )
    )


def cmd_analyze(args: argparse.Namespace) -> int:
    render_analysis(analyze(load_csv(args.csv)))
    return 0


def cmd_clear(args: argparse.Namespace) -> int:
    if not args.yes:
        console.print(
            "This clears every trouble code, freeze frame and readiness monitor. "
            "The light comes back if the fault is still there, and monitors must re-run "
            "before an emissions inspection."
        )
        if input("Type 'clear' to continue: ").strip().lower() != "clear":
            console.print("Nothing cleared.")
            return 1
    with _connect(args) as obd:
        _start(obd, console)
        ok = obd.clear_codes()
    console.print("[green]Codes cleared.[/]" if ok else "[red]The ECU did not confirm.[/]")
    return 0 if ok else 1


# --- wiring ------------------------------------------------------------------------------


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ironmark",
        description="OBD-II diagnostics for Volvos (and other cars) over an ELM327 USB adapter.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = parser.add_subparsers(dest="command", metavar="command")

    def command(
        name: str, help_text: str, func: Any, *, adapter: bool = True, json_out: bool = False
    ) -> argparse.ArgumentParser:
        p = sub.add_parser(name, help=help_text, description=help_text)
        if adapter:
            p.add_argument("--port", help="serial port, e.g. /dev/cu.usbserial-XXXX or COM3")
            p.add_argument("--trace", action="store_true", help="print raw adapter traffic")
        if json_out:
            p.add_argument("--json", action="store_true", help="print JSON instead of tables")
        p.set_defaults(func=func)
        return p

    command("ports", "list serial ports that might be an adapter", cmd_ports, adapter=False)

    scan = command(
        "scan", "codes, freeze frame, readiness and key readings", cmd_scan, json_out=True
    )
    scan.add_argument("--hide-vin", action="store_true", help="don't print the VIN")

    live = command("live", "read every supported sensor from every ECU", cmd_live, json_out=True)
    live.add_argument(
        "--pid", action="append", metavar="PID", help="only this PID (key or hex); repeatable"
    )

    command(
        "monitors",
        "readiness monitors and on-board self-test results (mode 06)",
        cmd_monitors,
        json_out=True,
    )
    info = command(
        "info", "VIN, ECU names, software IDs and in-use ratios (mode 09)", cmd_info, json_out=True
    )
    info.add_argument("--hide-vin", action="store_true", help="don't print the VIN")

    report = command("report", "read the car and open a visual report in the browser", cmd_report)
    report.add_argument("--log", type=Path, metavar="CSV", help="include a drive log's analysis")
    report.add_argument(
        "--from",
        dest="source",
        type=Path,
        metavar="JSON",
        help="re-render a saved snapshot instead of reading the car",
    )
    report.add_argument(
        "--sample",
        type=float,
        default=30,
        metavar="SECONDS",
        help="how long to sample sensors for sparklines (default 30)",
    )
    report.add_argument(
        "--show-vin", action="store_true", help="show the full VIN (masked by default)"
    )
    report.add_argument("--name", help='a name for the car, e.g. "Family wagon"')
    report.add_argument(
        "--out", type=Path, default=Path(), help="folder for the report (default: here)"
    )
    report.add_argument("--no-open", action="store_true", help="don't open the report in a browser")

    command("shell", "interactive console for raw AT, OBD-II and UDS requests", cmd_shell)

    log = command("log", "log live sensor data to CSV while driving", cmd_log)
    log.add_argument("--minutes", type=float, default=40, help="how long to log (default 40)")
    log.add_argument("--out", type=Path, help="CSV path (default drive-<timestamp>.csv)")

    an = command(
        "analyze", "grade the catalytic converters from a drive log", cmd_analyze, adapter=False
    )
    an.add_argument("csv", type=Path)

    clear = command("clear", "clear codes (asks first; refused while moving)", cmd_clear)
    clear.add_argument("--yes", action="store_true", help="skip the confirmation")

    command(
        "pids", "list every standard PID ironmark decodes", cmd_pids, adapter=False, json_out=True
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if not getattr(args, "func", None):
        parser.print_help()
        return 0
    try:
        code: int = args.func(args)
    except AdapterError as exc:
        err_console.print(f"[red]{exc}[/]")
        return 2
    except VehicleNotRespondingError as exc:
        err_console.print(
            "[red]The car did not answer.[/] Turn the ignition on (or start the engine) and retry."
            f"\n[dim]Adapter said: {exc}[/]"
        )
        return 3
    except WriteRefusedError as exc:
        err_console.print(f"[red]{exc}[/]")
        return 4
    except (FileNotFoundError, KeyError) as exc:
        err_console.print(f"[red]{exc}[/]")
        return 2
    return code


if __name__ == "__main__":
    sys.exit(main())
