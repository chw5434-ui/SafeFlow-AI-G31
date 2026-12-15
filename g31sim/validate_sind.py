"""Validate the simulated pedestrians against real trajectories (SinD dataset).

    python -m g31sim.validate_sind --data path/to/SinD/Data

Get the data:  git clone https://github.com/SOTIF-AVLab/SinD.git, then inside
it  git lfs install  and  git lfs pull --include="Data/**/Ped_*.csv"
(the CSVs are stored with Git LFS; a plain ZIP download only has pointers).

SinD (Xu et al., ITSC 2022) is a drone dataset of signalized intersections in
China with 10 Hz pedestrian trajectories.  Its public sample has one recording
per city.  We use the cities whose Lanelet2 map marks the crosswalks:
Tianjin, Chongqing and Xi'an (the Changchun map has no crosswalk markings).

Steps
  1. Pair the two zebra edge lines of each crosswalk from the .osm map.
  2. For every pedestrian track, keep complete crossings: the pedestrian
     stays inside the crosswalk band and covers its central 80 %.
  3. Compute, on that central 80 %, the same statistics for real crossings and
     for simulated crossings (central 80 % of our 10 m crosswalk):
       mean crossing speed, share of crossings with a stop, stops per 10 m,
       stop duration, speed variability (coefficient of variation).

The data carries no age or mobility labels, so only the overall distribution
can be compared, not the per-type parameters.
"""
from __future__ import annotations

import argparse
import json
import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np
import pandas as pd

from .features import STOP_MIN_STEPS, STOP_SPEED
from .model import OUT

# lat/lon in these maps are a local projection around (0, 0)
M_PER_DEG_LON = 111319.49
M_PER_DEG_LAT = 110574.0

RECORDINGS = {   # city folder -> (recording folder, map file)
    "Tianjin": ("8_2_1", "map_relink_law_save.osm"),
    "Chongqing": ("6_22_NR_1", "NR_ll2.osm"),
    "Xi'an": ("Xi'an_412_m1", "Xi'an_Shanglin.osm"),
}
CENTRAL = (0.10, 0.90)        # compare the central 80 % of each crosswalk
BAND_MARGIN_M = 1.5           # allowed drift outside the zebra edge lines
DT = 0.1


# ----------------------------------------------------------------- map ---
def zebra_lines(osm_path: Path):
    root = ET.parse(osm_path).getroot()
    nodes = {n.get("id"): (float(n.get("lon")) * M_PER_DEG_LON,
                           float(n.get("lat")) * M_PER_DEG_LAT) for n in root.iter("node")}
    lines = []
    for w in root.iter("way"):
        tags = {t.get("k"): t.get("v") for t in w.iter("tag")}
        if tags.get("type") in ("zebra", "zebra_marking"):
            pts = np.array([nodes[nd.get("ref")] for nd in w.iter("nd")])
            lines.append(pts)
    return lines


def _axis(pts):
    """Principal direction of a polyline."""
    c = pts - pts.mean(0)
    _, _, vt = np.linalg.svd(c, full_matrices=False)
    return vt[0] / np.linalg.norm(vt[0])


def crosswalks(lines, max_gap=12.0, min_gap=2.0, max_angle_deg=15):
    """Pair parallel zebra edge lines into crosswalk rectangles."""
    used, out = set(), []
    info = [(l, _axis(l), l.mean(0)) for l in lines]
    cand = []
    for i, (li, ui, ci) in enumerate(info):
        for j, (lj, uj, cj) in enumerate(info):
            if j <= i:
                continue
            ang = np.degrees(np.arccos(min(1.0, abs(ui @ uj))))
            if ang > max_angle_deg:
                continue
            n = np.array([-ui[1], ui[0]])
            gap = abs((cj - ci) @ n)
            si = li @ ui; sj = lj @ ui
            overlap = min(si.max(), sj.max()) - max(si.min(), sj.min())
            if min_gap <= gap <= max_gap and overlap > 5:
                cand.append((gap, i, j, overlap))
    for gap, i, j, overlap in sorted(cand):
        if i in used or j in used:
            continue
        used |= {i, j}
        u = info[i][1]
        n = np.array([-u[1], u[0]])
        pts = np.vstack([lines[i], lines[j]])
        s_lo = max((lines[i] @ u).min(), (lines[j] @ u).min())
        s_hi = min((lines[i] @ u).max(), (lines[j] @ u).max())
        t_vals = [lines[i].mean(0) @ n, lines[j].mean(0) @ n]
        out.append(dict(u=u, n=n, s_lo=s_lo, s_hi=s_hi,
                        t_lo=min(t_vals), t_hi=max(t_vals), length=s_hi - s_lo,
                        width=abs(t_vals[1] - t_vals[0]), pts=pts))
    return out


# ------------------------------------------------------------ crossings ---
def _stops(speed):
    """Stops = smoothed speed below STOP_SPEED for >= STOP_MIN_STEPS samples
    (identical rule to the simulation's FeatureTracker)."""
    sm = pd.Series(speed).rolling(3, min_periods=1).mean().to_numpy()
    still = sm < STOP_SPEED
    durs, run = [], 0
    for s in still:
        if s:
            run += 1
        else:
            if run >= STOP_MIN_STEPS:
                durs.append(run * DT)
            run = 0
    if run >= STOP_MIN_STEPS:
        durs.append(run * DT)
    return durs


def crossing_stats(speed, dist_m):
    """Statistics for one crossing segment (speed samples every 0.1 s)."""
    t = len(speed) * DT
    durs = _stops(speed)
    moving = speed[speed >= STOP_SPEED]
    return dict(duration_s=t, distance_m=dist_m, mean_speed=dist_m / t,
                moving_speed=float(moving.mean()) if len(moving) else np.nan,
                speed_cv=float(moving.std() / moving.mean()) if len(moving) > 5 else np.nan,
                n_stops=len(durs), stop_time_s=float(sum(durs)),
                max_stop_s=float(max(durs)) if durs else 0.0)


def real_crossings(data_dir: Path, maps_dir: Path):
    rows, maps = [], {}
    for city, (rec, osm) in RECORDINGS.items():
        tracks_path = data_dir / city / rec / "Ped_smoothed_tracks.csv"
        map_path = (maps_dir or data_dir / city) / osm
        if not tracks_path.exists() or not map_path.exists():
            print(f"  skip {city}: files missing")
            continue
        cws = crosswalks(zebra_lines(map_path))
        maps[city] = cws
        df = pd.read_csv(tracks_path)
        for tid, tr in df.groupby("track_id"):
            tr = tr.sort_values("frame_id")
            xy = tr[["x", "y"]].to_numpy()
            speed = np.hypot(tr.vx.to_numpy(), tr.vy.to_numpy())
            for k, cw in enumerate(cws):
                s = xy @ cw["u"]; tt = xy @ cw["n"]
                p = (s - cw["s_lo"]) / cw["length"]
                inside = ((tt > cw["t_lo"] - BAND_MARGIN_M) & (tt < cw["t_hi"] + BAND_MARGIN_M)
                          & (p > -0.05) & (p < 1.05))
                # contiguous runs inside the band
                idx = np.flatnonzero(np.diff(np.r_[0, inside.astype(int), 0]))
                for a, b in zip(idx[::2], idx[1::2]):
                    pa = p[a:b]
                    if pa.min() > CENTRAL[0] or pa.max() < CENTRAL[1]:
                        continue                       # not a full crossing
                    # first entry into the central part to first exit at the far end
                    if pa[0] < pa[-1]:                 # walking in +s direction
                        i0 = a + int(np.argmax(pa >= CENTRAL[0]))
                        i1 = a + int(np.argmax(pa >= CENTRAL[1]))
                    else:
                        i0 = a + int(np.argmax(pa <= CENTRAL[1]))
                        i1 = a + int(np.argmax(pa <= CENTRAL[0]))
                    if i1 - i0 < 10:
                        continue
                    st = crossing_stats(speed[i0:i1], (CENTRAL[1] - CENTRAL[0]) * cw["length"])
                    st.update(source="SinD", city=city, track=tid, crosswalk=k,
                              crosswalk_length_m=round(cw["length"], 1))
                    rows.append(st)
    return pd.DataFrame(rows), maps


def simulated_crossings(n=2000, seed=31, **gen_kwargs):
    from . import config as C
    from .pedestrians import generate_sessions
    rows = []
    for s in generate_sessions(n, seed, start_id=900_000, **gen_kwargs):
        lo, hi = CENTRAL[0] * s.length, CENTRAL[1] * s.length
        i0 = int(np.argmax(s.x >= lo)); i1 = int(np.argmax(s.x >= hi))
        st = crossing_stats(s.v[i0:i1], hi - lo)
        st.update(source="simulation", ped_type=s.ped_type)
        rows.append(st)
    return pd.DataFrame(rows)


def summary(df):
    return pd.Series({
        "crossings": len(df),
        "mean_speed_p15": df.mean_speed.quantile(0.15),
        "mean_speed_p50": df.mean_speed.median(),
        "mean_speed_p85": df.mean_speed.quantile(0.85),
        "share_with_stop_pct": 100 * (df.n_stops > 0).mean(),
        "stops_per_10m": 10 * df.n_stops.sum() / df.distance_m.sum(),
        "stop_duration_mean_s": (df.stop_time_s.sum() / max(df.n_stops.sum(), 1)),
        "speed_cv_median": df.speed_cv.median(),
    })


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data", required=True, type=Path, help="SinD Data folder")
    ap.add_argument("--maps", type=Path,
                    help="folder with the .osm maps (default: the city folders inside --data)")
    a = ap.parse_args()
    real, maps = real_crossings(a.data, a.maps)
    for city, cws in maps.items():
        print(f"{city}: {len(cws)} crosswalks, lengths "
              f"{[round(float(c['length']), 1) for c in cws]} m")
    print(f"real full crossings found: {len(real)}")
    if real.empty:
        raise SystemExit("No complete SinD crossings found. Check the actual Git LFS CSV and map files.")
    sim = simulated_crossings()
    real.to_csv(OUT / "validation_sind_crossings.csv", index=False)

    table = pd.DataFrame({
        "SinD (real)": summary(real),
        "simulation (all types)": summary(sim),
        "simulation (adult+elderly)": summary(sim[sim.ped_type.isin(["adult", "elderly"])]),
        "simulation (adult)": summary(sim[sim.ped_type == "adult"]),
    }).round(3)
    for city, d in real.groupby("city"):
        table[f"SinD {city}"] = summary(d).round(3)
    table.to_csv(OUT / "validation_sind_summary.csv")
    print(table.to_string())

    from .plots import validation_plot
    validation_plot(real, sim, maps, a.data)
    print(f"\nwritten to {OUT}")


if __name__ == "__main__":
    main()
