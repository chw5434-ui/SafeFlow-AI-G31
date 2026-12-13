"""Central configuration for the G31 pedestrian-safety signal simulation.

Every number the experiments depend on lives here, so the team can change one
value (e.g. crosswalk length) and re-run everything consistently.
"""

# ---------------------------------------------------------------- geometry ---
CROSSWALK_LENGTH_M = 10.0      # initial crosswalk length (scope doc §1)
APPROACH_TIME_S = 3.0          # pedestrian is observed walking to the curb for
                               # this long before WALK starts; gives every
                               # controller a short movement history at t = 0

# ------------------------------------------------------------------ timing ---
DT = 0.1                       # simulation / recording step (s)
PREDICT_EVERY_S = 1.0          # controllers re-predict once per second
MAX_SESSION_S = 120.0          # hard cap so a session can never run forever

# ------------------------------------------------------- pedestrian mix ---
# Evidence level:  [A] measured in published field studies
#                  [B] indirect / mixed evidence
#                  [C] modelling assumption (tested in g31sim.sensitivity)
#
# Speeds (truncated normal; sd chosen so the 15th percentile matches the source
# where one is reported: sd = (mean - p15) / 1.036)
#   adult    [A] Korean field survey, 4,429 pedestrians: <=64 y mean 1.29 m/s,
#                15th pct 1.00 m/s  (KoreaScience CFKO201904533864584;
#                JAKO202025551105671)
#   elderly  [A] same survey, >=65 y: mean 1.13 m/s, 15th pct 0.85 m/s
#   limited  [A/B] elderly cane/wheelchair users 15th pct 0.73 m/s (same
#                survey); FHWA mean cane/crutch 2.62 ft/s = 0.80 m/s, walker
#                2.07 ft/s = 0.63 m/s (FHWA-HRT course, ch. 8)
#   child    [B] Korean study ~1.08 m/s (age estimated visually);
#                pre-schoolers 0.88 +/- 0.20 m/s -> mean 1.05, sd 0.22
# Child running [B]: 66.7 % of observed US children walked rather than ran or
#   hopped across (Trans. Res. F 58, 2018); 17.2 % ran (Inj. Prev. 2024,
#   Kampala) -> 25 % of children are "runners".
# Speed changes [B]: sudden accelerations/decelerations while crossing are
#   documented (Alhajyaseen & Iryo-Asano, Safety Science 2017); size/rate here
#   are assumptions.
# Stops [C]: no field rate found for stops *inside* a protected crosswalk with
#   vehicles held; real abrupt stops are mostly evasive actions against
#   vehicles (FHWA-HRT-13-098), which this scenario excludes. Stop rates below
#   are therefore treated as an assumption / stress scenario.
# Type shares [C, scenario]: crosswalk user mix is site-specific.
PEDESTRIAN_TYPES = {
    "adult":            dict(share=0.50, v_mean=1.29, v_sd=0.28, v_min=0.80, v_max=2.00,
                             vol=0.10, p_stop=0.004, stop_dur=(0.5, 2.0), stickiness=1.5),
    "elderly":          dict(share=0.20, v_mean=1.13, v_sd=0.27, v_min=0.60, v_max=1.70,
                             vol=0.08, p_stop=0.015, stop_dur=(1.0, 4.0), stickiness=2.5),
    "child":            dict(share=0.15, v_mean=1.05, v_sd=0.22, v_min=0.55, v_max=1.60,
                             vol=0.20, p_stop=0.020, stop_dur=(0.5, 3.0), stickiness=2.0,
                             run_share=0.25),
    "limited_mobility": dict(share=0.15, v_mean=0.72, v_sd=0.11, v_min=0.45, v_max=1.00,
                             vol=0.07, p_stop=0.025, stop_dur=(1.5, 5.0), stickiness=2.5),
}
PRONENESS_SIGMA = 0.6          # [C] person-to-person spread of stop tendency

N_SESSIONS = 1000
SPLIT = (0.70, 0.15, 0.15)     # train / validation / test, split by session

# ---------------------------------------------------------------- traffic ---
HIGH_TRAFFIC_QUEUE = 20        # >= this many waiting vehicles -> High Traffic
LOW_ARRIVAL_MEAN_S = 20.0      # one vehicle every 20 s on average
HIGH_ARRIVAL_MEAN_S = 5.0      # one vehicle every 5 s on average
SATURATION_HEADWAY_S = 2.0     # one queued vehicle leaves per 2 s of green

# ------------------------------------------------------- signal control ---
BASE_MARGIN_S = 5.0            # High Traffic: prediction + 5 s
LOW_TRAFFIC_EXTRA_S = 5.0      # Low Traffic: prediction + 5 s + 5 s
FIXED_PROTECTION_S = 20.0      # fixed-time baseline

YELLOW_S = 3.0                 # vehicle yellow before red
ALL_RED_S = 1.0                # all-red clearance on each transition
MIN_VEHICLE_GREEN_S = 10.0     # demo only: minimum vehicle green between walks


def margin_for(traffic: str, base: float = BASE_MARGIN_S,
               low_extra: float = LOW_TRAFFIC_EXTRA_S) -> float:
    """Safety margin added to a prediction for a given traffic condition."""
    return base + (low_extra if traffic == "low" else 0.0)
