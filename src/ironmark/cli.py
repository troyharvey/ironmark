"""Command-line interface: ``ironmark scan | log | analyze | clear | ports``."""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path

from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from ironmark import __version__
from ironmark.analyze import Analysis, analyze, load_csv
from ironmark.codes import describe
from ironmark.elm import AdapterError, Elm327, candidate_ports, open_adapter
from ironmark.logger import default_log_path, log_drive
from ironmark.obd import PENDING, PERMANENT, STORED, Obd, VehicleNotRespondingError
from ironmark.pids import FREEZE, PIDS, SNAPSHOT
from ironmark.protocol import ecu_name

console = Console(highlight=False)

VERDICT_STYLE = {
    "working": "green",
    "borderline": "yellow",
    "likely worn": "red",
    "not enough data": "dim",
}


def _fmt(pid: int, value: float) -> str:
    p = PIDS[pid]
    text = f"{value:.0f}" if value == int(value) or abs(value) >= 100 else f"{value:.2f}"
    return f"{text} {p.unit}".rstrip()


def _readings(values: dict[int, float]) -> Table:
    table = Table(box=None, show_header=False, pad_edge=False)
    for pid, value in values.items():
        table.add_row(PIDS[pid].name, _fmt(pid, value))
    return table


def _connect(args: argparse.Namespace) -> tuple[Elm327, Obd]:
    trace = None
    if args.trace:

        def trace(command: str, lines: list[str]) -> None:
            console.print(f"[dim]  >> {command!r} -> {lines}[/dim]")

    elm, ident = open_adapter(args.port, trace=trace)
    console.print(f"[bold]Adapter[/bold]  {ident} on {elm.port} @ {elm.baud}")
    return elm, Obd(elm)


def _start(obd: Obd) -> None:
    volts = obd.battery_voltage()
    protocol = obd.initialize()
    console.print(f"[bold]Protocol[/bold] {protocol}")
    if volts is not None:
        console.print(f"[bold]Battery[/bold]  {volts:.1f} V at the OBD port")


def cmd_ports(args: argparse.Namespace) -> int:
    ports = candidate_ports()
    if not ports:
        console.print("No serial ports found. Plug in the adapter and try again.")
        return 1
    for port in ports:
        console.print(port)
    return 0


def cmd_scan(args: argparse.Namespace) -> int:
    elm, obd = _connect(args)
    with elm:
        _start(obd)
        if not args.hide_vin and (vin := obd.vin()):
            console.print(f"[bold]VIN[/bold]      {vin}")
        supported = obd.supported_pids()

        for status in obd.status():
            light = "[red]ON[/red]" if status.mil_on else "[green]off[/green]"
            console.print(
                f"\n[bold]{ecu_name(status.header)}[/bold]: check-engine light {light}, "
                f"{status.stored_count} stored emission code(s)"
            )
            if status.monitors:
                table = Table("Readiness monitor", "Status", box=None, pad_edge=False)
                for m in status.monitors:
                    table.add_row(m.name, "complete" if m.complete else "[yellow]not complete[/]")
                console.print(table)

        codes = Table("Kind", "ECU", "Code", "Meaning")
        found: list[str] = []
        for mode, label in ((STORED, "stored"), (PENDING, "pending"), (PERMANENT, "permanent")):
            for header, dtcs in obd.dtcs(mode).items():
                for code in dtcs:
                    found.append(code)
                    codes.add_row(label, ecu_name(header), f"[bold]{code}[/]", describe(code) or "")
        console.print("\n[bold]Trouble codes[/bold]")
        console.print(codes if found else "[green]None stored, pending or permanent.[/]")

        frame = obd.freeze_frame(supported, FREEZE)
        if frame.trigger:
            console.print(f"\n[bold]Freeze frame[/bold]: conditions when {frame.trigger} was set")
            console.print(_readings(frame.values))

        console.print("\n[bold]Current readings[/bold]")
        console.print(_readings(obd.read_many(p for p in SNAPSHOT if p in supported)))

        if found:
            console.print(
                "\nNext: drive with [bold]ironmark log[/bold], then run "
                "[bold]ironmark analyze <file.csv>[/bold] to see what the sensors say."
            )
    return 0


def cmd_log(args: argparse.Namespace) -> int:
    path = args.out or default_log_path()
    elm, obd = _connect(args)
    with elm:
        _start(obd)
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
    elm, obd = _connect(args)
    with elm:
        _start(obd)
        ok = obd.clear_codes()
    console.print("[green]Codes cleared.[/]" if ok else "[red]The ECU did not confirm.[/]")
    return 0 if ok else 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ironmark",
        description="Check-engine-light diagnostics for Volvos over an ELM327 USB adapter.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = parser.add_subparsers(dest="command", metavar="command")

    def with_port(p: argparse.ArgumentParser) -> argparse.ArgumentParser:
        p.add_argument("--port", help="serial port, e.g. /dev/cu.usbserial-XXXX or COM3")
        p.add_argument("--trace", action="store_true", help="print raw adapter traffic")
        return p

    sub.add_parser("ports", help="list serial ports that might be an adapter").set_defaults(
        func=cmd_ports
    )
    scan = with_port(sub.add_parser("scan", help="read codes, freeze frame and readiness"))
    scan.add_argument("--hide-vin", action="store_true", help="don't print the VIN")
    scan.set_defaults(func=cmd_scan)

    log = with_port(sub.add_parser("log", help="log live sensor data to CSV while driving"))
    log.add_argument("--minutes", type=float, default=40, help="how long to log (default 40)")
    log.add_argument("--out", type=Path, help="CSV path (default drive-<timestamp>.csv)")
    log.set_defaults(func=cmd_log)

    an = sub.add_parser("analyze", help="grade the catalytic converters from a drive log")
    an.add_argument("csv", type=Path)
    an.set_defaults(func=cmd_analyze)

    clear = with_port(sub.add_parser("clear", help="clear codes (asks first)"))
    clear.add_argument("--yes", action="store_true", help="skip the confirmation")
    clear.set_defaults(func=cmd_clear)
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
        console.print(f"[red]{exc}[/]")
        return 2
    except VehicleNotRespondingError as exc:
        console.print(
            "[red]The car did not answer.[/] Turn the ignition on (or start the engine) and retry."
            f"\n[dim]Adapter said: {exc}[/]"
        )
        return 3
    except FileNotFoundError as exc:
        console.print(f"[red]{exc}[/]")
        return 2
    return code


if __name__ == "__main__":
    sys.exit(main())
