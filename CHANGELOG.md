# Changelog

The project rule after the 9 Dec 2026 presentation: bug fixes and documentation only, no new features.
Every change after that date is listed here.

## v1.0-final (2026-12-15)

Base: `SafeFlow_G31_V2_MultiPedestrian`, the version demonstrated on 9 Dec 2026 (laptop + Arduino Uno).

### Bug fix
- `run.py`, `/api/start`: send `R` before the first state of a trial. After an idle gap of more than
  2 s the firmware is in fail-safe and accepts only `R`, so the first vehicle green and yellow of the
  next trial were not shown on the LEDs. Failure log F01.

- `START_WINDOWS.bat`: prefer Python 3.12/3.11/3.13 when several are installed; newer Pythons fail to install the pinned packages (failure log F15).

### Documentation and analysis (no change to the system's behaviour)
- Restored the folder layout (`g31sim/`, `outputs/`, `arduino/`) and the Arduino device code.
- `analysis/stats_report.py`: exact McNemar tests and a seeded bootstrap that reproduces the presented 95% CIs.
- `analysis/validation_grid.py`: saves the validation MAE of every hyperparameter candidate.
- Re-ran `g31sim.sensitivity` with the shipped code: `results_sensitivity_*`, `results_equal_buffer.csv`, `fig6`.
- Re-ran `g31sim.validate_sind` on the SinD pedestrian tracks (Tianjin 8_2_1, Chongqing 6_22_NR_1,
  Xi'an_412_m1): `outputs/validation_sind_*.csv`. 51 crossings by 49 pedestrians; matches the presented values.
- `measurement/runs/`: hardware results of 14 Dec 2026 (30 staged trials, 65-min unattended run, server console).
- 15 Dec 2026: F01 before/after comparison on hardware (V2 vs v1.0-final) and five fail-safe tests
  (`measurement/failsafe_test_results_20261215.csv`). Failure log updated (F01, F04, F14) and F17 added.
- `analysis/first_model_test.py` -> `outputs/stats/first_model_test.csv`: locked-test accuracy of the first
  validation candidate (depth 12, leaf 5) for the report's first-model/final-model table. Final model reproduces.
- `g31sim/plots.py`: figure 1 legend moved above the plot so it no longer covers a bar; `fig1_primary_metric.png`
  redrawn from the same `results_main_per_session.csv` (values unchanged).
- `docs/DATA_SHEET.md`, `docs/LABELLING_PROTOCOL.md`: field observation marked as planned but not carried out
  (agreed scope), matching report Section 4.1.
- `measurement/`: loop logger, latency and reliability analysis, fail-safe and failure-case templates.
- `docs/`: Data Sheet, labelling protocol, source verification, hardware (parts, wiring diagram).
- `config.py` comment: survey size corrected from 4,429 to 4,857 pedestrians (source check by Park Jihu); no value changed.
- README rewritten; it states what was not implemented (P90 quantile model, mock-intersection data).

### Not included
- Raspberry Pi GPIO mode and `--host` option (written on 9 Dec after the presentation; a new feature).
- `pedestrians.py` deceleration sign (failure log F08): kept as presented so the reported numbers
  stay reproducible; documented as a known issue.
