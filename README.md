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

ironmark is a small, dependency-light Python CLI and library that talks to your Volvo through a ~$30 USB OBD-II adapter. It speaks the whole standard OBD-II protocol (SAE J1979), and adds a workflow for the most common check-engine mystery: the catalytic converter.

| Command | What it does |
|---|---|
| `ironmark report` | Reads everything below and opens **one page in your browser**: a plain-English verdict at the top, then each system's status, the codes, the self-tests, every sensor and the module record, in more detail as you scroll. Saves the reading as JSON beside it. |
| `ironmark scan` | Stored, pending and permanent trouble codes with plain-English meanings, the full **freeze frame** (engine conditions when the code was set), the readiness monitors, and the battery voltage. |
| `ironmark monitors` | The engine computer's own **self-test results** (mode 06): each monitor's measured value next to its pass/fail limit, and how much of the limit is used. Shows how close a part is to failing before a code ever sets. |
| `ironmark live` | Reads **every supported sensor from every ECU**: 99 standard parameters (138 values), decoded, including multi-value ones like wideband lambda and current. `--pid rpm --pid 05` picks a few. |
| `ironmark info` | Vehicle information (mode 09): VIN, ECU names, software calibration IDs and checksums, and **in-use ratios** (how often each emissions test has actually run). |
| `ironmark shell` | An interactive console: type any AT, OBD-II or UDS request in hex and see each ECU's reply, decoded, including negative responses. |
| `ironmark log` | Logs every exhaust-related sensor to CSV while you drive. Every row is flushed as it's read, so nothing is lost if the cable comes out. |
| `ironmark analyze` | Grades each catalytic converter the way the engine computer does: by checking whether the rear O₂ sensor stays steady during warm, steady cruising. |
| `ironmark pids` | Lists every parameter ironmark decodes, with its key and unit. No adapter needed. |

`scan`, `monitors`, `live`, `info` and `pids` take `--json` for scripting.

It is **read-only by default**. `ironmark clear` and any write typed into the shell (clearing codes, actuator tests, UDS writes, resets, non-default sessions) ask first and are refused while the car reports any speed.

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

### The report

```bash
ironmark report
```

ironmark reads the car for about a minute (it samples the sensors for 30 seconds so each gets a sparkline), writes `ironmark-<date>-<time>.html` and `.json` to the current folder, and opens the page. It's a single file with no outside requests: it works offline, prints cleanly, and follows your system's dark mode.

The page starts with the answer (is anything wrong, and what to do about it) and gets more detailed as you scroll: systems, trouble codes with the freeze frame beside the current readings, every self-test on one scale of how close it is to failing, every sensor against its usual range, and the modules' software and in-use ratios. Raw requests and replies are at the bottom.

```bash
ironmark report --log drive.csv                       # add the drive analysis from `ironmark log`
ironmark report --from ironmark-20261211-093000.json  # re-render a saved reading, no car needed
ironmark report --name "Family wagon" --show-vin      # the VIN is masked unless you ask
```

The design is in [docs/design/report-ui.md](docs/design/report-ui.md).

### Diagnosing the converter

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

To see how close each emissions test is to failing:

```bash
ironmark monitors
```

```text
Self-test results: Engine (ECM)
┏━━━━━━━━━━━━━━━━━━━━━━━━━━━━┳━━━━━━━━━━━━━━━━━━━━━━━━━━┳━━━━━━━━━━━━┳━━━━━━━━━━━━━━┳━━━━━━┳━━━━━━━━┓
┃ Monitor                    ┃ Test                     ┃ Value      ┃ Limit        ┃ Used ┃ Result ┃
┡━━━━━━━━━━━━━━━━━━━━━━━━━━━━╇━━━━━━━━━━━━━━━━━━━━━━━━━━╇━━━━━━━━━━━━╇━━━━━━━━━━━━━━╇━━━━━━╇━━━━━━━━┩
│ O2 sensor, bank 1 sensor 1 │ Rich-to-lean switch time │ 80 ms      │ ≤ 200 ms     │ 40%  │ pass   │
│ Catalyst, bank 1           │ Manufacturer test 0x80   │ 400 counts │ ≥ 300 counts │ 75%  │ pass   │
└────────────────────────────┴──────────────────────────┴────────────┴──────────────┴──────┴────────┘
```

(Illustrative output from the test suite's simulated car. Tests numbered 0x80 and up are defined by the car maker, so their units can be raw counts.)

To poke at the car directly:

```text
$ ironmark shell
ironmark> 01 0C
Engine (ECM) 18DAF110  41 0C 0A 28
  Engine speed: 650 rpm
ironmark> 22 F1 90
Engine (ECM) 18DAF110  7F 22 31
  refused UDS read data by identifier: request out of range
ironmark> read coolant_c fuel_system
Coolant temp: 83 °C
Fuel system status: bank 1: closed loop
```

Other options: `ironmark ports` lists candidate serial ports, `--port` picks one, `--trace` prints raw adapter traffic, and `--hide-vin` (on `scan` and `info`) keeps your VIN out of screenshots.

## Use it as a library

```python
from ironmark import STORED, connect

with connect() as car:  # finds the adapter and the car's protocol
    print(car.read("coolant_c").value)  # 83.0
    print(car.dtcs(STORED))  # {'18DAF110': ['P0420']}
    for result in car.test_results()["18DAF110"]:
        print(result.monitor, result.value, result.limit_used)
    print(car.vehicle_info())  # VIN, calibration IDs, in-use ratios
    print(car.query("22F190"))  # any raw request: {header: payload bytes}
```

`Obd` works over anything with a `command(text) -> list[str]` method, so you can drive it with your own transport, or a fake one in tests.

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
- ironmark covers **standard OBD-II**, which is everything behind a check-engine light. `ironmark shell` can send raw UDS requests to any module that answers on the main CAN bus, but decoding Volvo's own module diagnostics (ABS, SRS, central electronics, climate) is still to come. On older platforms these use proprietary protocols on the low-speed bus.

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
- `obd.py` implements the J1979 services (modes 01–04, 06, 07, 09, 0A) and `connect()`.
- `pids.py` holds the full mode 01 parameter table; `monitor_tests.py` and `vehicle_info.py` decode modes 06 and 09.
- `explain.py` turns any reply into readable text; `shell.py` is the interactive console.
- `logger.py` and `analyze.py` implement the drive workflow.
- `report/` builds the visual report: `collect.py` reads the car into a snapshot, `assess.py` holds every rule that turns it into words, and `render.py` and `figures.py` draw the page.
- `cli.py` presents it all.

Tests drive the real code through a fake transport that replays genuine replies from a Volvo, so you can work on ironmark without a car in the driveway.

## Name

Volvo's logo is the *järnmärket*, the iron mark: the ancient symbol for iron, chosen in 1927 to stand for strength and durability. ironmark tries to help keep them that way.

## License

[MIT](LICENSE). Not affiliated with or endorsed by Volvo Cars. Volvo is a trademark of Volvo Trademark Holding AB. Clearing codes doesn't fix the car: use your own judgement, and see a mechanic for anything safety-related.
