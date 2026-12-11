"""Word-sized graphics and charts for the report, as SVG or HTML strings.

Every function is pure: numbers in, markup out. Colours come from the page's CSS classes,
so the same figure works in light and dark mode.
"""

from __future__ import annotations

from collections.abc import Sequence

from ironmark.analyze import Analysis, Row, is_steady_cruise


def _svg(w: float, h: float, body: str, cls: str, label: str = "") -> str:
    aria = f'role="img" aria-label="{label}"' if label else 'aria-hidden="true"'
    return f'<svg class="{cls}" viewBox="0 0 {w:g} {h:g}" width="{w:g}" height="{h:g}" {aria}>{body}</svg>'


def sparkline(
    values: Sequence[float | None], *, min_span: float = 0, w: int = 96, h: int = 16
) -> str:
    """A line the height of a word. High and low are dots; so is the last value."""
    pts_in = [(i, v) for i, v in enumerate(values) if v is not None]
    if len(pts_in) < 2:
        return ""
    vs = [v for _, v in pts_in]
    lo, hi = min(vs), max(vs)
    if hi - lo < min_span:
        mid = (hi + lo) / 2
        lo, hi = mid - min_span / 2, mid + min_span / 2
    span = (hi - lo) or 1
    n = len(values) - 1 or 1
    pad = 2
    pts = [
        (pad + i * (w - 2 * pad) / n, h - pad - (v - lo) / span * (h - 2 * pad)) for i, v in pts_in
    ]
    line = " ".join(f"{x:.1f},{y:.1f}" for x, y in pts)
    ext = {vs.index(min(vs)), vs.index(max(vs))}
    dots = "".join(
        f'<circle cx="{pts[i][0]:.1f}" cy="{pts[i][1]:.1f}" r="1.6" class="ext"/>' for i in ext
    )
    end = f'<circle cx="{pts[-1][0]:.1f}" cy="{pts[-1][1]:.1f}" r="1.8" class="end"/>'
    return _svg(w, h, f'<polyline points="{line}"/>{dots}{end}', "spark")


def bullet(used: float, status: str = "", *, w: int = 96, h: int = 16) -> str:
    """A dot on a track that ends at the limit: how much of a limit is used."""
    x0, x1 = 3, w - 4
    x = x0 + max(0.0, min(used, 1.0)) * (x1 - x0)
    body = (
        f'<line x1="{x0}" y1="{h / 2:g}" x2="{x1}" y2="{h / 2:g}" class="track"/>'
        f'<line x1="{x1}" y1="3" x2="{x1}" y2="{h - 3}" class="limit"/>'
        f'<circle cx="{x:.1f}" cy="{h / 2:g}" r="3.2" class="dot"/>'
    )
    return _svg(w, h, body, f"bullet {status}".strip())


def centred(value: float, span: float, *, w: int = 96, h: int = 16) -> str:
    """A dot on a scale centred on zero, from -span to +span (fuel trims)."""
    mid = w / 2
    x = mid + max(-1.0, min(1.0, value / span)) * (w / 2 - 4)
    body = (
        f'<line x1="4" y1="{h / 2:g}" x2="{w - 4}" y2="{h / 2:g}" class="track"/>'
        f'<line x1="{mid:g}" y1="3" x2="{mid:g}" y2="{h - 3}" class="zero"/>'
        f'<circle cx="{x:.1f}" cy="{h / 2:g}" r="3.2" class="dot"/>'
    )
    return _svg(w, h, body, "bullet")


def range_bar(
    value: float, lo: float, hi: float, scale: tuple[float, float], *, w: int = 96, h: int = 16
) -> str:
    """The usual range as a shaded band, the current value as a dot."""
    a, b = scale

    def sx(v: float) -> float:
        return 3 + (max(a, min(b, v)) - a) / (b - a) * (w - 6)

    out = "" if lo <= value <= hi else " out"
    body = (
        f'<line x1="3" y1="{h / 2:g}" x2="{w - 3}" y2="{h / 2:g}" class="track"/>'
        f'<rect x="{sx(lo):.1f}" y="{h / 2 - 3:g}" width="{sx(hi) - sx(lo):.1f}" height="6" class="band"/>'
        f'<circle cx="{sx(value):.1f}" cy="{h / 2:g}" r="3.2" class="dot"/>'
    )
    return _svg(w, h, body, f"range{out}")


def dot_plot(used: float, status: str = "") -> str:
    """One row of the self-test dot plot. HTML, so the dot keeps its size on a phone."""
    pct = max(0.0, min(used, 1.0)) * 100
    return (
        f'<div class="dp {status}" role="img" aria-label="{used:.0%} of limit">'
        f'<b style="left:{pct:.1f}%"></b></div>'
    )


def ratio_bar(ratio: float, minimum: float, *, w: int = 300, h: int = 16) -> str:
    x = max(0.0, min(ratio, 1.0)) * (w - 4)
    xm = minimum * (w - 4)
    low = " low" if ratio < minimum else ""
    body = (
        f'<rect x="0" y="4" width="{x:.1f}" height="8" class="bar"/>'
        f'<line x1="{xm:.1f}" x2="{xm:.1f}" y1="0" y2="{h}" class="min"/>'
    )
    return _svg(w, h, body, f"ratio{low}")


#: The drive figure's panels: key, label, unit, scale, reference lines.
DRIVE_PANELS: tuple[tuple[str, str, str, tuple[float, float], tuple[float, ...]], ...] = (
    ("speed_kmh", "Speed", "km/h", (0, 120), ()),
    ("coolant_c", "Coolant", "°C", (20, 110), ()),
    ("lambda_b1s1", "Front λ, bank 1", "λ", (0.85, 1.15), (1.0,)),
    ("o2_b1s2_v", "Rear O₂, bank 1", "V", (0, 1), (0.6,)),
    ("o2_b2s2_v", "Rear O₂, bank 2", "V", (0, 1), (0.6,)),
)


def drive_traces(rows: Sequence[Row], banks: Sequence[int]) -> str:
    """The whole drive as stacked traces on one time axis, steady cruise shaded."""
    panels = [p for p in DRIVE_PANELS if any(r.get(p[0]) is not None for r in rows)]
    if not rows or not panels:
        return ""
    width, ph, gap = 1000, 64, 14
    tmax = float(rows[-1].get("t_s") or 1) or 1.0

    def tx(t: float) -> float:
        return t / tmax * width

    cruise = [is_steady_cruise(r, list(banks)) for r in rows]
    bands: list[tuple[float, float]] = []
    start: int | None = None
    for i, c in enumerate([*cruise, False]):
        if c and start is None:
            start = i
        elif not c and start is not None:
            bands.append(
                (tx(float(rows[start]["t_s"] or 0) - 1.5), tx(float(rows[i - 1]["t_s"] or 0) + 1.5))
            )
            start = None

    height = len(panels) * (ph + gap) + 24
    out = [
        f'<svg viewBox="-150 0 {width + 210} {height}" class="drive" role="img" aria-label="The drive as stacked sensor traces">'
    ]
    for i, (key, label, unit, (lo, hi), refs) in enumerate(panels):
        y0 = i * (ph + gap)
        out += [
            f'<rect x="{a:.1f}" y="{y0}" width="{max(b - a, 1.5):.1f}" height="{ph}" class="cruise"/>'
            for a, b in bands
        ]
        for ref in refs:
            yr = y0 + ph - (ref - lo) / (hi - lo) * ph
            out.append(f'<line x1="0" x2="{width}" y1="{yr:.1f}" y2="{yr:.1f}" class="ref"/>')
            out.append(f'<text x="{width + 6}" y="{yr + 4:.1f}" class="lab">{ref:g}</text>')
        pts = []
        for r in rows:
            v = r.get(key)
            if v is not None and r.get("t_s") is not None:
                v = max(lo, min(hi, float(v)))
                pts.append(
                    f"{tx(float(r['t_s'] or 0)):.1f},{y0 + ph - (v - lo) / (hi - lo) * ph:.1f}"
                )
        out.append(f'<polyline points="{" ".join(pts)}" class="trace"/>')
        out.append(
            f'<text x="-12" y="{y0 + ph / 2 + 5:g}" text-anchor="end" class="name">{label}</text>'
        )
        out.append(f'<text x="{width + 6}" y="{y0 + 10}" class="lab">{hi:g}</text>')
        out.append(f'<text x="{width + 6}" y="{y0 + ph}" class="lab">{lo:g} {unit}</text>')
    yx = len(panels) * (ph + gap) + 4
    step = 5 if tmax > 600 else 1
    for m in range(0, int(tmax // 60) + 1, step):
        out.append(
            f'<text x="{tx(m * 60):.1f}" y="{yx + 12}" text-anchor="middle" class="lab">{m}</text>'
        )
    out.append(f'<text x="{width + 6}" y="{yx + 12}" class="lab">min</text></svg>')
    return "".join(out)


def histogram(counts: Sequence[int], label: str) -> str:
    """Rear O₂ voltage during steady cruise, 0 to 1 V, with the 0.6 V line."""
    w, h, n = 300, 90, len(counts)
    if not n:
        return ""
    mx = max(counts) or 1
    bw = w / n
    out = [f'<svg viewBox="-6 -14 {w + 14} {h + 36}" class="hist" role="img" aria-label="{label}">']
    for i, c in enumerate(counts):
        bh = c / mx * h
        cls = "hi" if (i + 1) / n > 0.6 else ""
        out.append(
            f'<rect x="{i * bw + 1:.1f}" y="{h - bh:.1f}" width="{bw - 2:.1f}" height="{bh:.1f}" class="{cls}"/>'
        )
        if c:
            out.append(
                f'<text x="{i * bw + bw / 2:.1f}" y="{h - bh - 4:.1f}" text-anchor="middle" class="lab">{c}</text>'
            )
    out.append(f'<line x1="{0.6 * w:g}" x2="{0.6 * w:g}" y1="-10" y2="{h}" class="ref"/>')
    out.append(f'<line x1="0" x2="{w}" y1="{h}" y2="{h}" class="axis"/>')
    for v in (0, 0.2, 0.4, 0.6, 0.8, 1.0):
        out.append(
            f'<text x="{v * w:.1f}" y="{h + 16}" text-anchor="middle" class="lab">{v:.1f}</text>'
        )
    out.append(f'<text x="{w}" y="{h + 30}" text-anchor="end" class="lab">volts</text></svg>')
    return "".join(out)


def drive_figures(rows: Sequence[Row], analysis: Analysis) -> tuple[str, list[str]]:
    banks = [b.bank for b in analysis.banks] or [1]
    hists = [histogram(b.histogram, f"Bank {b.bank} rear O2 histogram") for b in analysis.banks]
    return drive_traces(rows, banks), hists
