<h1 align="center">ironmark</h1>

<p align="center">
  <strong>Find out why your Volvo's check-engine light is on, from your terminal.</strong><br>
  Read the codes, log a drive, and let the sensors tell you whether that P0420 means an expensive repair or nothing at all.
</p>

<p align="center">
  <a href="https://github.com/troyharvey/ironmark/actions/workflows/ci.yml"><img alt="CI" src="https://github.com/troyharvey/ironmark/actions/workflows/ci.yml/badge.svg"></a>
  <img alt="Python 3.10+" src="https://img.shields.io/badge/python-3.10%2B-3776ab">
  <a href="https://github.com/astral-sh/uv"><img alt="uv" src="https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/uv/main/assets/badge/v0.json"></a>
  <a href="https://github.com/astral-sh/ruff"><img alt="Ruff" src="https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/ruff/main/assets/badge/v2.json"></a>
  <a href="LICENSE"><img alt="MIT license" src="https://img.shields.io/badge/license-MIT-green"></a>
</p>

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/how-it-works-dark.svg">
    <img alt="How ironmark works: the engine computer reads the oxygen sensors on each side of the catalytic converter, a vLinker FS USB adapter on the OBD-II port turns that into serial data, and ironmark scans codes, logs a drive and grades the converters." src="docs/how-it-works-light.svg" width="880">
  </picture>
</p>

---

A check-engine light tells you almost nothing. The code behind it tells you a little more. **What the car's own sensors were doing when it decided something was wrong** tells you what to fix.

ironmark is a small, dependency-light Python CLI that talks to your Volvo through a ~$30 USB OBD-II adapter. It does three things:

| Command | What it does |
|---|---|
| `ironmark scan` | Reads stored, pending and permanent trouble codes with plain-English meanings, the **freeze frame** (engine conditions when the code was set), the readiness monitors, and the battery voltage. |
| `ironmark log` | Logs every exhaust-related sensor to CSV while you drive: speed, rpm, fuel trims, front and rear O₂ on both banks, catalyst temperature, charging voltage. Every row is flushed as it's read, so nothing is lost if the cable comes out. |
| `ironmark analyze` | Grades each catalytic converter the way the engine computer does: by checking whether the rear O₂ sensor stays steady during warm, steady cruising. |

It is **read-only** unless you run `ironmark clear`, which asks before it erases anything.

## The hardware

You need an ELM327-compatible USB adapter. ironmark is developed against the
**[vLinker FS USB](https://vgatemall.com/products-detail/i-19)** (about $30): a genuine FTDI USB-serial chip, a proper ELM327 v2.3 command set, and automatic HS/MS-CAN switching. macOS and Linux include the FTDI driver, so there's nothing to install. OBDLink SX and most other ELM327/STN USB adapters work too. Cheap Bluetooth clones often don't.

The OBD-II port is under the dashboard, to the left of the steering column.

## Install

With [uv](https://docs.astral.sh/uv/):

```bash
uv tool install git+https://github.com/troyharvey/ironmark
```

Or run it once without installing:

```bash
uvx --from git+https://github.com/troyharvey/ironmark ironmark scan
```

`pipx install git+https://github.com/troyharvey/ironmark` works too.

## Use

Plug the adapter in, turn the ignition on (position II, or start the engine), then:

```bash
ironmark scan
```

```text
Adapter  ELM327 v2.3 on /dev/cu.usbserial-A10KXYZ1 @ 115200
Protocol ISO 15765-4 (CAN 29/500)
Battery  12.1 V at the OBD port

Engine (ECM): check-engine light off, 1 stored emission code(s)
Readiness monitor         Status
Misfire                   complete
Catalyst                  complete
O2 sensor                 not complete
...

Trouble codes
┏━━━━━━━━┳━━━━━━━━━━━━━━┳━━━━━━━┳━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━┓
┃ Kind   ┃ ECU          ┃ Code  ┃ Meaning                                      ┃
┡━━━━━━━━╇━━━━━━━━━━━━━━╇━━━━━━━╇━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━┩
│ stored │ Engine (ECM) │ P0420 │ Catalyst efficiency below threshold (bank 1) │
└────────┴──────────────┴───────┴──────────────────────────────────────────────┘

Freeze frame: conditions when P0420 was set
Vehicle speed   43 km/h
Engine speed    1512 rpm
Coolant temp    93 °C
...
```

Then go for a drive: about 15 minutes to warm up, then 10 or more minutes of steady cruising at 50–90 km/h. Leave the laptop running with the lid open; `caffeinate` keeps a Mac awake.

```bash
caffeinate -i ironmark log --minutes 40
```

Back home:

```bash
ironmark analyze drive-20261210-185821.csv
```

```text
69 of 777 samples were steady cruise (warm, 35+ km/h, under load, closed-loop fuel control).

┏━━━━━━━━━━━┳━━━━━━━━━┳━━━━━━━━━━━━━━┳━━━━━━━━━━━━━━┳━━━━━━━━━━┳━━━━━━━━━┓
┃ Converter ┃ Samples ┃ Rear O2 mean ┃ Held > 0.6 V ┃ Switched ┃ Verdict ┃
┡━━━━━━━━━━━╇━━━━━━━━━╇━━━━━━━━━━━━━━╇━━━━━━━━━━━━━━╇━━━━━━━━━━╇━━━━━━━━━┩
│ Bank 1    │ 69      │ 0.72 V       │ 86%          │ 12%      │ working │
│ Bank 2    │ 69      │ 0.66 V       │ 75%          │ 29%      │ working │
└───────────┴─────────┴──────────────┴──────────────┴──────────┴─────────┘
```

Other commands: `ironmark ports` lists candidate serial ports, `--port` picks one, `--trace` prints raw adapter traffic, and `scan --hide-vin` keeps your VIN out of screenshots.

## How the converter test works

The engine computer deliberately keeps the mixture flickering slightly rich and slightly lean around λ = 1, so the **front** O₂ sensor swings constantly. A healthy catalytic converter stores oxygen during the lean moments and releases it during the rich ones. That smooths the swings away, so the **rear** sensor reads steady and high (about 0.6–0.9 V). A worn converter has lost that oxygen storage, and the swings pass straight through to the rear sensor.

`ironmark analyze` keeps only the samples where the car would run this test itself:

- coolant at 80 °C or more
- 35 km/h or faster, under load
- both front sensors in closed-loop control (λ between 0.95 and 1.05)

That last condition throws out idling and coasting with the fuel cut off, when the rear sensors drop to 0 V for reasons that have nothing to do with the converter. For the remaining samples it reports how often each rear sensor held above 0.6 V and how often it flipped between rich and lean:

| Verdict | Rule |
|---|---|
| **working** | held above 0.6 V at least 70% of the time, and switched on 35% of readings or fewer |
| **likely worn** | held above 0.6 V less than 50% of the time, or switched on 60% of readings or more |
| **borderline** | anything in between |

The adapter reads a full set of sensors about every 3 seconds, so this measures overall behaviour, not a lab-grade switching rate. Treat the verdict as evidence alongside the codes, not a replacement for them.

## A real diagnosis

[`examples/`](examples) holds a real 40-minute drive from a six-cylinder Volvo with a stored P0420. It's the CSV above, and the source of every number in this README. There's also [`p0420-report.html`](examples/p0420-report.html), a Tufte-style write-up of the diagnosis: the whole drive as small-multiple sensor traces, a diagram of the measured system, and what to do next. [View it rendered](https://htmlpreview.github.io/?https://github.com/troyharvey/ironmark/blob/main/examples/p0420-report.html).

The short version: the bank 1 converter is aging and sits near the pass/fail line. It failed its test once, then passed again, and the car turned the light off by itself. On a steady drive its rear sensor was steadier than bank 2's, so no repair was needed.

## Which Volvos

ironmark speaks standard OBD-II over CAN (ISO 15765-4) with **both 11-bit and 29-bit identifiers**. Many Volvos answer on 29-bit CAN, which plenty of generic tools mishandle. That covers most Volvos from about model year 2005 on, across the P2, P3, SPA and CMA platforms.

- **Five-cylinder engines** usually have one converter, so `analyze` reports bank 1 only. **Inline sixes and V8s** have two.
- Older Volvos that use K-line protocols (ISO 9141, KWP2000) aren't supported yet.
- ironmark reads **emissions data from the engine computer**, which is everything behind a check-engine light. Volvo's own module diagnostics (ABS, SRS, central electronics, climate) use proprietary protocols on the low-speed bus and still need Volvo's VIDA software.

Nothing in ironmark is Volvo-only. Any CAN-era OBD-II car should work. Volvos are simply what it's tested on.

## Development

```bash
git clone https://github.com/troyharvey/ironmark && cd ironmark
uv sync                     # Python, dependencies and dev tools
uv run pytest --cov         # tests run against a simulated ELM327, no car needed
uv run ruff check && uv run ruff format --check
uv run mypy                 # strict
uv run python scripts/render_diagram.py   # regenerate docs/how-it-works-*.svg
```

The code is organized in layers:

- `protocol.py` reassembles ISO-TP frames and decodes trouble codes.
- `elm.py` handles the adapter's serial I/O.
- `obd.py` implements the J1979 services.
- `pids.py` holds the sensor table.
- `logger.py` and `analyze.py` implement the drive workflow.
- `cli.py` presents it all.

Tests drive the real code through a fake transport that replays genuine replies from a Volvo, so you can work on ironmark without a car in the driveway.

## Name

Volvo's logo is the *järnmärket*, the iron mark: the ancient symbol for iron, chosen in 1927 to stand for strength and durability. ironmark tries to help keep them that way.

## License

[MIT](LICENSE). Not affiliated with or endorsed by Volvo Cars. Volvo is a trademark of Volvo Trademark Holding AB. Clearing codes doesn't fix the car: use your own judgement, and see a mechanic for anything safety-related.
