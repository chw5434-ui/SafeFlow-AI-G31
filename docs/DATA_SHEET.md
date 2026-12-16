# Data Sheet: SafeFlow AI pedestrian crossing dataset (G31)

Owner: Park Jihu (data). Version: v1.0-final, 2026-12-14.

## 1. What the dataset is

| Item | Value |
|---|---|
| File | `outputs/pedestrian_dataset.csv.gz` (gzip CSV) |
| Rows | 105,780 observations, one every 0.1 s while a pedestrian is on the 10 m crosswalk |
| Sessions | 1,000 synthetic crossings, one pedestrian each |
| Features | 15 movement features (see `g31sim/features.py`, `FEATURES`) |
| Label | `target_remaining`: seconds until this pedestrian leaves the far curb |
| Other columns | `session_id`, `ped_type` (never a model input), `split` |
| Generator | `g31sim/pedestrians.py`, parameters in `g31sim/config.py`, seed 2026 (`DATA_SEED`); evaluation sessions seed 777 |
| Reproduce | `python -m g31sim.model` regenerates the same rows and the same model |

The data is **synthetic**. No real person was recorded to build it. The generator draws each
pedestrian's speed, speed changes and stops from distributions whose parameters come from
published field studies where such studies exist (evidence level A or B) and from stated
assumptions where they do not (level C). Section 4 lists each parameter and its source.

## 2. Collection conditions

| Condition | Value in the data |
|---|---|
| Crosswalk | one signalized crosswalk, 10 m, vehicles from one direction |
| Observation | rows every 0.1 s from WALK onset until the step before completion; the 3 s approach only initialises the speed features and has no rows |
| Pedestrian mix | adult 50 %, elderly 20 %, child 15 %, limited mobility 15 % (scenario, level C) |
| Behaviour | truncated-normal desired speed, irregular speed changes, 25 % of children run, stops inside the crosswalk (level C) |
| Vehicles | Poisson arrivals: Low = 1 per 20 s, High = 1 per 5 s (High starts with 20 or more waiting) |
| Not represented | weather, night, crowd interaction, turning vehicles, sensor noise (noise tested separately in robustness runs), reverse movement and long stops (V2 live scenarios only, never in training) |

## 3. Split and counts

Split **by session** (70 / 15 / 15), never by row, so no crossing appears in two sets.
The test sessions were used once, for the final model only. Hyperparameters were chosen on the
validation sessions (`analysis/validation_grid.py`).

| Pedestrian type | Train sessions | Val sessions | Test sessions | Train rows | Val rows | Test rows |
|---|---:|---:|---:|---:|---:|---:|
| adult | 359 | 69 | 71 | 29,567 | 5,538 | 5,823 |
| child | 102 | 30 | 25 | 11,725 | 3,442 | 3,028 |
| elderly | 140 | 31 | 24 | 13,841 | 3,101 | 2,638 |
| limited_mobility | 99 | 20 | 30 | 17,348 | 3,807 | 5,922 |
| **total** | **700** | **150** | **150** | **72,481** | **15,888** | **17,411** |

The controller comparison (Section 5 of the report) uses a further **1,000 independent evaluation
sessions** generated with a different seed and never used for training or tuning.

Crossing time per session (s): adult median 8.0 (5.0 to 14.1), elderly 9.2 (6.1 to 21.8),
child 10.7 (6.3 to 26.9), limited mobility 16.5 (10.6 to 55.7).

## 4. Sources, evidence and verification

Evidence level: A = measured in a published field study, B = indirect or mixed, C = assumption.
"Checked" = the team opened the source on 2026-12-14 and found the value (see `SOURCE_VERIFICATION.md`).

| Parameter | Value | Source | Level | Checked |
|---|---|---|---|---|
| Adult speed | mean 1.29 m/s, 15th pct 1.00 m/s | Han et al. 2020, J. Korea ITS 19(4) 45-54 (4,857 pedestrians; abstract 1.29, results 1.28 for under 65) | A | Yes (full text pp. 50-51, 53) |
| Elderly speed | mean 1.13 m/s, 15th pct 0.85 m/s | same paper (abstract 1.13, results 1.12 for 65+) | A | Yes |
| Limited mobility | mean 0.72, SD 0.11 m/s | scenario assumption, informed by the same paper (cane/wheelchair 15th pct 0.73) and FHWA Lesson 8 Table 8-4 (speeds by mobility aid); no source gives 0.72 as a mean | C (informed by A/B) | Sources yes; the value itself is an assumption |
| Child speed | mean 1.05, SD 0.22 m/s | scenario assumption between a Korean estimate of ~1.08 m/s (age judged visually; cited in Park, Cho & Han 2019) and pre-schoolers 0.88 m/s | C (informed by B) | Korean 1.08 seen as a citation only |
| Children who run | 25 % | Trans. Res. F 58 (2018); Osuret et al. 2024, Inj. Prev. | B | Not re-checked |
| Sudden speed changes | documented, size assumed | Alhajyaseen & Iryo-Asano 2017, Safety Science 91 | B | Yes (existence only) |
| Stops inside the crosswalk | per-type rates | none found; compared with 51 real SinD crossings | C | Assumption |
| Type shares | 50/20/15/15 | scenario | C | Assumption |
| Fixed 20 s baseline | 1.0 m/s (0.7 in protection zones) + 4-7 s start-up | Korean National Police Agency signal manual, as cited in Park, Cho & Han 2019 | A | Yes |

**Correction found during verification:** `config.py` and the slides say the Korean survey covered
"4,429 pedestrians". The full text reports 4,857 pedestrians; 4,429 is an error in our slides and code comment.
The configured means (1.29, 1.13) follow the abstract; the results section gives 1.28 and 1.12. Changing them
would change the dataset, so they are kept and the difference is stated here.

## 5. Licences, consent and approvals

| Item | Status |
|---|---|
| Synthetic dataset | Created by the team; no personal data; shared with the repository |
| Published statistics | Used as summary numbers with citation; no data copied |
| SinD (validation only) | Public research dataset (GitHub SOTIF-AVLab/SinD); downloaded by each user, not redistributed here |
| Field observation | Not carried out (agreed scope: no experiments with real pedestrians; see `LABELLING_PROTOCOL.md` §4). Planned rules: times and visual type only, no names, no faces |
| Ethics approval | Not required: synthetic data only, no human participants |

## 6. Known gaps

- Children and limited-mobility parameters are not validated against real trajectories (SinD has no age labels).
- Stop frequency (level C) changes every system's results several-fold (`results_sensitivity_summary.csv`).
- Speeds below 0.45 m/s are outside the training range; the model under-predicts there (robustness test).
- Reverse movement and long stops (V2) were never in the training data.
- One crosswalk length (10 m), one approach direction, no weather or night conditions.
