"""Render docs/how-it-works-{light,dark}.svg, the README's "how it works" diagram.

uv run python scripts/render_diagram.py
"""

from __future__ import annotations

from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "docs"

THEMES = {
    "light": {
        "bg": "#ffffff",
        "panel": "#f6f5f0",
        "ink": "#1d1d1b",
        "mute": "#6b6a63",
        "line": "#c9c7bb",
        "accent": "#b3261e",
        "card": "#ffffff",
        "screen": "#1d1d1b",
        "screen_ink": "#f6f5f0",
    },
    "dark": {
        "bg": "#0d1117",
        "panel": "#161b22",
        "ink": "#e6edf3",
        "mute": "#8b949e",
        "line": "#30363d",
        "accent": "#f0806f",
        "card": "#0d1117",
        "screen": "#010409",
        "screen_ink": "#e6edf3",
    },
}

SANS = "-apple-system, BlinkMacSystemFont, 'Segoe UI', Helvetica, Arial, sans-serif"
MONO = "ui-monospace, SFMono-Regular, Menlo, Consolas, monospace"


def render(c: dict[str, str]) -> str:
    cylinders = "".join(
        f'<circle cx="115" cy="{y}" r="10" fill="{c["card"]}" stroke="{c["ink"]}" '
        'stroke-width="1.5"/>'
        for y in range(128, 290, 28)
    )
    outputs = [
        (110, "scan", "trouble codes · freeze frame", "readiness monitors"),
        (250, "log", "every exhaust sensor to CSV", "while you drive"),
        (390, "analyze", "grades each catalytic", "converter from the log"),
    ]
    cards = "".join(
        f'<rect x="900" y="{y}" width="256" height="80" rx="10" fill="{c["card"]}" '
        f'stroke="{c["line"]}" stroke-width="1.5"/>'
        f'<text x="922" y="{y + 30}" font-family="{MONO}" font-size="18" font-weight="700" '
        f'fill="{c["accent"]}">ironmark {name}</text>'
        f'<text x="922" y="{y + 52}" font-size="14" fill="{c["mute"]}">{line1}</text>'
        f'<text x="922" y="{y + 69}" font-size="14" fill="{c["mute"]}">{line2}</text>'
        f'<path d="M820 235 C860 235 860 {y + 40} 896 {y + 40}" fill="none" '
        f'stroke="{c["ink"]}" stroke-width="1.5" marker-end="url(#a)"/>'
        for y, name, line1, line2 in outputs
    )
    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1180 560" width="1180" height="560"
 font-family="{SANS}" role="img" aria-label="How ironmark works: the engine computer reads the
 oxygen sensors around each catalytic converter, the vLinker FS USB adapter on the OBD-II port
 turns CAN traffic into serial, and ironmark scans codes, logs a drive and grades the converters.">
<defs>
<marker id="a" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="8" markerHeight="8"
 orient="auto-start-reverse"><path d="M0 0L10 5L0 10z" fill="{c["ink"]}"/></marker>
<pattern id="hc" width="9" height="9" patternUnits="userSpaceOnUse">
<path d="M0 4.5h9M4.5 0v9" stroke="{c["accent"]}" stroke-width="0.8" opacity="0.45"/></pattern>
</defs>
<rect width="1180" height="560" rx="18" fill="{c["bg"]}"/>
<rect x="20" y="20" width="560" height="520" rx="14" fill="{c["panel"]}"/>
<rect x="600" y="20" width="560" height="520" rx="14" fill="{c["panel"]}"/>
<text x="44" y="60" font-size="20" font-weight="700" fill="{c["ink"]}">In the car</text>
<text x="624" y="60" font-size="20" font-weight="700" fill="{c["ink"]}">On your laptop</text>

<rect x="70" y="110" width="90" height="190" rx="12" fill="{c["card"]}" stroke="{c["ink"]}"
 stroke-width="1.5"/>
{cylinders}
<text x="115" y="98" text-anchor="middle" font-size="15" fill="{c["mute"]}">engine</text>
<path d="M160 205 H520" stroke="{c["ink"]}" stroke-width="9" stroke-linecap="round"
 opacity="0.85"/>
<rect x="290" y="178" width="120" height="54" rx="10" fill="{c["card"]}"/>
<rect x="290" y="178" width="120" height="54" rx="10" fill="url(#hc)" stroke="{c["accent"]}"
 stroke-width="2"/>
<text x="350" y="252" text-anchor="middle" font-size="15" fill="{c["accent"]}"
 font-weight="600">catalytic converter</text>
<g stroke="{c["ink"]}" stroke-width="1.5" fill="none">
<path d="M245 214 V365 H260"/><path d="M460 214 V365 H440"/></g>
<circle cx="245" cy="205" r="9" fill="{c["card"]}" stroke="{c["ink"]}" stroke-width="2"/>
<circle cx="460" cy="205" r="9" fill="{c["card"]}" stroke="{c["ink"]}" stroke-width="2"/>
<text x="245" y="176" text-anchor="middle" font-size="15" fill="{c["ink"]}">front O₂</text>
<text x="460" y="176" text-anchor="middle" font-size="15" fill="{c["ink"]}">rear O₂</text>
<text x="548" y="232" text-anchor="end" font-size="13" fill="{c["mute"]}">to tailpipe</text>
<text x="232" y="300" text-anchor="end" font-size="13" fill="{c["mute"]}">λ</text>
<text x="472" y="300" font-size="13" fill="{c["mute"]}">volts</text>

<rect x="260" y="335" width="180" height="60" rx="10" fill="{c["card"]}" stroke="{c["ink"]}"
 stroke-width="1.5"/>
<text x="350" y="361" text-anchor="middle" font-size="16" font-weight="600"
 fill="{c["ink"]}">engine computer</text>
<text x="350" y="381" text-anchor="middle" font-size="13" fill="{c["mute"]}">ECM</text>
<path d="M350 395 V446" stroke="{c["ink"]}" stroke-width="1.5" marker-end="url(#a)"/>
<text x="362" y="426" font-size="13" fill="{c["mute"]}">CAN · 500 kb/s · 11/29-bit</text>
<rect x="260" y="450" width="180" height="60" rx="10" fill="{c["card"]}" stroke="{c["ink"]}"
 stroke-width="1.5"/>
<text x="350" y="476" text-anchor="middle" font-size="16" font-weight="600"
 fill="{c["ink"]}">OBD-II port</text>
<text x="350" y="496" text-anchor="middle" font-size="13" fill="{c["mute"]}">under the dash</text>

<path d="M440 480 H545 V435 H636" fill="none" stroke="{c["ink"]}" stroke-width="3"
 marker-end="url(#a)"/>
<rect x="640" y="400" width="180" height="70" rx="10" fill="{c["card"]}" stroke="{c["accent"]}"
 stroke-width="2"/>
<text x="730" y="429" text-anchor="middle" font-size="16" font-weight="700"
 fill="{c["ink"]}">vLinker FS USB</text>
<text x="730" y="450" text-anchor="middle" font-size="13" fill="{c["mute"]}">ELM327 · FTDI · ~$30</text>
<path d="M730 400 V326" stroke="{c["ink"]}" stroke-width="1.5" marker-end="url(#a)"/>
<text x="742" y="370" font-size="13" fill="{c["mute"]}">USB serial</text>

<rect x="650" y="160" width="160" height="110" rx="8" fill="{c["screen"]}" stroke="{c["ink"]}"
 stroke-width="1.5"/>
<path d="M630 272 H830 L816 296 H644 Z" fill="{c["card"]}" stroke="{c["ink"]}"
 stroke-width="1.5"/>
<text x="664" y="192" font-family="{MONO}" font-size="13" fill="{c["screen_ink"]}">$ ironmark scan</text>
<text x="664" y="214" font-family="{MONO}" font-size="13" fill="{c["accent"]}">P0420</text>
<text x="664" y="236" font-family="{MONO}" font-size="13" fill="{c["screen_ink"]}"
 opacity="0.7">bank 1 working</text>
<rect x="664" y="246" width="8" height="14" fill="{c["screen_ink"]}" opacity="0.8"/>
{cards}
<path d="M1028 330 V386" stroke="{c["mute"]}" stroke-width="1.5" stroke-dasharray="4 4"
 marker-end="url(#a)"/>
<text x="1040" y="364" font-family="{MONO}" font-size="13" fill="{c["mute"]}">drive.csv</text>
</svg>
"""


def main() -> None:
    OUT.mkdir(exist_ok=True)
    for name, colours in THEMES.items():
        path = OUT / f"how-it-works-{name}.svg"
        path.write_text(render(colours))
        print(f"wrote {path.relative_to(OUT.parent)}")


if __name__ == "__main__":
    main()
