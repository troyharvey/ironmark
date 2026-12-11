"""Plain-English descriptions of the generic (SAE) codes most often behind a check-engine light."""

from __future__ import annotations

_DESCRIPTIONS: dict[str, str] = {
    "P0011": "Intake camshaft timing over-advanced (bank 1)",
    "P0101": "Mass air flow sensor range/performance",
    "P0128": "Thermostat: coolant below regulating temperature",
    "P0130": "O2 sensor circuit (bank 1, sensor 1)",
    "P0133": "O2 sensor slow response (bank 1, sensor 1)",
    "P0135": "O2 sensor heater circuit (bank 1, sensor 1)",
    "P0136": "O2 sensor circuit (bank 1, sensor 2)",
    "P0141": "O2 sensor heater circuit (bank 1, sensor 2)",
    "P0155": "O2 sensor heater circuit (bank 2, sensor 1)",
    "P0161": "O2 sensor heater circuit (bank 2, sensor 2)",
    "P0171": "System too lean (bank 1)",
    "P0172": "System too rich (bank 1)",
    "P0174": "System too lean (bank 2)",
    "P0175": "System too rich (bank 2)",
    "P0300": "Random or multiple cylinder misfire",
    "P0325": "Knock sensor 1 circuit (bank 1)",
    "P0335": "Crankshaft position sensor A circuit",
    "P0340": "Camshaft position sensor A circuit (bank 1)",
    "P0420": "Catalyst efficiency below threshold (bank 1)",
    "P0430": "Catalyst efficiency below threshold (bank 2)",
    "P0440": "Evaporative emission system malfunction",
    "P0441": "Evaporative emission system incorrect purge flow",
    "P0442": "Evaporative emission system small leak",
    "P0455": "Evaporative emission system large leak",
    "P0456": "Evaporative emission system very small leak",
    "P0457": "Evaporative emission leak: fuel cap loose or off",
    "P0500": "Vehicle speed sensor A",
    "P0505": "Idle air control system",
    "P0507": "Idle speed higher than expected",
    "P0562": "System voltage low",
    "P0563": "System voltage high",
    "P0606": "Control module processor fault",
    "P0700": "Transmission control system (see transmission codes)",
    "P2096": "Post-catalyst fuel trim too lean (bank 1)",
    "P2097": "Post-catalyst fuel trim too rich (bank 1)",
    "P2187": "System too lean at idle (bank 1)",
    "P2188": "System too rich at idle (bank 1)",
}
_DESCRIPTIONS.update({f"P030{n}": f"Cylinder {n} misfire" for n in range(1, 9)})


def describe(code: str) -> str | None:
    """Return a short description of a generic trouble code, or ``None`` if unknown."""
    return _DESCRIPTIONS.get(code.upper())
