# SafeFlow AI | Group 31

ACDT 2026 · Project 2 · Standard Track

SafeFlow AI compares three ways to allocate pedestrian crossing time at a simulated 10 m crosswalk. A single dashboard shows how a fixed timer, a speed-based rule and a trained Random Forest respond to the same movement. The program runs locally on a computer. All pedestrians and vehicle arrivals are simulated.

## Run the dashboard

Use Python 3.11 or 3.12. On Windows, extract the entire project and double-click **START_WINDOWS.bat**. The first launch installs dependencies. Keep the terminal open while using the dashboard.

For manual setup, open a terminal in the folder containing this README.

```bash
python -m venv .venv
# Windows PowerShell
.venv\Scripts\Activate.ps1
# macOS or Linux users should use this activation command instead
# source .venv/bin/activate
python -m pip install -r requirements.txt
python run.py
```

Open http://127.0.0.1:8765 if the browser does not open automatically. The page needs the Python server. Use one browser tab per server. Press Ctrl+C in the terminal to stop it. The included model is ready to use.

## Try the V2 scenarios

The dashboard uses Korean labels. Choose automatic movement (자동 애니메이션), select a scenario and press Start (시작). Reset (초기화) between trials.

| Scenario | Settings | What to check |
| --- | --- | --- |
| Reverse movement | 뒤로 이동, 1 pedestrian, 2 m | P1 moves back near 4 m. Watch signed speed become negative and remaining distance increase. |
| Long stop | 장시간 정지, 1 pedestrian, 120 s | P1 stops near 5 m. The fixed timer expires while vehicles remain red. Pause freezes the clock, so leave it running. |
| Group crossing | 4 pedestrians, 양방향, 유형 혼합, 뒤로 이동 + 장시간 정지 | P1 receives both events. The other pedestrians continue. Check that vehicle green waits for the last exit and clearance. |

In manual mode, drag each pedestrian to the curb or select 모두 연석으로. Once WALK begins, drag each person forward or backward. Returning to the starting curb after entering counts as an exit. Download the individual CSV after everyone has exited. Up to 10 people can enter simultaneously.

## How the controller works

1. Observe each pedestrian every 0.1 s. A 3 s approach provides initial speed history.
2. Once per second, estimate remaining time per person. The rule uses distance divided by speed and a separate stopped-person rule. The forest uses 15 movement features. The group estimate is the largest prediction among unfinished pedestrians.
3. Fixed-time control allocates 20 s. Adaptive controllers add 10 s for low traffic or 5 s for high traffic. The initial queue determines traffic class, with 20 or more vehicles classified as high. When a new prediction exceeds the time left, the deadline extends by the amount needed to cover the prediction and margin. It never moves earlier.
4. All three controllers hold vehicle red while anyone remains. Vehicle green requires an empty crossing, an expired deadline and a 1 s all-red interval. The selected controller drives the on-screen signal.

## Model and data

| Path | Purpose |
| --- | --- |
| [outputs/rf_model.joblib](outputs/rf_model.joblib) | Fitted scikit-learn 1.8.0 RandomForestRegressor, 150 trees, depth limit 12, minimum 20 samples per leaf |
| [g31sim/features.py](g31sim/features.py) | Ordered input columns in FEATURES and movement history calculations |
| [g31sim/model.py](g31sim/model.py) | Data generation, session split, validation, refitting and export |
| [outputs/pedestrian_dataset.csv.gz](outputs/pedestrian_dataset.csv.gz) | 105,780 synthetic observations from 1,000 sessions |
| [g31sim/group_live.py](g31sim/group_live.py) | V2 interactive simulation, group timing, occupancy and trace export |
| [g31sim/control.py](g31sim/control.py) | Three controllers and protection timers |
| [g31sim/config.py](g31sim/config.py) | Walking speed assumptions, source notes, traffic and timing parameters |
| [g31sim/experiments.py](g31sim/experiments.py) | Single-pedestrian comparison and robustness experiments |

The target is seconds until crossing completion. The session split is 700 training, 150 validation and 150 test. After tuning, the final model was refit on training and validation sessions. The held-out test set contains 1,804 one-second decision points. The forest achieved MAE 1.688 s and RMSE 4.474 s. See [model metrics](outputs/model_metrics.json).

To run one prediction from the project root, use the installed environment and the trusted model included here.

```python
import pandas as pd
from g31sim.features import FEATURES
from g31sim.model import OUT, load_model

data = pd.read_csv(OUT / "pedestrian_dataset.csv.gz")
sample = data.loc[data["split"] == "test", FEATURES].iloc[:1]
print(f"Predicted remaining time: {load_model().predict(sample.to_numpy())[0]:.2f} s")
```

## Results from the single-pedestrian benchmark

The benchmark replays 1,000 fresh trajectories under two traffic conditions and three controllers, giving 6,000 paired records. Initial shortage means the original allocation was shorter than the actual crossing, before extensions or occupancy protection.

| Traffic | Controller | Initial shortage | Mean excess red after exit | Mean extensions |
| --- | --- | ---: | ---: | ---: |
| Low | Fixed | 5.2% | 9.58 s | 0.000 |
| Low | Rule | 2.8% | 10.18 s | 0.101 |
| Low | AI | 2.1% | 10.80 s | 0.060 |
| High | Fixed | 5.2% | 9.58 s | 0.000 |
| High | Rule | 5.4% | 5.54 s | 0.231 |
| High | AI | 4.0% | 6.17 s | 0.163 |

Compared with the rule, AI reduced initial shortage by 0.7 percentage points in low traffic and 1.4 points in high traffic. It also added about 0.6 s of excess red per crossing in both conditions. [Summary](outputs/results_main_summary.csv) · [Session records](outputs/results_main_per_session.csv) · [Exploratory paired bootstrap](outputs/paired_bootstrap_exploratory.csv)

## Verify or reproduce

Run the two test scripts from the project root. They exercise automatic and manual movement, occupied crossings, nondecreasing deadlines, return to origin, prolonged stops and groups of up to 10 people.

```bash
python test_live.py
python test_group_live.py
```

To rebuild the model and rerun the benchmark, stop the server and run these commands in a separate copy. They overwrite the corresponding artifacts in outputs/. The archived exploratory bootstrap is a separate analysis. Optional SinD validation requires an external dataset as described in g31sim/validate_sind.py.

```bash
python -m g31sim.model
python -m g31sim.experiments
```

## Scope and limitations

- The delivered controller uses a point prediction plus fixed traffic-dependent margins. P90 regression and coverage remain proposed extensions.
- The published comparison covers single-person synthetic sessions. V2 applies the same model individually to a group. Reverse speed is clipped to zero for inference. Reverse motion and prolonged stops test control behavior, and prediction accuracy for these cases remains unverified.
- The original generator uses the positive target-minus-current speed gap in its stop hazard. This can increase stop probability during acceleration. Changing that assumption requires retraining and reevaluation.
- Simulated positions provide occupancy directly. The prototype assumes simultaneous entry and omits crowd interactions. These results describe the simulation only.
