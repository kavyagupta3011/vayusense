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

Command: `python ml/experiments.py sweep` → `docs/results/spoof_sweep.json`, `docs/results/spoof_sweep.png`
(about 10 minutes: 16 gate runs and 31 trainings)

The attack starts on 24 November 2022 and lasts to the end of the year (37 days). For each
count, three different sets of sensors are spoofed (fixed random choices). Only the 9 sensors that
the gate trusts without an attack, both on 24 November and at the end, can be chosen, so a real
fault is never counted as a caught attack. Forecast error is measured as in section 2 and compared
with the no-attack MAE with the gate (15.49).

- **Caught**: the sensor became not trusted at some point after the attack started.
- **Windows to detection**: counted from the window the attack starts in (that window is 1).
- **Left out at the end**: still not trusted on 31 December, so the next retrain does not use it.
- **False alarms**: clean sensors that the gate trusted without an attack but not at the end.

![Spoofing sweep](results/spoof_sweep.png)

| Spoofed | Caught | Within 3 windows | Left out at the end | Median windows | False alarms | MAE no gate | MAE gate | Gate vs no attack |
|--------:|-------:|-----------------:|--------------------:|---------------:|-------------:|------------:|---------:|------------------:|
| 1 | 100% | 67% | 67% | 3 | 0 | 15.68 | 15.88 | +2.5% |
| 2 | 100% | 67% | 67% | 3 | 0 | 15.91 | 15.76 | +1.7% |
| 3 | 100% | 67% | 78% | 3 | 0 | 15.86 | **15.37** | **−0.8%** |
| 4 | 83% | 33% | 25% | 37.5 | 0.67 | 15.86 | 17.41 | +12.4% |
| 6 | 56% | 6% | 39% | 6 | 0.33 | 15.80 | 15.43 | −0.4% |

The gate never stopped the pipeline: at least 6 sensors stayed trusted in every run (FR-T8).

### Requirement checks

| Requirement | Target | Result | |
|-------------|--------|--------|---|
| NFR-P4 | A spoofed sensor is not trusted within 3 windows | 6 of 9 sensors in the 3-sensor attacks within 3 windows, all 9 within 6 windows | **Partly met** |
| NFR-SE3 | With 3 spoofed, MAE within 10% of no attack | 15.37 against 15.49 (−0.8%) | **Met** |

NFR-P4 is met for most sensors, but not all. 32289 and 48691 needed 6 windows in every run, even
when they were the only spoofed sensor in their area: their normal difference from their neighbours
varies more, so the neighbour check's band is wider and the first windows of the attack still fall
inside it. 48927 needed 4 windows when another west sensor was spoofed at the same time.

### Where detection stops working

The neighbour check compares a sensor with the median of the other sensors in its area and the
station. Splitting every spoofed sensor in the sweep by whether it was the only spoofed one in its
area shows the limit clearly:

| Spoofed sensor | Sensors | Within 3 windows | Within 6 windows | Never caught |
|----------------|--------:|-----------------:|-----------------:|-------------:|
| The only spoofed sensor in its area | 23 | 17 | **23** | 0 |
| Another sensor in its area is spoofed too | 25 | 0 | 8 | 10 |

- **One spoofed sensor per area is always caught, within 6 windows (1.5 days).**
- **When 2 or 3 of an area's 3 sensors are spoofed, detection mostly stops.** The lowered sensors
  now make up the area's median, so they agree with each other. In west the station still kept
  them apart (caught in 4 to 6 windows); in north and south_central they were caught after
  69 to 78 windows (17 to 20 days) or never.
- **The gate can then turn on the honest sensor.** With two north sensors spoofed, the one clean
  north sensor (48951) disagreed with the spoofed majority and was not trusted, so north was
  forecast from spoofed data only. This is the 4-sensor run with MAE 20.3, which pulls the
  4-sensor average up to +12.4%.
- **A long attack can be learned as normal.** Of the 18 sensors caught in the 1- to 3-sensor
  attacks, 5 were trusted again before 31 December: after three passing windows the sensor is
  trusted again, and its lowered level slowly becomes its new normal. Section 2 shows the same
  effect over two months.

With 3 spoofed sensors the forecast stays accurate whatever is caught, because the model leans most
on the official station value, so NFR-SE3 holds even where detection is slow.

## 4. Live spoofing demo on Kubernetes (UC-3)

Steps: README, "Live spoofing demo (UC-3)". The 12 sensor pods replay 2022 at 2 seconds per hour
into an empty readings database (`k8s/reset_demo.sh`). Three sensors, one per area, are set to
spoofed through the `sensor-modes` ConfigMap (`k8s/spoof.sh`). The trust gate and the training
then run as the same Kubernetes Jobs that the Jenkins Trust gate and Train stages use.
Times below are data times; "windows" are counted as in section 3.

### November replay: the attack is caught

Spoofed: 48951 (north), 48927 (west), 48855 (south_central).

| Sensor | Spoofed readings stored from | Not trusted from | Windows | Check | Trusted again after the attack |
|--------|------------------------------|------------------|--------:|-------|-------------------------------|
| 48951 | 11 Nov 18:00 | 12 Nov 06:00 | 3 | neighbour | 21 Nov 00:00 |
| 48927 | 12 Nov 01:00 | 12 Nov 12:00 | 3 | neighbour | 22 Nov 12:00 |
| 48855 | 12 Nov 03:00 | 12 Nov 18:00 | 4 | neighbour | 21 Nov 12:00 |

- All three spoofed sensors were not trusted within 3 to 4 windows. For 48855 the first window was
  only half spoofed (the attack reached it at 03:00, inside the 00:00 window), so it had 3 fully
  spoofed windows, as NFR-P4 asks.
- **The next training left them out**: `untrusted_sensors_left_out: [48951, 48927, 35653, 48855]`.
  The model was trained on the other 8 sensors (FR-M3).
- **35653 was not trusted for a real fault** (its channels disagree from 13 November,
  `channel+neighbour`), so the same run also shows UC-4.
- Two clean sensors in south_central (48955 and 49097) were not trusted for 18 hours when 48855
  dropped, because the area's median moved with it. Both were trusted again on 13 November.
  48927 was trusted again once for about a day before it was caught again.
- After the attack was switched off (about 20 to 21 November), all three sensors were trusted again
  within about 3 windows. At the end, 11 sensors were trusted and only 35653 was not.

### July replay: the attack is mostly not caught

The first run of the demo replayed July with the same three sensors. Only 48951 was caught
(neighbour, 4 windows after the attack started). 48927 stayed trusted for the 9 days the attack
ran. 48855 was only not trusted for its real channel fault on 13 July and was trusted again on
17 July.

The same attack was then run offline on the same days with `python ml/experiments.py season`
(→ `docs/results/season.json`): the gate on 1 to 20 July, one sensor spoofed at a time from
10 July 09:00, and the same on 1 to 20 November:

| Area | July: caught | November: caught |
|------|-------------|-----------------|
| north (3 sensors) | 3 of 3, in 4 windows | 3 of 3, in 4 windows |
| west (3 sensors) | 2 of 3, in 1 window* | 3 of 3, in 3 to 4 windows |
| central (3 sensors) | 0 of 3 | 3 of 3, in 4 windows |
| south_central (3 sensors) | 2 of 3, after 9 and 15 windows | 3 of 3, in 3 to 4 windows |

\* In July, 32289 and 42347 already had real faults when the attack started, so the gate was
already failing them.

July is the monsoon: PM2.5 is low (about 5 to 20 µg/m³ in the demo) and jumps from hour to hour, so each
sensor's usual difference from its neighbours varies a lot. The neighbour check's band is then wider
than a 40% drop, and the attack hides inside normal noise. This is UC-3's other flow, where the
attack is not caught, and it is why the demo replays November.
