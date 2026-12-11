"""Parsing of ELM327 replies: ISO-TP reassembly, ECU naming and trouble-code decoding.

The adapter is configured with headers and spaces on (``ATH1``, ``ATS1``), so each
reply line looks like one of::

    7E8 06 41 00 BE 3F A8 13            # 11-bit CAN id, then the CAN frame
    18 DA F1 10 06 41 00 BE 3F A8 13    # 29-bit CAN id (common on Volvos)
"""

from __future__ import annotations

from collections.abc import Iterable

_NOISE = ("SEARCHING", "BUS INIT", "OK", "STOPPED", "?", "ELM327", ">")
_ERRORS = ("NO DATA", "ERROR", "UNABLE TO CONNECT", "BUFFER FULL", "BUS BUSY")

#: Reply headers of the engine control module on 11-bit and 29-bit CAN.
ENGINE_HEADERS = frozenset({"7E8", "18DAF110"})


def parse_response(lines: Iterable[str]) -> dict[str, list[int]]:
    """Reassemble ISO 15765-2 (ISO-TP) frames into one payload per responding ECU.

    Returns a mapping of reply header (``"7E8"`` or ``"18DAF110"``) to the payload
    bytes, starting at the service byte (for example ``0x43`` for a mode 03 reply).
    Lines that are adapter chatter or errors are ignored.
    """
    messages: dict[str, list[int]] = {}
    pending: dict[str, tuple[int, list[int]]] = {}
    for raw in lines:
        line = raw.strip()
        if not line or line.upper().startswith(_NOISE) or any(e in line for e in _ERRORS):
            continue
        parts = line.split()
        try:
            data = [int(p, 16) for p in parts]
        except ValueError:
            continue
        if len(parts[0]) == 3 and len(parts) >= 2:
            header, frame = parts[0].upper(), data[1:]
        elif len(parts[0]) == 2 and len(parts) >= 5:
            header, frame = "".join(parts[:4]).upper(), data[4:]
        else:
            continue

        kind = frame[0] >> 4
        if kind == 0:  # single frame
            messages[header] = frame[1 : 1 + (frame[0] & 0x0F)]
        elif kind == 1 and len(frame) >= 2:  # first frame of a multi-frame message
            size = ((frame[0] & 0x0F) << 8) | frame[1]
            pending[header] = (size, frame[2:])
        elif kind == 2 and header in pending:  # consecutive frame
            size, received = pending[header]
            received = received + frame[1:]
            if len(received) >= size:
                messages[header] = received[:size]
                del pending[header]
            else:
                pending[header] = (size, received)
    return messages


def decode_dtc(first: int, second: int) -> str:
    """Decode a two-byte diagnostic trouble code, e.g. ``(0x04, 0x20)`` -> ``"P0420"``."""
    system = "PCBU"[first >> 6]
    return f"{system}{(first >> 4) & 0x3}{first & 0x0F:X}{second:02X}"


def is_engine(header: str) -> bool:
    """True if ``header`` is the engine control module's reply address."""
    return header.upper() in ENGINE_HEADERS


def ecu_name(header: str) -> str:
    """A readable name for the ECU that sent a reply."""
    h = header.upper()
    if len(h) == 3 and h.startswith("7E"):
        index = int(h, 16) - 0x7E8
        return {0: "Engine (ECM)", 1: "Transmission (TCM)"}.get(index, f"ECU #{index + 1}")
    if len(h) == 8 and h.startswith("18DAF1"):
        address = int(h[6:], 16)
        names = {0x10: "Engine (ECM)", 0x18: "Transmission (TCM)"}
        return names.get(address, f"ECU 0x{address:02X}")
    return f"ECU {h}"
