"""Render a snapshot as a single self-contained HTML page (docs/design/report-ui.md)."""

from __future__ import annotations

import html
from collections.abc import Sequence
from datetime import date, datetime
from importlib.resources import files
from typing import Any

from ironmark import __version__
from ironmark.analyze import Row, analyze
from ironmark.monitor_tests import TestResult
from ironmark.pids import PIDS, format_value
from ironmark.protocol import ecu_name, is_engine
from ironmark.report import figures
from ironmark.report.assess import (
    FAULT,
    NORMAL,
    SYSTEMS,
    WATCH,
    Assessment,
    Snapshot,
    assess,
    engine_header,
    latest,
    mask_vin,
    monitors,
    short_monitor,
    system_for_key,
    system_for_mid,
    title_parts,
)

#: Scales for range bars.
SCALES: dict[str, tuple[float, float]] = {
    "coolant_c": (40, 120),
    "stft_b1_pct": (-25, 25),
    "stft_b2_pct": (-25, 25),
    "ltft_b1_pct": (-25, 25),
    "ltft_b2_pct": (-25, 25),
    "lambda_b1s1": (0.85, 1.15),
    "lambda_b2s1": (0.85, 1.15),
    "module_v": (11, 16),
}
#: Minimum vertical span of a sparkline by unit, so sensor noise isn't drawn as drama.
SPANS = {
    "rpm": 100,
    "%": 10,
    "°C": 10,
    "V": 0.5,
    "λ": 0.06,
    "km/h": 10,
    "g/s": 2,
    "kPa": 10,
    "mA": 0.2,
}

#: Regulatory minimum in-use ratio per monitor (most are 0.336).
IN_USE_MINIMUM = {"Evap system": 0.260, "Secondary air": 0.260}


def esc(value: object) -> str:
    return html.escape(str(value), quote=True)


class _Notes:
    """Numbered sidenotes and unnumbered margin notes, with phone toggles."""

    def __init__(self) -> None:
        self.n = 0

    def side(self, text: str) -> str:
        self.n += 1
        return (
            f'<label for="sn{self.n}" class="toggle snr"></label>'
            f'<input type="checkbox" id="sn{self.n}" class="toggle"><span class="sn">{text}</span>'
        )

    def margin(self, text: str) -> str:
        self.n += 1
        return (
            f'<label for="sn{self.n}" class="toggle mnr">⊕</label>'
            f'<input type="checkbox" id="sn{self.n}" class="toggle"><span class="mn">{text}</span>'
        )


def _field_name(key: str) -> tuple[str, str]:
    for pid in PIDS.values():
        for f in pid.fields:
            if f.key == key:
                return f.name, f.unit
    return key, ""


def _when(snap: Snapshot) -> str:
    try:
        taken = datetime.fromisoformat(snap["taken_at"])
    except (KeyError, ValueError):
        return ""
    return f"{taken.day} {taken:%B %Y, %H:%M}"


# --- sections ------------------------------------------------------------------------------


def _masthead(snap: Snapshot, show_vin: bool, today: date | None) -> str:
    adapter = snap.get("adapter", {})
    vin = snap.get("vehicle", {}).get("vin")
    values = latest(snap)
    meta = []
    if vin:
        meta.append(f"VIN {esc(vin if show_vin else mask_vin(vin))}")
    if "odometer_km" in values:
        meta.append(f"odometer {values['odometer_km']:,.0f} km")
    elif "dist_cleared_km" in values:
        meta.append(f"{values['dist_cleared_km']:,.0f} km since codes were cleared")
    if adapter.get("ident"):
        meta.append(esc(adapter["ident"]))
    if adapter.get("protocol"):
        meta.append(esc(adapter["protocol"]))
    return (
        '<header class="mast">'
        f'<span class="car">{esc(" · ".join(title_parts(snap, today)))}</span>'
        f"<span>{esc(_when(snap))}</span>"
        f'<span class="meta">{" · ".join(meta)}</span></header>'
    )


def _verdict(a: Assessment, snap: Snapshot) -> str:
    codes = snap.get("codes", [])
    stored = len({c["code"] for c in codes if c["kind"] == "stored"})
    pending = len({c["code"] for c in codes if c["kind"] == "pending"})
    items = [f"light <b>{'on' if a.light_on else 'off'}</b>"]
    if a.light_on:
        items[0] = '<li class="fault">light <b>on</b></li>'
    else:
        items[0] = f"<li>{items[0]}</li>"
    items.append(f"<li><b>{stored}</b> code{'s' if stored != 1 else ''} stored</li>")
    if pending:
        items.append(f'<li class="watch"><b>{pending}</b> pending</li>')
    done, total = a.monitors_ready
    if total:
        items.append(f"<li><b>{done} of {total}</b> monitors ready</li>")
    if a.battery.volts is not None:
        cls = ' class="watch"' if a.battery.status == WATCH else ""
        items.append(f"<li{cls}>battery <b>{esc(a.battery.label)}</b></li>")
    if a.failed:
        items.append(
            f'<li class="fault"><b>{a.failed}</b> self-test{"s" if a.failed > 1 else ""} failed</li>'
        )
    if a.near_limit:
        items.append(
            f'<li class="watch"><b>{a.near_limit}</b> self-test{"s" if a.near_limit > 1 else ""} near '
            f"{'their limits' if a.near_limit > 1 else 'its limit'}</li>"
        )
    advice = esc(a.advice)
    if a.advice_style and ". " in a.advice:
        first, rest = a.advice.split(". ", 1)
        advice = f"{esc(first)}. <em>{esc(rest)}</em>"
    elif a.advice_style:
        advice = f"<em>{advice}</em>"
    return (
        '<section id="verdict" style="margin-top:0">'
        f'<p class="headline">{esc(a.headline)}</p>'
        f'<p class="advice {a.advice_style}">{advice}</p>'
        f'<ul class="status">{"".join(items)}</ul><hr class="rule"></section>'
    )


def _graphic(st: Any, snap: Snapshot) -> str:
    if st.graphic is None:
        return ""
    kind, arg = st.graphic
    if kind == "bullet":
        return figures.bullet(arg, st.status if st.status in (WATCH, FAULT) else "")
    if kind == "trim":
        return figures.centred(arg, 10)
    if kind == "spark":
        series = snap.get("samples", {}).get(engine_header(snap) or "", {}).get(arg, [])
        span = 1.0 if arg == "module_v" else SPANS.get(_field_name(arg)[1], 0)
        return figures.sparkline(series, min_span=span)
    if kind == "ready":
        return '<span class="tick">✓ ready</span>'
    return ""


_LINKS = {
    "catalyst": "#tests",
    "o2": "#tests",
    "misfire": "#tests",
    "evap": "#tests",
    "egr": "#tests",
    "air": "#tests",
    "fuel": "#sensors",
    "cooling": "#sensors",
    "charging": "#sensors",
    "intake": "#sensors",
    "engine": "#sensors",
    "transmission": "#record",
}


def _systems(a: Assessment, snap: Snapshot, notes: _Notes) -> str:
    rows = []
    for st in a.systems:
        link = "#codes" if st.codes else _LINKS.get(st.system.key, "")
        name = f'<a href="{link}">{esc(st.name)}</a>' if link else esc(st.name)
        rows.append(
            f'<tr class="{st.status.replace(" ", "-")}"><td class="name">{name}</td>'
            f'<td class="st">{st.status}</td><td class="g">{_graphic(st, snap)}</td>'
            f'<td class="ev">{esc("; ".join(st.evidence))}</td></tr>'
        )
    note = notes.side(
        "<em>Watch</em> means a self-test is within 20% of its limit, a reading is outside its "
        "usual range, or a stored code hasn't come back. It is not a fault."
    )
    return (
        '<section id="systems"><h2>Systems</h2>'
        '<p class="w">Each part of the car the engine computer watches, with the evidence for its '
        f"status. Anything worth a look rises to the top.{note}</p>"
        '<div class="scroll"><table class="systems"><thead><tr><th>System</th><th>Status</th><th></th>'
        f"<th>Evidence</th></tr></thead><tbody>{''.join(rows)}</tbody></table></div></section>"
    )


def _codes(a: Assessment, snap: Snapshot, notes: _Notes) -> str:
    codes = snap.get("codes", [])
    counts = {
        k: len({c["code"] for c in codes if c["kind"] == k})
        for k in ("stored", "pending", "permanent")
    }
    summary = " · ".join(f"{n} {k}" for k, n in counts.items())
    if not codes:
        return (
            f'<section id="codes"><h2>Trouble codes <small>{summary}</small></h2>'
            '<p class="w">None stored, pending or permanent.</p></section>'
        )
    values = latest(snap)
    merged: dict[tuple[str, str], dict[str, Any]] = {}
    for c in codes:
        entry = merged.setdefault((c["code"], c["ecu"]), {**c, "kinds": []})
        entry["kinds"].append(c["kind"])
    frame = snap.get("freeze_frame", {})
    blocks = []
    first = True
    for (code, ecu), c in merged.items():
        kinds = " · ".join([*c["kinds"], ecu_name(ecu).split(" (")[0].lower()])
        parts = [
            f'<div class="code"><div class="head"><span class="id">{esc(code)}</span>'
            f'<span class="what">{esc(c["description"] or "Manufacturer-specific code")}</span>'
            f'<span class="kind">{esc(kinds)}</span></div>'
        ]
        if first:
            history = []
            if values.get("dist_mil_km"):
                km = f"{values['dist_mil_km']:,.0f}&nbsp;km"
                history.append(
                    f"The light has been on for {km}."
                    if a.light_on
                    else f"The light was on for {km} before the car turned it off by itself."
                )
            if "dist_cleared_km" in values:
                ago = f"{values['dist_cleared_km']:,.0f}&nbsp;km"
                if "warmups" in values:
                    ago += f" and {values['warmups']:.0f} warm-ups"
                history.append(f"Codes were last cleared {ago} ago.")
            if history:
                parts.append(f'<p class="w">{" ".join(history)}</p>')
        if "permanent" in c["kinds"]:
            parts.append(
                '<p class="w">It is also stored as a permanent code, which clears only after the car '
                "re-tests the part and it passes.</p>"
            )
        if frame.get("trigger") == code and frame.get("readings"):
            note = notes.side(
                "The <em>freeze frame</em> is a snapshot the engine computer saves when it stores a "
                "code. Comparing it with now shows whether the fault happened under unusual conditions."
            )
            parts.append(
                f'<p class="w">What the engine was doing when the code was set, beside now.{note}</p>'
            )
            rows = []
            for r in frame["readings"]:
                for key, v in r["values"].items():
                    label, unit = _field_name(key)
                    now = format_value(values[key], unit) if key in values else "—"
                    rows.append(
                        f"<tr><td>{esc(label)}</td><td class='n'>{esc(format_value(v['value'], unit))}</td>"
                        f"<td class='n'>{esc(now)}</td></tr>"
                    )
            parts.append(
                '<div class="scroll"><table class="ff"><thead><tr><th></th><th class="n">When it was set</th>'
                f'<th class="n">Now</th></tr></thead><tbody>{"".join(rows)}</tbody></table></div>'
            )
        parts.append("</div>")
        blocks.append("".join(parts))
        first = False
    return f'<section id="codes"><h2>Trouble codes <small>{summary}</small></h2>{"".join(blocks)}</section>'


def _detail(t: TestResult) -> str:
    v, lo, hi = (format_value(x, t.unit) for x in (t.value, t.minimum, t.maximum))
    if not t.passed:
        return f"{v}, limit {lo} to {hi}: failed"
    return {"max": f"{v}, must stay ≤ {hi}", "min": f"{v}, must stay ≥ {lo}", "none": v}.get(
        t.bound, f"{v}, must stay between {lo} and {hi}"
    )


def _collapse_misfire(tests: list[TestResult]) -> list[tuple[str, TestResult, str]]:
    """Identical per-cylinder results become one row, such as "Cylinders 1-6"."""
    rows: list[tuple[str, TestResult, str]] = []
    cylinders = [t for t in tests if 0xA2 <= t.mid <= 0xAD]
    others = [t for t in tests if t not in cylinders]
    by_test: dict[tuple[int, float, float, float], list[TestResult]] = {}
    for t in cylinders:
        by_test.setdefault((t.tid, t.value, t.minimum, t.maximum), []).append(t)
    for group in by_test.values():
        if len(group) > 1:
            nums = sorted(t.mid - 0xA1 for t in group)
            label = (
                f"Cylinders {nums[0]}\u2013{nums[-1]}"
                if nums == list(range(nums[0], nums[-1] + 1))
                else ("Cylinders " + ", ".join(map(str, nums)))
            )
            rows.append((label, group[0], f"{_detail(group[0])}, each"))
        else:
            rows.append((short_monitor(group[0].monitor), group[0], _detail(group[0])))
    rows += [(short_monitor(t.monitor), t, _detail(t)) for t in others]
    return rows


def _tests(a: Assessment, snap: Snapshot, notes: _Notes) -> str:
    tests = [TestResult.from_dict(t) for ts in snap.get("tests", {}).values() for t in ts]
    groups: dict[str, list[TestResult]] = {}
    for t in tests:
        s = system_for_mid(t.mid)
        groups.setdefault(s.name if s else "Other", []).append(t)
    body = []
    order = sorted(
        groups.items(),
        key=lambda kv: -max((1.0 if not t.passed else (t.limit_used or 0)) for t in kv[1]),
    )
    for name, items in order:
        body.append(f'<tr class="grp"><th colspan="5">{esc(name)}</th></tr>')
        rows = _collapse_misfire(items)
        rows.sort(key=lambda r: -(1.0 if not r[1].passed else (r[1].limit_used or 0)))
        for label, t, detail in rows:
            used = 1.0 if not t.passed else t.limit_used
            st = FAULT if not t.passed else WATCH if (used or 0) >= 0.8 else ""
            test = t.test[:1].lower() + t.test[1:]
            plot = figures.dot_plot(used, st) if used is not None else ""
            pct = "failed" if not t.passed else (f"{used:.0%}" if used is not None else "")
            body.append(
                f'<tr class="{st}"><td class="name">{esc(label)}</td><td class="test">{esc(test)}</td>'
                f'<td class="plot">{plot}</td><td class="n pct">{pct}</td>'
                f'<td class="detail">{esc(detail)}</td></tr>'
            )

    out = ['<section id="tests"><h2>Self-tests and readiness</h2>']
    if tests:
        maker = any(t.tid >= 0x80 for t in tests)
        note = notes.side(
            "Most tests have one real limit, a ceiling or a floor. The scale measures distance to "
            "that limit, so tests in different units share one axis. The value and limit are in each row."
        )
        extra = (
            notes.margin(
                "Tests numbered 0x80 and up are defined by the car maker, who doesn't publish their units."
            )
            if maker
            else ""
        )
        out.append(
            '<p class="w">While you drive, the engine computer tests each emissions part against a '
            "pass/fail limit. Each dot is one test, placed by how much of its limit it uses: the left "
            f"is a comfortable pass, the line on the right is failure.{note}{extra}</p>"
            '<div class="scroll"><table class="tests"><thead><tr><th></th><th></th><th>'
            '<div class="axis-head"><span>comfortable</span><span>at the limit</span></div></th>'
            f'<th class="n">used</th><th></th></tr></thead><tbody>{"".join(body)}</tbody></table></div>'
        )
    else:
        out.append('<p class="w">The car reported no self-test results (mode 06).</p>')

    ready = monitors(snap)
    if ready:

        def cell(v: bool | None) -> str:
            if v is None:
                return '<td class="c no">—</td>'
            return '<td class="c">✓</td>' if v else '<td class="c no">· not yet</td>'

        ready_rows = "".join(
            f"<tr><td>{esc(n.replace('O2', 'O₂'))}</td>{cell(s)}{cell(d)}</tr>"
            for n, (s, d) in ready.items()
        )
        note = notes.side(
            "Emissions inspections usually allow one unfinished monitor on cars from 2001 on. Most "
            "monitors need a mix of city and highway driving to finish."
        )
        out.append(
            '<h2 class="sub2">Readiness</h2>'
            '<p class="w">Whether each monitor has finished testing since the codes were cleared, and '
            f"on this drive. An unfinished monitor isn't a fault.{note}</p>"
            '<table class="ready"><thead><tr><th>Monitor</th><th>Since cleared</th><th>This drive</th>'
            f"</tr></thead><tbody>{ready_rows}</tbody></table>"
        )
    out.append("</section>")
    return "".join(out)


def _sensor_rows(
    readings: list[dict[str, Any]], samples: dict[str, list[float | None]]
) -> dict[str, list[str]]:
    groups: dict[str, list[str]] = {}
    for r in readings:
        if r.get("text") is not None:
            pid = PIDS.get(int(r["pid"], 16))
            key = pid.key if pid else ""
            s = system_for_key(key)
            groups.setdefault(s.name if s else "Other", []).append(
                f"<tr><td>{esc(r['name'])}</td><td class='n'>{esc(r['text'])}</td><td></td><td></td><td></td></tr>"
            )
            continue
        for key, v in r["values"].items():
            label, unit = _field_name(key)
            value = v["value"]
            series = samples.get(key, [])
            span = 1.0 if key == "module_v" else SPANS.get(unit, 0)
            spark = figures.sparkline(series, min_span=span) if series else ""
            rng = NORMAL.get(key)
            bar = figures.range_bar(value, *rng, SCALES[key]) if rng and key in SCALES else ""
            if rng:
                d = 3 if unit == "λ" else 0
                nr = f"±{rng[1]:g}" if rng[0] == -rng[1] else f"{rng[0]:.{d}f}\u2013{rng[1]:.{d}f}"
            else:
                nr = ""
            sign = "+" if unit == "%" and "trim" in label.lower() and value > 0 else ""
            s = system_for_key(key)
            groups.setdefault(s.name if s else "Other", []).append(
                f"<tr><td>{esc(label)}</td><td class='n'>{sign}{esc(format_value(value, unit))}</td>"
                f"<td class='g'>{spark}</td><td class='g'>{bar}</td><td class='nrc'><span class='nr'>{nr}</span></td></tr>"
            )
    return groups


def _sensors(snap: Snapshot, notes: _Notes) -> str:
    all_readings = snap.get("readings", {})
    if not any(all_readings.values()):
        return ""
    engine = engine_header(snap) or ""
    samples = snap.get("samples", {}).get(engine, {})
    t = samples.get("t_s", [])
    seconds = f"last {t[-1]:.0f} seconds" if t and t[-1] else "one reading"
    out = [
        f'<section id="sensors"><h2>Sensors <small>{esc(seconds)}</small></h2>',
        '<p class="w">Every sensor the car reports, grouped by system. The sparkline shows the sample, '
        "its high and low as small dots; the bar shows the usual range on a warm engine, where one is "
        f"well established.{notes.side('Usual ranges apply to a warm engine in closed-loop fuel control. Rear O₂ sensors swinging at idle is common; the drive analysis is the better converter test.')}</p>",
        '<div class="scroll"><table class="sensors"><thead><tr><th></th><th class="n">now</th>'
        "<th>sample</th><th>usual range</th><th></th></tr></thead><tbody>",
    ]
    order = [s.name for s in SYSTEMS] + ["Other"]
    groups = _sensor_rows(all_readings.get(engine, []), samples)
    for name in sorted(groups, key=lambda n: order.index(n) if n in order else 99):
        out.append(f'<tr class="grp"><th colspan="5">{esc(name)}</th></tr>{"".join(groups[name])}')
    for header, readings in all_readings.items():
        if header == engine or not readings:
            continue
        other = _sensor_rows(readings, {})
        out.append(f'<tr class="grp"><th colspan="5">{esc(ecu_name(header))}</th></tr>')
        out += ["".join(rows) for rows in other.values()]
    out.append("</tbody></table></div></section>")
    return "".join(out)


def _drive(rows: Sequence[Row], name: str, notes: _Notes) -> str:
    result = analyze(list(rows))
    traces, hists = figures.drive_figures(rows, result)
    minutes = float(rows[-1].get("t_s") or 0) / 60 if rows else 0
    note = notes.side(
        f"{result.cruise_rows} of {result.total_rows} samples met the steady-cruise conditions. "
        "Samples are a few seconds apart, so the traces show overall behaviour, not every switch."
    )
    verdicts = "".join(
        f"<tr><td>Bank {b.bank}</td><td class='n'>{b.samples}</td><td class='n'>{b.mean_volts:.2f} V</td>"
        f"<td class='n'>{b.steady_share:.0%}</td><td class='n'>{b.switch_share:.0%}</td><td>{esc(b.verdict)}</td></tr>"
        for b in result.banks
    )
    hist_html = "".join(
        f"<div><h3>Bank {b.bank} rear O₂, steady cruise</h3>{h}</div>"
        for b, h in zip(result.banks, hists, strict=False)
    )
    return (
        f'<section id="drive"><h2>Drive analysis <small>{esc(name)} · {minutes:.0f} minutes</small></h2>'
        '<p class="w">A converter that works keeps its rear O₂ sensor steady and high while the front '
        "sensor swings. The test that matters runs during steady cruising, shaded below: warm engine, "
        f"35&nbsp;km/h or more, under load, closed-loop fuel control.{note}</p>"
        f'<figure class="full"><div class="scroll">{traces}</div><figcaption>The whole drive on one '
        "time axis. Shaded: steady cruise. Dashed: λ&nbsp;=&nbsp;1 for the front sensor and 0.6&nbsp;V "
        f'for the rear ones.</figcaption></figure><div class="hists">{hist_html}</div>'
        '<div class="scroll"><table style="margin-top:1.2em"><thead><tr><th>Converter</th>'
        '<th class="n">Samples</th><th class="n">Rear O₂ mean</th><th class="n">Held &gt; 0.6 V</th>'
        f'<th class="n">Switched</th><th>Verdict</th></tr></thead><tbody>{verdicts}</tbody></table></div>'
        "</section>"
    )


def _record(snap: Snapshot, notes: _Notes) -> str:
    modules = snap.get("modules", {})
    if not modules:
        return ""
    rows = "".join(
        f"<tr><td>{esc(m.get('name') or ecu_name(h))}</td><td>{esc(m.get('ecu_name') or '—')}</td>"
        f"<td class='mono'>{esc(', '.join(m.get('calibration_ids') or []) or '—')}</td>"
        f"<td class='mono'>{esc(', '.join(m.get('cvns') or []) or '—')}</td></tr>"
        for h, m in modules.items()
    )
    out = [
        '<section id="record"><h2>Vehicle record</h2>'
        '<p class="w">The modules that answered, the software each runs, and how often each emissions '
        "test has had the chance to run.</p>"
        '<div class="scroll"><table class="modules"><thead><tr><th>Module</th><th>Name</th>'
        f"<th>Calibration</th><th>Verification</th></tr></thead><tbody>{rows}</tbody></table></div>"
    ]
    in_use = next(
        (m["in_use"] for h, m in modules.items() if is_engine(h) and m.get("in_use")), None
    )
    if in_use and in_use.get("ratios"):
        bars = []
        for r in in_use["ratios"]:
            if not r["conditions"] and not r["completions"]:
                continue
            minimum = next(
                (v for k, v in IN_USE_MINIMUM.items() if r["monitor"].startswith(k)), 0.336
            )
            ratio = r["ratio"] if r["ratio"] is not None else 0.0
            bars.append(
                f"<tr><td>{esc(r['monitor'].replace('O2', 'O₂'))}</td><td class='n'>{r['completions']}/{r['conditions']}</td>"
                f"<td class='g wide'>{figures.ratio_bar(ratio, minimum)}</td><td class='n'>{ratio:.2f}</td></tr>"
            )
        note = notes.side(
            "Regulations require a ratio of at least 0.336 for most monitors and 0.260 for the "
            "evaporative leak test. Low ratios are common on cars that make mostly short trips."
        )
        out.append(
            f'<h2 class="sub2">In-use ratios <small>{in_use["obd_conditions"]} drives met the general '
            f'conditions</small></h2><p class="w">How often each test ran, divided by how often it '
            f"could have. The thin line is the regulatory minimum.{note}</p>"
            f'<div class="scroll"><table class="inuse"><tbody>{"".join(bars)}</tbody></table></div>'
        )
    out.append("</section>")
    return "".join(out)


def _raw(snap: Snapshot, show_vin: bool) -> str:
    raw = snap.get("raw", [])
    if not raw:
        return ""
    vin = snap.get("vehicle", {}).get("vin")
    lines = []
    for entry in raw:
        reply = entry["reply"] or [""]
        lines.append(f"&gt; {esc(entry['request']):<14} {esc(reply[0])}")
        lines += [f"{'':16} {esc(r)}" for r in reply[1:]]
    text = "\n".join(lines)
    note = ""
    if vin and not show_vin:
        text = text.replace(vin, mask_vin(vin))
        note = " The VIN travels in several frames, so parts of it may still appear here."
    return (
        '<section id="raw"><details><summary>Raw data: every request and reply</summary>'
        f'<p class="w" style="font-size:14px;color:var(--mute)">Sensor sampling is left out.{note}</p>'
        f"<pre>{text}</pre></details></section>"
    )


_TOC = (
    ("verdict", "Verdict"),
    ("systems", "Systems"),
    ("codes", "Trouble codes"),
    ("tests", "Self-tests"),
    ("sensors", "Sensors"),
    ("drive", "Drive"),
    ("record", "Record"),
    ("raw", "Raw data"),
)


def render_report(
    snap: Snapshot,
    *,
    drive: Sequence[Row] | None = None,
    drive_name: str = "",
    show_vin: bool = False,
    snapshot_name: str = "",
    today: date | None = None,
) -> str:
    """Render a snapshot (and optionally a drive log) as one HTML page."""
    notes = _Notes()
    a = assess(snap)
    sections = [
        _masthead(snap, show_vin, today),
        _verdict(a, snap),
        _systems(a, snap, notes),
        _codes(a, snap, notes),
        _tests(a, snap, notes),
        _sensors(snap, notes),
        _drive(drive, drive_name, notes) if drive else "",
        _record(snap, notes),
        _raw(snap, show_vin),
    ]
    body = "\n".join(s for s in sections if s)
    toc = "\n".join(f'<a href="#{i}">{t}</a>' for i, t in _TOC if f'id="{i}"' in body)
    source = f" from snapshot {esc(snapshot_name)}" if snapshot_name else ""
    colophon = (
        f"Generated by ironmark {esc(snap.get('ironmark') or __version__)}{source}. "
        "Read-only: nothing was written to the car."
    )
    title = " · ".join(["ironmark report", *title_parts(snap, today)[:1], _when(snap)])
    template = files("ironmark.report").joinpath("template.html").read_text(encoding="utf-8")
    return (
        template.replace("{{TITLE}}", esc(title.strip(" ·")))
        .replace("{{VERSION}}", esc(__version__))
        .replace("{{TOC}}", toc)
        .replace("{{BODY}}", body)
        .replace("{{COLOPHON}}", colophon)
    )
