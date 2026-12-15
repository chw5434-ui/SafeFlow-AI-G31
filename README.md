# SafeFlow AI | Group 31

ACDT 2026 · Project 2 · Standard Track · release `v1.0-final`

SafeFlow AI predicts how many seconds a pedestrian still needs to finish crossing and holds vehicle
red until they are across. A Random Forest re-predicts the remaining time every second from 15
movement features; a separate occupancy check and the Arduino firmware keep vehicles red whatever the
model says. On 1,000 held-out simulated crossings it gave too little initial protection less often
than a fixed 20 s timer and a distance ÷ speed rule (table below; all differences p < 0.05).

**Decision rule.** When a pedestrian is on the crosswalk and the protection time left is shorter than
the model's newest estimate of their remaining crossing time, the system extends WALK to
*now + estimate + margin* (5 s in high traffic, 10 s in low traffic) and keeps vehicles red, so that
slow or stopping pedestrians finish crossing. If the controller stops sending for 2 s, the signal
falls back to pedestrian red with flashing vehicle red.

All pedestrians and vehicles are simulated. The physical output is a five-LED signal head on an
Arduino Uno, driven over USB by the laptop that runs the model.

## Repository map

| Path | What it is |
|---|---|
| `run.py` | Entry point: local web dashboard, live simulation, Arduino link (`--arduino COM3`) |
| `dashboard.html` | Browser UI (Korean labels) |
| `g31sim/` | Simulation, features, model, controllers, experiments (`group_live.py` is the live V2 loop) |
| `g31sim/hardware.py` | USB serial link to the Arduino, heartbeat, wiring test |
| `arduino/g31_traffic_light/` | Device code: LED states, interlock, all-red rule, 2 s fail-safe |
| `outputs/rf_model.joblib` | Exported model: scikit-learn 1.8.0 RandomForestRegressor, 150 trees, depth 12, min leaf 20 |
| `outputs/` | Dataset, metrics, experiment results, figures `fig1`–`fig8`, `stats/` |
| `analysis/` | Hypothesis tests and bootstrap (`stats_report.py`), validation table (`validation_grid.py`) |
| `measurement/` | Loop logger, latency / reliability analysis, fail-safe and failure-case logs |
| `docs/` | Data Sheet, labelling protocol, source verification, hardware (parts list, wiring diagram) |
| `CHANGELOG.md` | Every change made after the 9 Dec 2026 presentation |

## Run it

Python 3.11, 3.12 or 3.13 (newer versions have no prebuilt wheels for the pinned pandas / scikit-learn and fail to install; failure log F15). On Windows, extract the whole folder and double-click `START_WINDOWS.bat`.
Otherwise:

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python run.py                      # dashboard only, signals printed in the terminal
python run.py --arduino COM3       # with the LED signal head (see docs/HARDWARE.md)
```

Open http://127.0.0.1:8765 if the browser does not open by itself. Keep one dashboard tab per server.
Ctrl+C stops the server.

Hardware: wire five LEDs to D8–D12 through 330 Ω resistors ([wiring diagram](docs/wiring_diagram.png),
[parts list](docs/HARDWARE.md)), upload the sketch, then check the wiring with
`python -m g31sim.hardware --port COM3 --test`.

## How it decides

1. Every 0.1 s, update 15 movement features per pedestrian from what has been observed so far
   (current and average speeds, stops, distance left, distance ÷ speed estimates). Pedestrian type is
   never an input.
2. Every 1 s, predict each pedestrian's remaining time; the group estimate is the largest.
3. At WALK start: protection = estimate + margin. Traffic class comes from the waiting queue
   (20 or more vehicles = high) and stays fixed until the crossing ends.
4. Every 1 s after that: if protection left < new estimate, extend to now + estimate + margin. Never shorten.
5. Vehicle green needs an empty crosswalk, an expired deadline and 1 s all-red. This occupancy check
   does not use the model. If protection expires with someone still on the crosswalk, the safety
   override keeps vehicles red.
6. Shadow baselines: the fixed 20 s timer and the rule see the same inputs every cycle and run their own
   timers. Only the AI drives the LEDs; the others are logged (`rule_pred_s` in `measurement/` loop logs,
   per-trial results in the dashboard and `trials.csv`).

## Results (simulation)

1,000 evaluation sessions never used for training or tuning, each run under both traffic conditions
with all three controllers on the same trajectories (6,000 records). Primary metric: initial
insufficient protection = first allocation shorter than the actual crossing.

| Traffic | Controller | Initial shortage | Excess red after exit | Extensions / crossing |
|---|---|---:|---:|---:|
| Low | Fixed 20 s | 5.2% | 9.58 s | 0.000 |
| Low | Rule | 2.8% | 10.18 s | 0.101 |
| Low | **AI** | **2.1%** | 10.80 s | 0.060 |
| High | Fixed 20 s | 5.2% | 9.58 s | 0.000 |
| High | Rule | 5.4% | 5.54 s | 0.231 |
| High | **AI** | **4.0%** | 6.17 s | 0.163 |

Paired comparison, AI vs baseline (`outputs/stats/hypothesis_tests.csv`, `fig8_effect_ci.png`):

| Comparison | Reduction | 95% CI (bootstrap, 2,000) | AI better / worse sessions | Exact McNemar p |
|---|---:|---|---:|---:|
| Low · vs Fixed | 3.1 pp | [2.1, 4.2] | 31 / 0 | 9.3 × 10⁻¹⁰ |
| Low · vs Rule | 0.7 pp | [0.2, 1.2] | 7 / 0 | 0.016 |
| High · vs Fixed | 1.2 pp | [0.2, 2.2] | 20 / 8 | 0.036 |
| High · vs Rule | 1.4 pp | [0.7, 2.2] | 14 / 0 | 0.00012 |

Prediction accuracy on the 150 test sessions (1,804 one-second decisions): AI MAE 1.69 s, rule 1.70 s.
The AI is less biased toward short estimates (mean error −0.43 s vs −1.18 s; too short 30% vs 71%),
which is why it protects better at the same average error.

## Reproduce

```bash
python test_live.py && python test_group_live.py   # behaviour tests
python analysis/stats_report.py                    # tests, CIs, targets, fig8 (reads outputs/ only)
python analysis/validation_grid.py                 # validation MAE of every candidate model
python -m g31sim.model                             # rebuild data + model (seeded, same result)
python -m g31sim.experiments                       # 6,000-record benchmark and robustness
python -m g31sim.sensitivity                       # assumption sensitivity, equal-buffer check
python -m g31sim.validate_sind --data <SinD Data folder>   # optional real-trajectory check
```

Run the rebuild commands in a copy: they overwrite files in `outputs/`.

## Scope and limitations

- Not implemented, although proposed in the slides: a P90 quantile model (the controller uses a point
  estimate plus a fixed margin) and data collected at a mock intersection. Both are future work.
- Synthetic data. Adult and elderly speeds come from field studies; stop rates are an assumption and
  change every system's numbers several-fold (`results_sensitivity_summary.csv`).
- Pedestrians slower than 0.45 m/s are outside the training range; there the AI is worse than the rule.
- Reverse movement and long stops (V2) are handled by the occupancy check; prediction accuracy for
  them is not validated.
- Known generator issue (failure log F08): the stop hazard rises when a pedestrian accelerates.
  Kept as presented so the reported numbers reproduce.
- Inference runs on the laptop. The Uno is powered by the same USB cable, so unplugging it turns the
  LEDs off instead of showing the fail-safe.

Educational prototype. Not for use on real roads.
