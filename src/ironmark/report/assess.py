"""Turn a snapshot into judgments: system statuses, the verdict and the advice.

Every word of judgment in the report comes from the rules here (docs/design/report-ui.md
sections 8 and 9), so the same data always gives the same words.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from ironmark.monitor_tests import TestResult
from ironmark.pids import BY_KEY as PID_KEYS
from ironmark.pids import format_value
from ironmark.protocol import is_engine

Snapshot = dict[str, Any]

FINE, WATCH, FAULT, NOT_TESTED = "fine", "watch", "fault", "not tested"
_RANK = {FAULT: 0, WATCH: 1, FINE: 2, NOT_TESTED: 3}

#: A self-test this close to its limit (or closer) is worth watching.
NEAR_LIMIT = 0.8

#: Usual ranges on a warm engine, used for both the range bars and "watch" checks.
NORMAL: dict[str, tuple[float, float]] = {
    "coolant_c": (80, 105),
    "stft_b1_pct": (-10, 10),
    "stft_b2_pct": (-10, 10),
    "ltft_b1_pct": (-8, 8),
    "ltft_b2_pct": (-8, 8),
    "lambda_b1s1": (0.97, 1.03),
    "lambda_b2s1": (0.97, 1.03),
    "module_v": (13.5, 14.8),
}
#: Of those, the ones whose being out of range is worth flagging (lambda swings by design).
CHECKED = ("coolant_c", "stft_b1_pct", "stft_b2_pct", "ltft_b1_pct", "ltft_b2_pct", "module_v")


@dataclass(frozen=True)
class System:
    key: str
    name: str
    codes: tuple[tuple[str, str], ...] = ()
    monitors: tuple[str, ...] = ()
    mids: tuple[tuple[int, int], ...] = ()
    keys: tuple[str, ...] = ()  #: sensor keys shown in this system's group


SYSTEMS: tuple[System, ...] = (
    System(
        "catalyst",
        "Catalytic converter",
        (("P0420", "P0439"),),
        ("Catalyst", "Heated catalyst", "NMHC catalyst"),
        ((0x21, 0x24), (0x61, 0x64)),
        ("cat_temp_b1s1_c", "cat_temp_b2s1_c", "cat_temp_b1s2_c", "cat_temp_b2s2_c"),
    ),
    System(
        "o2",
        "Oxygen sensors",
        (("P0130", "P0167"), ("P2195", "P2198"), ("P2270", "P2273")),
        ("O2 sensor", "O2 sensor heater", "Exhaust gas sensor"),
        ((0x01, 0x10), (0x41, 0x50)),
        (
            "lambda_b1s1",
            "lambda_b2s1",
            "o2_b1s1_v",
            "o2_b1s2_v",
            "o2_b2s1_v",
            "o2_b2s2_v",
            "wb_lambda_b1s1",
            "wb_lambda_b2s1",
            "lambda_b1s1_ma",
            "lambda_b2s1_ma",
        ),
    ),
    System(
        "fuel",
        "Fuel system",
        (("P0087", "P0093"), ("P0170", "P0175")),
        ("Fuel system",),
        ((0x81, 0x84),),
        (
            "fuel_system",
            "stft_b1_pct",
            "ltft_b1_pct",
            "stft_b2_pct",
            "ltft_b2_pct",
            "fuel_pressure_kpa",
            "fuel_rail_kpa",
            "fuel_rail_gauge_kpa",
            "fuel_rail_abs_kpa",
            "fuel_rate_lh",
            "cmd_lambda",
            "fuel_pct",
            "fuel_type",
            "ethanol_pct",
        ),
    ),
    System("misfire", "Misfire", (("P0300", "P0312"),), ("Misfire",), ((0xA1, 0xAD),)),
    System(
        "evap",
        "Evaporative system",
        (("P0440", "P0457"),),
        ("Evaporative system",),
        ((0x39, 0x3D),),
        ("evap_purge_pct", "evap_pa", "evap_abs_kpa", "evap_pa_wide"),
    ),
    System(
        "egr",
        "EGR / valve timing",
        (("P0010", "P0025"), ("P0400", "P0409")),
        ("EGR / VVT",),
        ((0x31, 0x38),),
        ("egr_cmd_pct", "egr_error_pct"),
    ),
    System(
        "air",
        "Secondary air",
        (("P0410", "P0419"),),
        ("Secondary air",),
        ((0x71, 0x74),),
        ("secondary_air",),
    ),
    System(
        "intake",
        "Air intake",
        (("P0100", "P0113"), ("P0120", "P0124")),
        (),
        (),
        (
            "map_kpa",
            "iat_c",
            "maf_gs",
            "throttle_pct",
            "rel_throttle_pct",
            "throttle_cmd_pct",
            "baro_kpa",
            "ambient_c",
        ),
    ),
    System(
        "cooling",
        "Cooling",
        (("P0115", "P0119"), ("P0125", "P0125"), ("P0128", "P0128")),
        (),
        (),
        ("coolant_c", "oil_c", "coolant_1_c"),
    ),
    System(
        "charging",
        "Charging",
        (("P0560", "P0563"), ("P0620", "P0625")),
        (),
        (),
        ("module_v",),
    ),
    System(
        "engine",
        "Engine",
        (),
        ("Comprehensive components",),
        (),
        (
            "rpm",
            "load_pct",
            "abs_load_pct",
            "timing_deg",
            "speed_kmh",
            "runtime_s",
            "torque_actual_pct",
            "torque_demand_pct",
        ),
    ),
    System("transmission", "Transmission", (("P0700", "P0799"),), (), (), ("gear", "gear_ratio")),
)
BY_KEY = {s.key: s for s in SYSTEMS}

_TCM_HEADERS = ("7E9", "18DAF118")


def system_for_code(code: str, ecu: str = "") -> System:
    if ecu.upper() in _TCM_HEADERS:
        return BY_KEY["transmission"]
    for s in SYSTEMS:
        if any(lo <= code.upper() <= hi for lo, hi in s.codes):
            return s
    return BY_KEY["engine"]


def system_for_mid(mid: int) -> System | None:
    return next((s for s in SYSTEMS if any(lo <= mid <= hi for lo, hi in s.mids)), None)


def system_for_key(key: str) -> System | None:
    return next((s for s in SYSTEMS if key in s.keys), None)


# --- reading the snapshot ------------------------------------------------------------------


def engine_header(snap: Snapshot) -> str | None:
    return next((h for h in snap.get("supported", {}) if is_engine(h)), None)


def latest(snap: Snapshot) -> dict[str, float]:
    """The engine's latest value for every reading key."""
    values: dict[str, float] = {}
    header = engine_header(snap)
    for reading in snap.get("readings", {}).get(header or "", []):
        for key, v in reading["values"].items():
            values[key] = v["value"]
    for key, series in snap.get("samples", {}).get(header or "", {}).items():
        last = next((x for x in reversed(series) if x is not None), None)
        if key != "t_s" and last is not None:
            values[key] = last
    return values


def texts(snap: Snapshot) -> dict[str, str]:
    header = engine_header(snap)
    return {
        r["name"]: r["text"]
        for r in snap.get("readings", {}).get(header or "", [])
        if r.get("text") is not None
    }


def all_tests(snap: Snapshot) -> list[TestResult]:
    return [TestResult.from_dict(t) for ts in snap.get("tests", {}).values() for t in ts]


def light_on(snap: Snapshot) -> bool:
    return any(s["mil_on"] for s in snap.get("status", []))


def monitors(snap: Snapshot) -> dict[str, tuple[bool | None, bool | None]]:
    """Readiness by monitor name: (complete since cleared, complete this drive)."""
    found: dict[str, tuple[bool | None, bool | None]] = {}
    for s in snap.get("status", []):
        for m in s["since_cleared"]:
            found[m["name"]] = (m["complete"], found.get(m["name"], (None, None))[1])
        for m in s["this_drive"]:
            found[m["name"]] = (found.get(m["name"], (None, None))[0], m["complete"])
    return found


# --- assessment ----------------------------------------------------------------------------


@dataclass
class SystemStatus:
    system: System
    status: str = NOT_TESTED
    evidence: list[str] = field(default_factory=list)
    graphic: tuple[str, Any] | None = (
        None  #: ("bullet", used) | ("trim", %) | ("spark", key) | ("ready", None)
    )
    codes: list[dict[str, Any]] = field(default_factory=list)
    tests: list[TestResult] = field(default_factory=list)
    passing_since: bool = False

    @property
    def name(self) -> str:
        return self.system.name


@dataclass
class Battery:
    volts: float | None
    running: bool
    status: str
    label: str  #: "12.1 V, low"


@dataclass
class Assessment:
    headline: str
    advice: str
    advice_style: str  #: "", "watch" or "fault"
    systems: list[SystemStatus]
    battery: Battery
    near_limit: int
    failed: int
    monitors_ready: tuple[int, int]
    light_on: bool

    def system(self, key: str) -> SystemStatus:
        return next(s for s in self.systems if s.system.key == key)


def assess_battery(snap: Snapshot) -> Battery:
    adapter = snap.get("adapter", {})
    volts, running = adapter.get("battery_v"), bool(adapter.get("engine_running"))
    if volts is None:
        return Battery(None, running, NOT_TESTED, "not read")
    if running:
        ok = 13.5 <= volts <= 14.8
        return Battery(
            volts,
            running,
            FINE if ok else WATCH,
            f"{volts:.1f} V running" + ("" if ok else ", check charging"),
        )
    if volts >= 12.6:
        return Battery(volts, running, FINE, f"{volts:.1f} V")
    return Battery(
        volts, running, WATCH, f"{volts:.1f} V, {'low' if volts >= 12.2 else 'very low'}"
    )


def _test_phrase(t: TestResult) -> str:
    where = t.monitor.split(", ", 1)[-1] if ", " in t.monitor else t.monitor
    used = t.limit_used
    if not t.passed:
        return f"{where} failed its self-test"
    return (
        f"{where} test at {used:.0%} of its limit" if used is not None else f"{where} test passes"
    )


def assess(snap: Snapshot) -> Assessment:
    values = latest(snap)
    ready = monitors(snap)
    tests = all_tests(snap)
    battery = assess_battery(snap)
    running = bool(snap.get("adapter", {}).get("engine_running"))
    warm = values.get("coolant_c", 0) >= 80
    pending_codes = {c["code"] for c in snap.get("codes", []) if c["kind"] == "pending"}
    mil = light_on(snap)

    statuses = {s.key: SystemStatus(s) for s in SYSTEMS}
    for code in snap.get("codes", []):
        statuses[system_for_code(code["code"], code["ecu"]).key].codes.append(code)
    for t in tests:
        sys_ = system_for_mid(t.mid)
        if sys_:
            statuses[sys_.key].tests.append(t)

    for st in statuses.values():
        s = st.system
        evidence_found = False
        problems: list[str] = []  # fault reasons
        watches: list[str] = []
        notes: list[str] = []

        # trouble codes
        for code in st.codes:
            evidence_found = True
            if code["kind"] == "stored" and not mil and code["code"] not in pending_codes:
                st.passing_since = True  # decided below once tests are known
            else:
                problems.append(f"{code['code']} {code['kind']}")

        # self-tests
        if st.tests:
            evidence_found = True
            worst = max(st.tests, key=lambda t: (not t.passed, t.limit_used or 0))
            if not worst.passed:
                problems.append(_test_phrase(worst))
                st.passing_since = False
            elif (worst.limit_used or 0) >= NEAR_LIMIT:
                watches.append(_test_phrase(worst))
            elif s.key == "misfire":
                notes.append("no misfires counted on any cylinder")
            else:
                notes.append(
                    f"all {len(st.tests)} self-tests pass"
                    if len(st.tests) > 1
                    else _test_phrase(worst)
                )
            used = worst.limit_used if worst.passed else 1.0
            if used is not None:
                st.graphic = ("bullet", used)

        # readiness
        unfinished = [m for m in s.monitors if ready.get(m, (None, None))[0] is False]
        finished = [m for m in s.monitors if ready.get(m, (None, None))[0] is True]
        if finished and not unfinished:
            evidence_found = True
            if not st.tests:
                notes.append("monitor complete since codes were cleared")
                st.graphic = st.graphic or ("ready", None)
        if unfinished:
            notes.append("monitor not finished since codes were cleared")

        # stored-but-quiet codes
        if st.passing_since:
            quiet = [c["code"] for c in st.codes if c["kind"] == "stored"]
            confirmed = bool(st.tests) or (finished and not unfinished)
            label = ", ".join(quiet)
            if confirmed and not problems:
                watches.append(f"{label} stored, passing since")
            else:
                st.passing_since = False
                problems.append(f"{label} stored, not re-tested yet")

        # sensors
        if s.key == "fuel" and "ltft_b1_pct" in values:
            evidence_found = True
            trims = [values[k] for k in ("ltft_b1_pct", "ltft_b2_pct") if k in values]
            text = " and ".join(f"{format_value(v, '%')}" for v in trims)
            notes.append(f"long-term trims {text}")
            st.graphic = st.graphic or ("trim", sum(trims) / len(trims))
        if s.key == "cooling" and "coolant_c" in values:
            evidence_found = True
            notes.append(f"coolant {values['coolant_c']:.0f} °C")
            st.graphic = st.graphic or ("spark", "coolant_c")
        if s.key == "charging":
            if battery.volts is not None:
                evidence_found = True
                if battery.status == WATCH:
                    watches.append(f"battery {battery.label}")
                else:
                    notes.append(f"battery {battery.label}")
            if running and "module_v" in values:
                evidence_found = True
                notes.append(f"{values['module_v']:.1f} V running")
                st.graphic = st.graphic or ("spark", "module_v")
        if s.key == "intake" and "iat_c" in values:
            evidence_found = True
            notes.append(f"intake air {values['iat_c']:.0f} °C")
        if s.key == "engine" and "rpm" in values:
            evidence_found = True
            notes.append(f"{values['rpm']:.0f} rpm")
        for key in CHECKED:
            if key in s.keys and key in values and (warm or key == "module_v") and running:
                lo, hi = NORMAL[key]
                if not lo <= values[key] <= hi:
                    pid = PID_KEYS.get(key)
                    label = pid.name.lower() if pid else key
                    shown = format_value(values[key], pid.unit if pid else "")
                    watches.append(f"{label} {shown}, outside its usual range")

        if s.key == "transmission" and any(
            is_engine(h) is False and h.upper() in _TCM_HEADERS for h in snap.get("supported", {})
        ):
            evidence_found = True
            if not st.codes:
                notes.append("no codes from the transmission module")

        if problems:
            st.status = FAULT
        elif watches:
            st.status = WATCH
        elif evidence_found:
            st.status = FINE
        else:
            st.status = NOT_TESTED
            if not notes:
                notes.append("not fitted or not reported")
        st.evidence = problems + watches + notes

    systems = sorted(statuses.values(), key=lambda st: _RANK[st.status])
    near = sum(1 for t in tests if t.passed and (t.limit_used or 0) >= NEAR_LIMIT)
    failed = sum(1 for t in tests if not t.passed)
    engine_ready = [r[0] for r in ready.values() if r[0] is not None]
    headline = _headline(snap, statuses)
    advice, style = _advice(snap, systems, battery)
    return Assessment(
        headline,
        advice,
        style,
        systems,
        battery,
        near,
        failed,
        (sum(engine_ready), len(engine_ready)),
        mil,
    )


def _meaning(code: dict[str, Any]) -> str:
    d = code.get("description") or "manufacturer-specific code"
    return d[0].lower() + d[1:]


def _headline(snap: Snapshot, statuses: dict[str, SystemStatus]) -> str:
    codes = snap.get("codes", [])
    stored = [c for c in codes if c["kind"] == "stored"]
    pending = [c for c in codes if c["kind"] == "pending"]
    if light_on(snap):
        if any("P0300" <= c["code"] <= "P0312" for c in codes):
            return (
                "The check-engine light is on for a misfire. Drive gently and get it checked "
                "soon; if the light flashes, stop."
            )
        top = (stored or codes)[0] if codes else None
        n = len({c["code"] for c in codes})
        if top is None:
            return "The check-engine light is on, but no module reported a code."
        more = f" and {n - 1} more" if n > 1 else ""
        return f"The check-engine light is on: {top['code']}, {_meaning(top)}{more}."
    if stored:
        unique = list(dict.fromkeys(c["code"] for c in stored))
        if len(unique) == 1:
            code = stored[0]
            st = statuses[system_for_code(code["code"], code["ecu"]).key]
            tail = (
                "The car has tested it again since, and it passes."
                if st.passing_since
                else "The car hasn't re-tested it yet."
            )
            return (
                f"The check-engine light is off. One stored code, {code['code']}: "
                f"{_meaning(code)}. {tail}"
            )
        return f"The check-engine light is off. {len(unique)} stored codes: {', '.join(unique)}."
    if pending:
        c = pending[0]
        return (
            f"The light is off, but {c['code']} is pending: the car saw a problem once "
            "and is watching for it again."
        )
    watching = sum(1 for s in statuses.values() if s.status == WATCH)
    if watching:
        things = "thing" if watching == 1 else "things"
        return f"No trouble codes. {watching} {things} worth watching, below."
    return "No trouble codes, and every self-test the car reports passes."


def _advice(snap: Snapshot, systems: list[SystemStatus], battery: Battery) -> tuple[str, str]:
    if light_on(snap) or any(s.status == FAULT for s in systems):
        return "Have it checked soon.", "fault"
    if any(s.status == WATCH for s in systems):
        return "No repair needed now. Recheck in a few months.", "watch"
    return "No action needed.", ""


# --- vehicle identity ----------------------------------------------------------------------

_MAKES = {
    "YV1": "Volvo",
    "YV4": "Volvo",
    "YV2": "Volvo",
    "YV3": "Volvo",
    "LYV": "Volvo",
    "7JR": "Volvo",
    "7JD": "Volvo",
}
_YEARS = "ABCDEFGHJKLMNPRSTVWXY123456789"


def model_year(vin: str, today: date | None = None) -> int | None:
    """Model year from VIN position 10, choosing the latest cycle not in the future."""
    if len(vin) != 17 or vin[9] not in _YEARS:
        return None
    index = _YEARS.index(vin[9])
    limit = (today or date.today()).year + 1
    candidates = [1980 + index + 30 * k for k in range(4)]
    return max((y for y in candidates if y <= limit), default=None)


def make(vin: str) -> str | None:
    return _MAKES.get(vin[:3].upper()) if vin else None


def mask_vin(vin: str) -> str:
    return vin[:3] + "•" * (len(vin) - 8) + vin[-5:] if len(vin) > 8 else vin


def two_banks(snap: Snapshot) -> bool | None:
    header = engine_header(snap)
    if header is None:
        return None
    ids = set(snap["supported"][header])
    return bool(ids & {0x08, 0x09, 0x18, 0x19, 0x38, 0x3D, 0x56, 0x57})


def title_parts(snap: Snapshot, today: date | None = None) -> list[str]:
    vin = snap.get("vehicle", {}).get("vin") or ""
    name = snap.get("vehicle", {}).get("name")
    parts = [p for p in (name, make(vin)) if p]
    if not parts:
        parts.append("Vehicle")
    if (year := model_year(vin, today)) is not None:
        parts.append(f"model year {year}")
    banks = two_banks(snap)
    if banks is not None:
        parts.append("two-bank engine" if banks else "one-bank engine")
    return parts


def short_monitor(name: str) -> str:
    """'O2 sensor, bank 1 sensor 1' -> 'Bank 1 sensor 1'."""
    tail = name.split(", ", 1)[1] if ", " in name else name
    return tail[:1].upper() + tail[1:]


def cylinder_number(name: str) -> int | None:
    m = re.search(r"cylinder (\d+)", name)
    return int(m.group(1)) if m else None
