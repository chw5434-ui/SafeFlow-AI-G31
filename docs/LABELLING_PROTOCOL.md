# Labelling protocol (G31)

Owner: Park Jihu. Version: v1.0-final, 2026-12-14.

## 1. Training label (synthetic data)

The label is written by code, not by people, so the same rule applies to every row.

- **Label:** `target_remaining` = T - t, where T is the first sampled time at which the pedestrian
  reaches or passes 10 m (no interpolation) and t is the current time. Rows run from t = 0 (WALK onset)
  to T - 0.1 s, so the last label is 0.1 s and the completion row is not stored.
- **Check (Park Jihu, 2026-12-14):** regenerating `generate_sessions(1000, 2026)` reproduces every label
  within 0.000001 s; labels range 0.1 to 55.7 s; no missing values or duplicate (session_id, elapsed) pairs.
- **Where:** `g31sim/features.py` and `g31sim/model.py` (`build_dataset`).
- **Future information:** the label uses the finish time, which no feature may use. Features are
  computed only from observations up to the current time (`FeatureTracker`).

### Rule book with edge cases

| Case | Rule | Example |
|---|---|---|
| Normal crossing | remaining = finish time - now | finishes at 9.3 s; at 4.0 s the label is 5.3 s |
| Pedestrian stopped | label keeps counting down; the stop is part of the remaining time | stops 3 s at 5 m: labels before the stop include those 3 s |
| Child who runs | same rule; faster speed gives a shorter label | |
| Never finishes within 120 s | the generator falls back to the last timestamp as the finish (`MAX_SESSION_S`); flag such a session for review before using it. All 1,000 sessions in this release reached 10 m | |
| Live V2: returns to the start curb | exit = start curb; label = time to that exit | used only in live CSV export, not in training |
| Stopped flag | `is_stopped` = 1 when speed < 0.1 m/s for at least 0.5 s | same rule as the SinD comparison |

### Why there is no double labelling

The rubric asks two people to double-label at least 10 % of the data. For computed labels the
equivalent check is that the rule is deterministic: regenerating the dataset with the same seed gives
identical labels, which `python -m g31sim.model` reproduces. Double labelling was planned for the one
dataset that people would label, the field observation below, which was not carried out (see section 4).

## 2. Pedestrian type

`ped_type` is set by the generator and used only to report results by group. It is **never a model
input**, because the system has no camera and must not infer age or disability.

## 3. Split rule

By session, 70 / 15 / 15, seed 0 (`split_sessions`). Never by row, so the frames of one crossing
never sit in two sets. The test set was used once, after the hyperparameters were fixed on validation.

## 4. Field observation (planned protocol, not carried out)

**Status (16 Dec 2026):** no field observation was carried out. The agreed project scope (Prof. Hokyoung
Blake Ryu, approved 12 Nov 2026, confirmed 25 Nov 2026) excluded experiments with real pedestrians and
took pedestrian parameters from published studies; realism was checked against the public SinD dataset
instead. The protocol below is kept for the next step (on-site collection, report Section 8.3).

People time these crossings, so this part needs a rule book and a second rater.

| Field | Rule |
|---|---|
| Crossing time | from the first foot on the road surface to the first foot on the far curb, read from video at 30 fps or from a stopwatch |
| Start condition | record only people who start on WALK; a late starter (during the flashing green) goes in the notes |
| Type | visual estimate only: adult, older adult (estimated), child, uses a walking aid, other. Never ask or approach anyone |
| Stop | any stop inside the crosswalk, however short |
| On crosswalk at signal end | yes if the person is still inside the markings when the pedestrian light turns red |
| Groups | one row per person; a child and the adult with them are two rows, noted "together" |
| Unsure type | "other", with the reason in the notes |

**Second rater:** a second team member re-times at least 10 % of the rows (at least 3) from the same
video without seeing the first times. Report the mean absolute difference in seconds and how often the
"on crosswalk at signal end" answers agree.

**Privacy:** film from a distance so faces cannot be recognised, record no names or contact details,
and delete the video once the times are entered. Only the times and visual categories are kept.

**Use:** these observations are not used to train or tune the model. They support the problem
statement (C1) and serve as an external check of the synthetic speed distribution (C2).
