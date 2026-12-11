"""``ironmark shell``: an interactive console for raw AT, OBD-II and UDS requests.

Type a request in hex (``01 0C``, ``0902``, ``22 F1 90``) and see every ECU's reply,
decoded. Anything that changes the car's state asks first and is refused while moving.
"""

from __future__ import annotations

import contextlib
import re
from collections.abc import Callable
from pathlib import Path

from rich.console import Console
from rich.markup import escape

from ironmark.explain import SERVICES, explain
from ironmark.obd import Obd
from ironmark.protocol import ecu_name, parse_response

#: Services that change something in the car: clearing codes, actuator tests, sessions,
#: resets, writes, routines and programming.
WRITE_SERVICES = frozenset(
    {0x04, 0x08, 0x11, 0x14, 0x27, 0x28, 0x2E, 0x2F, 0x31, 0x34, 0x35, 0x36, 0x37, 0x3D, 0x85}
)

#: AT commands the shell won't send: persistent adapter settings and streaming monitors
#: (which never return to the prompt in a request/response console).
BLOCKED_AT = ("ATPP", "ATMA", "ATMR", "ATMT", "STM", "ATBD")

HELP = """\
[bold]Requests[/bold]
  01 0C            any OBD-II or UDS request in hex; spaces optional
  AT RV            any adapter command (ATSH 7E0 sets the request header)
[bold]Shortcuts[/bold]
  read rpm 05      read PIDs by key or number, decoded
  raw on|off       show the adapter's raw reply lines (default off)
  help             this text
  quit             leave (or Ctrl-D)
[bold]Safety[/bold]
  Requests that change the car (clear codes, actuator tests, writes, resets,
  sessions other than default) ask before sending and are refused while moving."""

_HEX = re.compile(r"^[0-9A-Fa-f\s]+$")

ReadLine = Callable[[str], str]


def is_write(request: bytes) -> bool:
    """True if a request would change the car's state."""
    if not request:
        return False
    service = request[0]
    if service == 0x10:  # session control: only the default session (01) is harmless
        return len(request) < 2 or request[1] != 0x01
    return service in WRITE_SERVICES


class Shell:
    def __init__(
        self,
        obd: Obd,
        console: Console,
        *,
        read_line: ReadLine | None = None,
        history: Path | None = None,
    ) -> None:
        self.obd = obd
        self.console = console
        self.read_line = read_line or input
        self.history = history
        self.show_raw = False

    def run(self) -> int:
        self._load_history()
        self.console.print("Type [bold]help[/bold] for commands, [bold]quit[/bold] to leave.")
        try:
            while True:
                try:
                    line = self.read_line("ironmark> ")
                except EOFError:
                    self.console.print()
                    break
                except KeyboardInterrupt:
                    self.console.print()
                    continue
                if not self.handle(line):
                    break
        finally:
            self._save_history()
        return 0

    def handle(self, line: str) -> bool:
        """Run one line. Returns ``False`` when the user asked to leave."""
        text = line.strip()
        if not text or text.startswith("#"):
            return True
        word, _, rest = text.partition(" ")
        word = word.lower()
        if word in ("quit", "exit", "q"):
            return False
        if word in ("help", "?"):
            self.console.print(HELP)
        elif word == "raw":
            self.show_raw = rest.strip().lower() != "off"
            self.console.print(f"raw replies {'on' if self.show_raw else 'off'}")
        elif word == "read":
            self._read(rest.split())
        elif text.upper().replace(" ", "").startswith(("AT", "ST")):
            self._adapter(text)
        elif _HEX.match(text):
            self._request(text)
        else:
            self.console.print(f"[red]Not a command or hex request:[/] {escape(text)}")
        return True

    def _read(self, names: list[str]) -> None:
        if not names:
            self.console.print("usage: read <pid or key> ...")
        for name in names:
            try:
                reading = self.obd.read(name)
            except KeyError as exc:
                self.console.print(f"[red]{escape(str(exc.args[0]))}[/]")
                continue
            if reading is None:
                self.console.print(f"{escape(name)}: [dim]no reply[/]")
            for label, value in reading.rows() if reading else ():
                self.console.print(f"{label}: [bold]{value}[/]")

    def _adapter(self, text: str) -> None:
        compact = text.upper().replace(" ", "")
        if compact.startswith(BLOCKED_AT):
            self.console.print(
                "[yellow]Not sent.[/] That command changes stored adapter settings or streams "
                "without stopping."
            )
            return
        for line in self.obd.transport.command(compact):
            self.console.print(escape(line))

    def _request(self, text: str) -> None:
        compact = text.replace(" ", "")
        if len(compact) % 2:
            self.console.print("[red]Odd number of hex digits.[/]")
            return
        request = bytes.fromhex(compact)
        if is_write(request) and not self._confirm(request):
            return
        lines = self.obd.transport.command(compact.upper(), timeout=8.0)
        if self.show_raw:
            for line in lines:
                self.console.print(f"[dim]{escape(line)}[/]")
        replies = parse_response(lines)
        if not replies:
            self.console.print(f"[dim]{escape(' '.join(lines) or 'no reply')}[/]")
        for header, payload in replies.items():
            hex_text = " ".join(f"{b:02X}" for b in payload)
            self.console.print(f"[bold]{ecu_name(header)}[/] [dim]{header}[/]  {hex_text}")
            for described in explain(payload):
                self.console.print(f"  {escape(described)}")

    def _confirm(self, request: bytes) -> bool:
        name = SERVICES.get(request[0], f"service 0x{request[0]:02X}")
        if self.obd.is_moving():
            self.console.print(f"[red]Refused:[/] {name} while the car is moving.")
            return False
        self.console.print(f"[yellow]{name.capitalize()} changes the car's state.[/]")
        try:
            answer = self.read_line("Type 'yes' to send: ")
        except (EOFError, KeyboardInterrupt):
            answer = ""
        if answer.strip().lower() != "yes":
            self.console.print("Not sent.")
            return False
        return True

    def _load_history(self) -> None:
        if self.history is None:
            return
        with contextlib.suppress(ImportError, OSError):
            import readline

            readline.read_history_file(self.history)

    def _save_history(self) -> None:
        if self.history is None:
            return
        with contextlib.suppress(ImportError, OSError):
            import readline

            readline.set_history_length(1000)
            readline.write_history_file(self.history)
