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

Command: `python ml/experiments.py mae` → `docs/results/mae_by_area.json`

The model is trained exactly as `ml/train.py` does, once on all 12 sensors ("no gate") and once
only on the sensors the gate still trusts at the end ("gate"). The gate runs on the readings from
1 July on, like the pipeline, which streams from that date. Both are scored on the same last
30 days (1 to 30 December 2022), which neither model has seen.

The attack lowers both channels of 3 sensors by 40% (×0.6, as `sensors/replay.py` does): 48743
(north), 32289 (west) and 48855 (south_central), one trusted sensor in each of three areas.
It is run twice: a long attack from 1 October, and a recent one from 24 November.

MAE in µg/m³ (lower is better):

| Run | All areas | central | north | south_central | west |
|-----|----------:|--------:|------:|--------------:|-----:|
| Persistence baseline (tomorrow = today at the station) | 15.36 | 19.95 | 19.95 | 6.97 | 15.17 |
| No attack, no gate | 15.65 | 20.08 | 18.68 | 7.89 | 16.18 |
| No attack, gate | **15.49** | 20.50 | 18.85 | 7.47 | 15.43 |
| 3 spoofed from 1 Oct, no gate | 15.76 | 19.31 | 19.16 | 8.21 | 16.61 |
| 3 spoofed from 1 Oct, gate | **15.47** | 19.98 | 18.66 | 7.81 | 15.67 |
| 3 spoofed from 24 Nov, no gate | 16.36 | 20.35 | 20.41 | 7.94 | 17.03 |
| 3 spoofed from 24 Nov, gate | **14.95** | 19.51 | 19.10 | 7.35 | 14.14 |

Sensors not trusted at the end of each run:

| Run | Not trusted | Spoofed sensors left out |
|-----|-------------|--------------------------|
| No attack | 35653, 42727, 48955 | – |
| 3 spoofed from 1 Oct | 48743, 35653, 42727 | 1 of 3 (48743) |
| 3 spoofed from 24 Nov | 48743, 32289, 48855, 35653, 42727 | 3 of 3 |

What this shows:

- **Without an attack, the gate does not hurt**: MAE 15.49 with the gate against 15.65 without.
  It leaves out three sensors with real faults (35653's channels disagree from mid-November to the end of the year).
- **A recent attack hurts the forecast without the gate** (16.36, +4.6%), mostly in north and west,
  where a spoofed sensor pulls the area average down. **With the gate, all 3 spoofed sensors are
  left out and the MAE drops to 14.95**, 8.6% better than without the gate.
- **A long attack is only partly caught.** After two months, 2 of the 3 spoofed sensors are trusted
  again: when a not-trusted sensor passes three windows in a row, it is trusted again and the gate
  slowly learns its lowered level as normal. The forecast still stays close (15.47), because the
  model leans most on the station value, but this is a real limit of the neighbour check.
- The spoofed sensors move the MAE by about 0.7 µg/m³ at most. The forecast uses the official station
  value as a feature, and a 40% drop in one of three sensors changes an area average by about 13%.
- In these 30 December days the model is only about as good as the persistence baseline
  (15.5 against 15.4). This is reported as it is; the gate comparison above uses the same model
  and the same days, so it is not affected.

## 3. Spoofing 1, 2, 3, 4 and 6 sensors (FR-E3, NFR-P4, NFR-SE3)

Added in #129.
