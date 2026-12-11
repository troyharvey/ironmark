"""Turn any raw OBD-II or UDS reply payload into readable lines (used by ``ironmark shell``)."""

from __future__ import annotations

from collections.abc import Sequence

from ironmark.codes import describe
from ironmark.monitor_tests import decode_results
from ironmark.pids import BITMAPS, PIDS, format_value
from ironmark.protocol import decode_dtc
from ironmark.vehicle_info import (
    decode_calibration_ids,
    decode_cvns,
    decode_ecu_name,
    decode_in_use,
    decode_vin,
)

#: ISO 14229 negative response codes (reply ``7F <service> <code>``).
NEGATIVE_RESPONSES = {
    0x10: "general reject",
    0x11: "service not supported",
    0x12: "sub-function not supported",
    0x13: "wrong message length or format",
    0x14: "response too long",
    0x21: "busy, repeat request",
    0x22: "conditions not correct",
    0x24: "request sequence error",
    0x25: "no response from sub-net component",
    0x26: "failure prevents execution",
    0x31: "request out of range",
    0x33: "security access denied",
    0x35: "invalid key",
    0x36: "exceeded number of attempts",
    0x37: "required time delay not expired",
    0x70: "upload/download not accepted",
    0x71: "transfer data suspended",
    0x72: "general programming failure",
    0x73: "wrong block sequence counter",
    0x78: "response pending",
    0x7E: "sub-function not supported in active session",
    0x7F: "service not supported in active session",
}

#: Service names by request byte (OBD-II modes and common UDS services).
SERVICES = {
    0x01: "show current data",
    0x02: "show freeze frame data",
    0x03: "show stored trouble codes",
    0x04: "clear trouble codes",
    0x05: "O2 sensor test results (non-CAN)",
    0x06: "on-board monitor test results",
    0x07: "show pending trouble codes",
    0x08: "control on-board system",
    0x09: "vehicle information",
    0x0A: "show permanent trouble codes",
    0x10: "UDS diagnostic session control",
    0x11: "UDS ECU reset",
    0x14: "UDS clear diagnostic information",
    0x19: "UDS read DTC information",
    0x22: "UDS read data by identifier",
    0x23: "UDS read memory by address",
    0x27: "UDS security access",
    0x28: "UDS communication control",
    0x2E: "UDS write data by identifier",
    0x2F: "UDS input/output control",
    0x31: "UDS routine control",
    0x34: "UDS request download",
    0x35: "UDS request upload",
    0x36: "UDS transfer data",
    0x37: "UDS request transfer exit",
    0x3D: "UDS write memory by address",
    0x3E: "UDS tester present",
    0x85: "UDS control DTC setting",
}


def _hex(data: Sequence[int]) -> str:
    return " ".join(f"{b:02X}" for b in data)


def _bitmap(base: int, data: Sequence[int]) -> str:
    bits = int.from_bytes(bytes(data[:4]), "big")
    found = [base + i + 1 for i in range(32) if bits & (1 << (31 - i))]
    return "supports " + (", ".join(f"{p:02X}" for p in found) or "nothing")


def _dtc_list(data: Sequence[int]) -> list[str]:
    codes = [decode_dtc(data[i], data[i + 1]) for i in range(0, len(data) - 1, 2)]
    codes = [c for c in codes if c != "P0000"]
    if not codes:
        return ["no codes"]
    return [f"{c}  {describe(c) or ''}".rstrip() for c in codes]


def explain(payload: Sequence[int]) -> list[str]:
    """Describe a reply payload (starting at its service byte) in plain lines."""
    if not payload:
        return ["empty reply"]
    service, data = payload[0], list(payload[1:])
    if service == 0x7F and len(data) >= 2:
        reason = NEGATIVE_RESPONSES.get(data[1], f"code 0x{data[1]:02X}")
        name = SERVICES.get(data[0], f"service 0x{data[0]:02X}")
        return [f"refused {name}: {reason}"]
    if service < 0x40:
        return [f"request echo or unknown reply: {_hex(payload)}"]
    request = service - 0x40
    if request in (0x01, 0x02) and data:
        pid, rest = data[0], data[1:]
        if request == 0x02 and rest:
            rest = rest[1:]  # skip the frame number
        if pid in BITMAPS:
            return [f"PID {pid:02X}: {_bitmap(pid, rest)}"]
        if request == 0x02 and pid == 0x02 and len(rest) >= 2:
            return [f"freeze frame was stored for {decode_dtc(rest[0], rest[1])}"]
        known = PIDS.get(pid)
        reading = known.read(rest) if known else None
        if reading is None:
            return [f"PID {pid:02X}: {_hex(rest)}"]
        if reading.text is not None:
            return [f"{reading.pid.name}: {reading.text}"]
        return [f"{label}: {value}" for label, value in reading.rows()]
    if request in (0x03, 0x07, 0x0A):
        return _dtc_list(data[1:])  # on CAN the first byte is the code count
    if request == 0x04:
        return ["trouble codes cleared"]
    if request == 0x06:
        if len(data) == 5 and data[0] in BITMAPS:
            return [f"MID {data[0]:02X}: {_bitmap(data[0], data[1:])}"]
        lines = []
        for r in decode_results(payload):
            verdict = "pass" if r.passed else "FAIL"
            lines.append(
                f"{r.monitor} / {r.test}: {format_value(r.value, r.unit)} "
                f"(limits {format_value(r.minimum, r.unit)} to "
                f"{format_value(r.maximum, r.unit)}) {verdict}"
            )
        return lines or [_hex(payload)]
    if request == 0x09 and data:
        info = data[0]
        if info in BITMAPS:
            return [f"infotype {info:02X}: {_bitmap(info, data[1:])}"]
        if info == 0x02:
            return [f"VIN {decode_vin(payload)}"]
        if info == 0x04:
            return [f"calibration ID {c}" for c in decode_calibration_ids(payload)]
        if info == 0x06:
            return [f"calibration verification number {c}" for c in decode_cvns(payload)]
        if info == 0x0A:
            return [f"ECU name {decode_ecu_name(payload)}"]
        if (in_use := decode_in_use(payload)) is not None:
            lines = [
                f"monitoring conditions met {in_use.obd_conditions}, "
                f"ignition cycles {in_use.ignition_cycles}"
            ]
            lines += [f"{r.monitor}: {r.completions}/{r.conditions}" for r in in_use.ratios]
            return lines
    if request in SERVICES:
        return [f"positive reply to {SERVICES[request]}: {_hex(data)}"]
    return [_hex(payload)]
