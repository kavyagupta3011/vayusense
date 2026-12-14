# VayuSense: experiment results

All results come from `ml/experiments.py`, which runs offline on the downloaded 2022 data
(12 PurpleAir sensors, 3 CPCB stations) with the same trust gate code and thresholds
(`config/thresholds.json`) as the pipeline. Each section says which command produced it.
The raw numbers are in `docs/results/*.json`.

## 1. Trust gate against the real fault labels (FR-E1)

Command: `python ml/experiments.py accuracy` → `docs/results/gate_accuracy.json`

The gate was run over the whole of 2022. For every sensor and 6-hour window, its result is
compared with the fault labels made by `data_tools/label_faults.py`. A window counts as faulty
when at least one of its hours has a fault label.

- Windows compared: **16,107** (12 sensors)
- Windows with a labelled fault: **708** (4.4%)

| Gate decision | Precision | Recall | F1 |
|---------------|----------:|-------:|---:|
| Any check failed in the window | 0.518 | 0.799 | **0.629** |
| Sensor not trusted in the window (3 failures in a row) | 0.538 | 0.658 | 0.592 |
| Range check only | 1.000 | 0.007 | 0.014 |
| Channel check only | 1.000 | 0.770 | 0.870 |
| Time check only | 0.556 | 0.007 | 0.014 |
| Neighbour check only | 0.420 | 0.534 | 0.470 |

Share of the labelled windows that the gate flagged, by label rule:

| Label rule | Windows | Flagged by the gate |
|------------|--------:|--------------------:|
| Impossible value | 5 | 100% |
| Channels disagree | 545 | 100% |
| Stuck value | 0 | – |
| Far from the station | 178 | 20.2% |

What this shows:

- **Every impossible value and every channel disagreement is caught.** The range and channel
  checks use the same rules as the labels (FR-D6 a), so their precision is 1.0 by design.
  These are the faults that most often break a low-cost sensor.
- **No stuck-value faults happened in 2022**, so the time check has almost nothing to catch.
- **The "far from the station" faults are the hard part.** The label rule compares each sensor
  with its station over the whole year. The neighbour check compares it with its area peers and
  the station over the last week only, so it adapts to slow drift and flags 20% of these windows.
- **Most "false alarms" come from the neighbour check** (523 windows). These are windows where a
  sensor disagreed with its peers, which the station-only label rule does not look at. The labels
  are rule-based, not ground truth, so part of these may be real problems the labels miss.
- Per sensor, the gate does best where faults are frequent and clear
  (35653: F1 0.98, 48743: 0.89, 42347: 0.82) and worst on sensors with only a handful of
  labelled windows (for example 42325 with 21, 32289 with 9).

## 2. Forecast error with and without the gate (FR-E2)

Added in #128.

## 3. Spoofing 1, 2, 3, 4 and 6 sensors (FR-E3, NFR-P4, NFR-SE3)

Added in #129.
