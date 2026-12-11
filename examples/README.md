# Examples

A real P0420 diagnosis on a six-cylinder Volvo (29-bit CAN, wideband front O₂ sensors).

| File | What it is |
|---|---|
| [`drive-p0420.csv`](drive-p0420.csv) | 40 minutes logged by `ironmark log`: 13 minutes warming up at idle, 18 minutes of driving, then idle. 777 samples about 3 s apart. |
| [`p0420-report.html`](p0420-report.html) | A Tufte-style write-up of the diagnosis built from that log. Open it in a browser, or [view it rendered](https://htmlpreview.github.io/?https://github.com/troyharvey/ironmark/blob/main/examples/p0420-report.html). |

Try the analyzer on it:

```bash
ironmark analyze examples/drive-p0420.csv
```

## Columns

The CSV uses the stable keys from `ironmark.pids`:

| Key | Meaning |
|---|---|
| `t_s` | seconds since logging started |
| `speed_kmh`, `rpm`, `coolant_c`, `load_pct` | engine conditions |
| `stft_b1_pct`, `ltft_b1_pct`, `stft_b2_pct`, `ltft_b2_pct` | short- and long-term fuel trims per bank |
| `lambda_b1s1`, `lambda_b2s1` | front (upstream) wideband O₂ sensors, as λ |
| `o2_b1s2_v`, `o2_b2s2_v` | rear (downstream) narrowband O₂ sensors, in volts |
| `cat_temp_b1s1_c`, `cat_temp_b2s1_c` | catalyst temperature (modelled by the ECU) |
| `module_v` | control module voltage (charging system) |

Empty cells mean the ECU didn't answer that read.
