# G31 — AI-Based Pedestrian-Safety Traffic Signal (software simulation)

A Python simulation of one crosswalk (10 m) with vehicles approaching from one
direction. A Random Forest model predicts how much longer the current pedestrian
needs to finish crossing, and the signal gives them enough protection time.
Physical LED traffic lights on an Arduino follow the simulated signal over USB.

Scope follows the simplified plan: virtual intersection only, focus on pedestrian
safety, no cameras/IR sensors, no real pedestrians or vehicles, ML only for
pedestrian crossing time.

## Quick start

```bash
pip install -r requirements.txt

python -m g31sim.model         # 1) generate 1,000 crossings + train the Random Forest  (~1 min)
python -m g31sim.experiments   # 2) fixed vs rule-based vs AI, by type, robustness     (~30 s)
python -m g31sim.sensitivity   # 3) does the conclusion depend on unbacked assumptions? (~3 min)
python -m g31sim.validate_sind --data path/to/SinD/Data   # 4) compare with real trajectories
python -m g31sim.demo          # 5) live animated intersection (window opens)
```

For step 4, get the SinD sample data first. Its CSVs are stored with Git LFS,
so a plain "Download ZIP" only contains pointer files:

```bash
git clone https://github.com/SOTIF-AVLab/SinD.git
cd SinD
git lfs install
git lfs pull --include="Data/**/Ped_*.csv,Data/**/*Traffic*.csv,Data/**/recording_metas.csv"
```

On Windows, use `py` instead of `python3`/`python` if needed. Everything is
written to `outputs/`. The included `rf_model.joblib` was saved with
scikit-learn 1.9. If loading it fails on your version, re-run step 1 (seeds are
fixed, so you get the same model and the same numbers).

### Demo options

```bash
python -m g31sim.demo --controller rule          # or: ai (default), fixed
python -m g31sim.demo --traffic high             # low | high | alternate (default)
python -m g31sim.demo --speed 3                  # run 3x faster than real time
python -m g31sim.demo --arduino COM3             # also drive the LED traffic light
python -m g31sim.demo --headless --arduino COM3  # LEDs only, no window
python -m g31sim.demo --save clip.mp4 --duration 120 --speed 2   # record a video
```

In the window: orange dot = pedestrian (turns red while stopped), blue boxes =
waiting vehicles, signal heads beside the road. The chart on the right shows the
AI's prediction every second, the protection time left, and the true remaining
time (which the controller never sees).

## How it works

| Step | File | What it does |
|---|---|---|
| Pedestrians | `g31sim/pedestrians.py` | 4 types (adult 50 %, elderly 20 %, child 15 %, limited mobility 15 %). Speeds calibrated to published field data (see *Data justification*); acceleration/deceleration, irregular speed changes, 25 % of children run, temporary stops. |
| Features | `g31sim/features.py` | Every 0.1 s: current speed, remaining distance, mean speed over 3 s and since first observed, 1 s acceleration, 3 s speed variability and minimum, number and total duration of stops, time since last stop, stopped flag, elapsed time, plus distance ÷ speed estimates. Label = actual remaining crossing time. **The pedestrian type is never a model input** (no cameras). |
| Model | `g31sim/model.py` | 1,000 sessions split by session 70 / 15 / 15 (train / validation / test). Random Forest hyper-parameters chosen on validation, final accuracy on test. |
| Vehicles | `g31sim/traffic.py` | Poisson arrivals: Low = 1 per 20 s, High = 1 per 5 s. High experiments start with ≥ 20 waiting. Condition is decided from the queue when the pedestrian starts and kept until they finish. No ML for vehicles. |
| Control | `g31sim/control.py` | Fixed 20 s / Rule-based / AI. Adaptive systems: protection = prediction + 5 s (High) or + 10 s (Low); re-predict every 1 s; extend if the time left is less than the new prediction (to now + prediction + margin); never shorten. Safety override keeps vehicles red until the pedestrian is off the crosswalk. |
| Signal | `g31sim/signal_fsm.py` | Vehicle green → yellow 3 s → all-red 1 s → WALK → all-red 1 s → vehicle green. Vehicle green and pedestrian green are never on together. |
| Experiments | `g31sim/experiments.py` | Same trajectories and arrival schedules for all three systems. |
| Sensitivity | `g31sim/sensitivity.py` | Re-generates data under alternative assumptions, retrains, re-tests. |
| Hardware | `g31sim/hardware.py`, `arduino/` | USB serial link + Arduino firmware. |

## Data justification

The training data is synthetic. We do not claim it reproduces real pedestrians
exactly. Instead, every generator parameter carries an evidence level. The
parameters without evidence are tested for how much the conclusion depends on
them. Sources are also noted next to each value in `g31sim/config.py`.

| Parameter | Value used | Evidence | Level |
|---|---|---|---|
| Adult speed | mean 1.29, sd 0.28 m/s | Korean field survey (4,429 pedestrians): ≤64 y mean 1.29, 15th pct 1.00 m/s | A |
| Elderly speed | mean 1.13, sd 0.27 m/s | same survey, ≥65 y: mean 1.13, 15th pct 0.85 m/s | A |
| Limited-mobility speed | mean 0.72, sd 0.11 m/s | Korean survey: cane/wheelchair users 15th pct 0.73 m/s; FHWA: cane 0.80, walker 0.63 m/s | A/B |
| Child speed | mean 1.05, sd 0.22 m/s | Korean study ≈1.08 m/s (age estimated visually); pre-schoolers 0.88 ± 0.20 m/s | B |
| Children who run | 25 % | US observation: 66.7 % walked rather than ran/hopped; Kampala: 17.2 % ran | B |
| Sudden speed changes | assumed size/rate | documented at signalized crosswalks (Alhajyaseen & Iryo-Asano 2017) | B |
| Stops inside the crosswalk | assumed per-type rates | no published rate found; **checked against 51 real crossings (SinD), see below**: consistent for adults/elderly, children and limited mobility not checkable | C → B |
| "Past stops predict future stops" | assumed | none | **C** |
| Type shares 50/20/15/15 | scenario | site-specific | C (scenario) |
| 3 s observed approach | design assumption | — | assumption |

A = measured in published field studies, B = indirect or mixed evidence,
C = assumption. Truncating the normal distributions raises the generated means
by about 0.03 m/s (for example, the adult mean becomes 1.32 m/s instead of 1.29).

The fixed-time baseline also has a basis. Korean signal guidance uses 1.0 m/s
(0.7 m/s in child/elderly protection zones) plus a 4–7 s start-up time. For 10 m
that gives 14–17 s on ordinary roads and about 18–21 s in protection zones, so
20 s is roughly the protection-zone level.

Methodological precedent: building pedestrian speed profiles from an empirical
probabilistic model and simulating them by Monte Carlo is the approach of
Alhajyaseen & Iryo-Asano (2017). They report it reproduces real crossing-time
distributions better than a constant-speed model.

### Validation against real trajectories (SinD)

SinD is a drone dataset of signalized intersections in China, with pedestrian
positions every 0.1 s. Its public sample has one recording per city (8–22 min
each). We used the three cities whose map marks the crosswalks: Tianjin,
Chongqing and Xi'an. The Changchun map has no crosswalk markings.

`g31sim/validate_sind.py` does the following:

* It builds each crosswalk from the two zebra edge lines in the map.
* It keeps only **complete crossings**: 51 crossings by 49 pedestrians.
* It compares the central 80 % of each real crossing with the central 80 % of
  simulated crossings.
* Stops are counted with the same rule as the simulation: below 0.1 m/s for at
  least 0.5 s.

Results are in `validation_sind_summary.csv` and `fig7`:

| | SinD real (n = 51) | Simulation: adult | Simulation: adult + elderly | Simulation: all types |
|---|---|---|---|---|
| Crossing speed, median | 1.35 m/s (95 % CI 1.18–1.45) | 1.27 | 1.19 | 1.10 |
| Crossing speed, 15th / 85th pct | 1.08 / 1.60 | 1.00 / 1.58 | 0.90 / 1.54 | 0.69 / 1.46 |
| Crossings with ≥ 1 stop | 5.9 % (3 of 51; 95 % CI 2.0–15.9 %) | 3.8 % | 6.8 % | 12.5 % |
| Mean stop duration | 2.8 s | 1.5 s | 2.4 s | 2.9 s |
| Speed variability while walking (median CV) | 0.048 | 0.044 | 0.046 | 0.056 |

What this supports, and what it does not:

* **For adult and elderly pedestrians, the simulation is consistent with real
  crossings.** Stop frequency, stop duration and speed variability all fall
  inside the real data's uncertainty, so our stop assumption is not exaggerated
  for the general population.
* **Real pedestrians crossed somewhat faster** than the simulated adults. This
  matches the finding that pedestrians walk faster when crossing than when
  walking normally. It means the simulation errs on the slow, conservative side.
* **The simulated "all types" mix stops about twice as often as the real
  sample.** That is expected if the real sample has few children or people with
  limited mobility, but the data has no age labels, so we cannot check it.
  **The parameters for children and limited mobility remain unvalidated.**
* **The sample is small:** 51 crossings, only 3 of them with stops. Its
  confidence intervals are wide.
* **Conditions differ from our scenario.** Real crossings were not filtered by
  signal phase, and there could be turning vehicles. Our scenario holds all
  vehicles.
* **Next step:** the full SinD dataset (about 7 hours; free on request with an
  academic email) would give enough crossings to calibrate the stop model
  directly.

## Results (from the included run)

### Main comparison

The main comparison uses 1,000 new crossings the model never saw, each run under
both traffic conditions (`results_main_summary.csv`, `fig1`, `fig2`).

| Traffic | System | Initial insufficient protection | Unnecessary red after crossing | Extensions / crossing | Safety overrides |
|---|---|---|---|---|---|
| Low | Fixed 20 s | 5.2 % | 9.6 s | 0 | 5.2 % |
| Low | Rule-based | 2.8 % | 10.2 s | 0.10 | 0 % |
| Low | **AI** | **2.1 %** | 10.8 s | 0.06 | 0 % |
| High | Fixed 20 s | 5.2 % | 9.6 s | 0 | 5.2 % |
| High | Rule-based | 5.4 % | 5.5 s | 0.23 | 0 % |
| High | **AI** | **4.0 %** | 6.2 s | 0.16 | 0 % |

### By pedestrian type

Initial insufficient protection by pedestrian type (`results_main_by_type.csv`, `fig5`):

| High traffic | Adult | Child | Elderly | Limited mobility |
|---|---|---|---|---|
| Fixed 20 s | 0 % | 3.5 % | 3.8 % | **22.7 %** |
| Rule-based | 0 % | 5.8 % | 6.5 % | 18.6 % |
| AI | 0 % | 4.7 % | 4.3 % | 14.0 % |

The overall average hides where the risk is. For pedestrians with limited
mobility, every system leaves 10–23 % of crossings short at the start. Extensions
and the safety override then protect them.

### Model accuracy

Accuracy on the test split, every 1 s update (`model_metrics.json`):

| | Mean abs. error | RMSE | Mean bias | Predictions too short |
|---|---|---|---|---|
| Rule-based | 1.70 s | 4.65 s | −1.18 s | 71 % |
| AI | 1.69 s | 4.47 s | −0.43 s | 30 % |

The two methods have the same average error. The AI is safer because it is much
less biased toward short predictions. Distance ÷ speed assumes the pedestrian
keeps walking, so it nearly always underestimates when stops happen.

### Assumption sensitivity

`results_sensitivity_summary.csv` and `fig6` show initial insufficient protection
under each alternative assumption. In each variant the model was retrained on that
variant's data and tested on 1,000 new sessions from it.

| Variant | Low: rule → AI | High: rule → AI | High: AI trained on base assumption |
|---|---|---|---|
| base | 2.0 → 1.5 % | 6.6 → 4.0 % | — |
| **memoryless stops** (no history pattern, same stop count) | 1.5 → 0.5 % | 7.5 → 3.6 % | 4.3 % |
| stops ×0.5 | 0.5 → 0.5 % | 2.6 → 1.4 % | 0.9 % |
| stops ×2 | 8.3 → 5.3 % | 13.6 → 8.8 % | 11.0 % |
| no stops | 0 → 0 % | 0 → 0 % | 0 % |

What this shows:

* **The AI's advantage does not come from the "past stops predict future stops"
  pattern we wrote into the generator.** With that pattern removed, the AI still
  roughly halves the rule-based rate. The advantage comes from the AI learning
  how much extra time pedestrians *typically* need beyond distance ÷ speed.
* **How often pedestrians stop matters a lot.** It changes every system's numbers
  several-fold, which is why stop data is the most valuable thing to validate.
  If pedestrians never stop, all adaptive systems are perfect and the AI adds
  nothing.
* **If our stop assumption is wrong**, the AI trained on base data (grey bars)
  is still better than rule-based in every variant, but worse than an AI trained
  on the right data when real stops are more frequent.

### Equal-buffer check

Is the AI just "adding a bit of time"? We added a constant buffer to the
rule-based prediction (`results_equal_buffer.csv`). At about the same unnecessary
red time (6.2 s in High traffic), rule + 0.7 s gives 4.9 % insufficient (17.4 %
for limited mobility), against the AI's 4.0 % (14.0 %). So the AI gives its extra
time to the pedestrians who need it, rather than adding it uniformly.

### Robustness

`results_robustness_summary.csv` and `fig3`:

* **Forced unexpected stops / doubled irregularity:** all systems get much
  worse. The AI stays best (High traffic: 51 % vs rule 68 %).
* **Speeds below the training range (0.30–0.44 m/s):** the AI is **much worse
  than rule-based** (High: 88 % vs 42 %). A Random Forest cannot extrapolate
  beyond the speeds it was trained on. This is a real limitation: in a deployed
  system, unusually slow pedestrians need a rule-based fallback.
* **Measurement noise** (0.05–0.20 m/s) barely changes the ranking.
* **Safety margin 3 / 5 / 10 s:** the AI is below rule-based at every margin.
* With 1 s re-prediction and extensions, adaptive systems never needed the
  safety override. The fixed 20 s signal needed it in 5.2 % of crossings.

All results hold only inside this simulation.

## Hardware (Arduino)

Parts (replaces the Raspberry Pi list; the model runs on the laptop):

| Part | Qty |
|---|---|
| Arduino Uno R3 (or compatible) | 1 |
| USB A-to-B cable (powers the Uno + carries data) | 1 |
| Red LED (vehicle red, pedestrian red) | 2 |
| Green LED (vehicle green, pedestrian green) | 2 |
| Yellow LED (vehicle yellow) | 1 |
| 330 Ω resistor | 5 |
| Breadboard | 1 |
| Male-to-male jumper wires | ~10 |

Wiring: each LED goes from the pin through a 330 Ω resistor to the LED's long
leg (anode). The short leg goes to GND.

| Arduino pin | LED |
|---|---|
| 8 | vehicle red |
| 9 | vehicle yellow |
| 10 | vehicle green |
| 11 | pedestrian red |
| 12 | pedestrian green |

Steps:

1. Open `arduino/g31_traffic_light/g31_traffic_light.ino` in the Arduino IDE and upload it to the Uno.
2. Close the IDE's Serial Monitor (only one program can use the port).
3. `pip install pyserial`, then test the wiring: `python -m g31sim.hardware --port COM3 --test`
   (macOS: `/dev/cu.usbmodem…`, Linux: `/dev/ttyACM0`).
4. Run the simulation with the LEDs: `python -m g31sim.demo --arduino COM3`.

The computer sends one letter per state (`G`, `Y`, `R`, `W`) and repeats it every
0.5 s. The firmware enforces its own safety rules: the interlock, WALK only after
all-red, and vehicle green only after all-red. If it hears nothing for 2 s (cable
pulled, program crashed), it switches to flashing vehicle red with pedestrian red.
The sketch has not yet been compiled or tested on a board.

## Files in `outputs/`

* `rf_model.joblib` – trained model
* `pedestrian_dataset.csv.gz` – all 0.1 s samples with features, label and split
* `model_metrics.json` – validation and test accuracy, feature importance
* `results_main_summary.csv`, `results_main_by_type.csv`, `results_main_per_session.csv`
* `results_robustness_summary.csv` / `results_robustness_per_session.csv`
* `results_sensitivity_summary.csv` / `results_sensitivity_per_session.csv`, `sensitivity_memoryless_calibration.json`
* `results_equal_buffer.csv`
* `validation_sind_summary.csv`, `validation_sind_crossings.csv` – real-data comparison
* `fig1_primary_metric.png` … `fig7_validation_sind.png`
* `demo_ai_2x.mp4` – recorded clip of the live simulation (AI control, 2× speed)

## Reproducing

All random seeds are fixed, so re-running gives the same numbers.
`python -m g31sim.model --quick` and `python -m g31sim.experiments --quick` run
small versions of each step for fast checks.

## References

* KoreaScience CFKO201904533864584 / JAKO202025551105671 — age-specific crosswalk walking speeds in Korea (4,429 pedestrians).
* Knoblauch, Pietrucha & Nitzburg (1996), Field studies of pedestrian walking speed and start-up time, TRR 1538.
* FHWA, Pedestrian & bicycle safety course, Lesson 8 — walking speeds by mobility aid.
* Alhajyaseen & Iryo-Asano (2017), Studying critical pedestrian behavioral changes for the safety assessment at signalized crosswalks, Safety Science.
* Effect of age on children's pedestrian behaviour (2018), Transportation Research Part F 58, 556–565.
* Osuret et al. (2024), Child pedestrian crossing behaviour in school zones, Kampala, Injury Prevention 30, 216–223.
* Pre-schoolers' walking speed and reaction time at crosswalks (0.88 ± 0.2 m/s).
* FHWA-HRT-13-098, pedestrian crossing behaviour and evasive actions.
* Korean National Police Agency, traffic signal operation manual (1.0 / 0.7 m/s walking speeds).
* SinD: Xu et al. (2022), SIND: A drone dataset at signalized intersection in China, IEEE ITSC 2022. https://github.com/SOTIF-AVLab/SinD
* Arango & Montufar (2008) / TRR 2002-12 — crossing walking speed is higher than normal walking speed.
