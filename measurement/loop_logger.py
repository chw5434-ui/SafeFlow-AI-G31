#!/usr/bin/env python3
"""SafeFlow G31 - loop log / latency / reliability measurement harness.

This script does NOT change the system. It talks to the already-running
SafeFlow server (run.py) through the same HTTP API the dashboard uses
(/api/start, /api/step, /api/stop) and writes one CSV row per loop cycle.
It replaces the browser as the 0.1 s driver, so close any dashboard tab first.

1) Start the presented configuration (laptop + Arduino), no browser:
       python run.py --arduino COM3 --no-browser          (Windows)
       python run.py --arduino /dev/ttyACM0 --no-browser   (Linux/macOS)
   Keep that window open. Save its console text afterwards ([Arduino] lines).

2) In a second terminal, from the project folder:
       python measurement/loop_logger.py trials --n 30        # 30+ staged trials
       python measurement/loop_logger.py soak --minutes 60    # 60+ min unattended run

3) Analyse:
       python measurement/analyze_loop_log.py measurement/runs/<run folder>

Only the Python standard library is used.
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import platform
import signal
import socket
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

PERIOD_S = 0.1            # dashboard polls /api/step every 0.1 s at 1x
FAILSAFE_GAP_S = 2.0      # firmware / GpioLights fail-safe after 2 s without a command
TYPES = ["adult", "elderly", "child", "limited_mobility"]
# Half of the trials are ordinary crossings, half are the stress cases shown on slide 4 (stage 3).
SCENARIOS = ["normal", "stops", "normal", "slow", "normal", "long_stop", "normal", "reverse", "normal", "combined"]

CYCLE_FIELDS = [
    "run_id", "trial", "cycle", "wall_time", "t_run_s", "scenario", "traffic", "ped_type",
    "count", "seed", "controller", "phase", "sim_time_s", "walk_elapsed_s", "led_code",
    "code_changed", "ai_pred_s", "rule_pred_s", "ai_left_s", "ai_extensions", "ai_override",
    "active_pedestrians", "vehicle_queue", "step_latency_ms", "cycle_period_ms",
    "interlock_violation", "error",
]
TRIAL_FIELDS = [
    "run_id", "trial", "status", "scenario", "traffic", "ped_type", "count", "seed", "controller",
    "start_wall_time", "duration_s", "cycles", "errors", "max_step_latency_ms", "max_gap_ms",
    "failsafe_gaps", "interlock_violations", "actual_crossing_s",
    "ai_initial_s", "ai_insufficient", "ai_unnecessary_red_s", "ai_extensions", "ai_overrides", "ai_mae_s",
    "rule_initial_s", "rule_insufficient", "rule_unnecessary_red_s", "rule_extensions", "rule_overrides", "rule_mae_s",
    "fixed_insufficient", "fixed_unnecessary_red_s", "fixed_overrides", "note",
]


class ApiError(Exception):
    pass


def call(base: str, path: str, body: dict, timeout: float) -> tuple[dict, float]:
    """POST JSON, return (reply, round-trip ms). Raises ApiError on HTTP/network errors."""
    req = urllib.request.Request(base + path, data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    t0 = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            reply = json.loads(r.read())
    except urllib.error.HTTPError as e:
        try:
            msg = json.loads(e.read()).get("error", str(e))
        except Exception:
            msg = str(e)
        raise ApiError(f"HTTP {e.code}: {msg}") from None
    except (urllib.error.URLError, socket.timeout, ConnectionError, TimeoutError) as e:
        raise ApiError(f"network: {e}") from None
    return reply, (time.perf_counter() - t0) * 1000.0


def plan(i: int, base_seed: int, long_stop_s: float) -> dict:
    """Deterministic trial plan that rotates scenario, traffic and pedestrian type."""
    scenario = SCENARIOS[i % len(SCENARIOS)]
    traffic = ["low", "high"][(i // 2) % 2]
    ped_type = TYPES[(i // 2) % len(TYPES)]
    group = scenario == "combined"
    return dict(mode="auto", traffic=traffic, ped_type=ped_type, selected="ai",
                scenario=scenario, count=4 if group else 1,
                directions="mixed" if group else "same", reverse_m=2,
                stop_seconds=long_stop_s, mix=group, seed=base_seed + i)


def num(x):
    return "" if x is None else (round(x, 4) if isinstance(x, float) else x)


class Runner:
    def __init__(self, args):
        self.a = args
        self.base = f"http://{args.host}:{args.port}"
        self.run_id = dt.datetime.now().strftime("%Y%m%d_%H%M%S") + f"_{args.command}"
        self.dir = Path(args.out) / self.run_id
        self.dir.mkdir(parents=True, exist_ok=True)
        self.cyc_f = (self.dir / "loop_log.csv").open("w", newline="", encoding="utf-8")
        self.tri_f = (self.dir / "trials.csv").open("w", newline="", encoding="utf-8")
        self.cyc = csv.DictWriter(self.cyc_f, CYCLE_FIELDS); self.cyc.writeheader()
        self.tri = csv.DictWriter(self.tri_f, TRIAL_FIELDS); self.tri.writeheader()
        self.t0 = time.perf_counter()
        self.stop = False
        self.last_ok = None          # perf_counter of the last successful command
        self.last_code = None
        signal.signal(signal.SIGINT, self._sigint)

    def _sigint(self, *_):
        print("\n[stop] Ctrl+C - finishing the current row and closing files...", flush=True)
        self.stop = True

    def now(self):
        return time.perf_counter() - self.t0

    def write_meta(self, extra: dict):
        meta = dict(run_id=self.run_id, command=self.a.command, started=dt.datetime.now().isoformat(),
                    host=self.base, period_s=PERIOD_S, fast=self.a.fast, python=sys.version.split()[0],
                    platform=platform.platform(), machine=platform.node(), **extra)
        (self.dir / "run_meta.json").write_text(json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8")

    def gap_check(self, now_pc: float, stats: dict):
        if self.last_ok is not None:
            gap = now_pc - self.last_ok
            stats["max_gap_ms"] = max(stats["max_gap_ms"], gap * 1000)
            if gap > FAILSAFE_GAP_S:
                stats["failsafe_gaps"] += 1

    def one_trial(self, i: int) -> dict:
        p = plan(i, self.a.seed, self.a.long_stop)
        stats = dict(cycles=0, errors=0, max_lat=0.0, max_gap_ms=0.0, failsafe_gaps=0, viol=0)
        note = ""
        start_wall = dt.datetime.now().isoformat(timespec="milliseconds")
        t_start = time.perf_counter()

        # start (retry a new seed if the generator rejects one)
        snap = None
        for attempt in range(6):
            try:
                snap, lat = call(self.base, "/api/start", p, self.a.timeout)
                self.gap_check(time.perf_counter(), stats)
                self.last_ok = time.perf_counter()
                break
            except ApiError as e:
                if "did not finish" in str(e):
                    note += f"seed {p['seed']} rejected; "
                    p["seed"] += 1000
                    continue
                stats["errors"] += 1
                note += f"start error: {e}; "
                time.sleep(0.5)
        if snap is None:
            self.write_trial(i, p, "start_failed", start_wall, t_start, stats, None, note)
            return dict(status="start_failed")

        print(f"[trial {i+1:>3}] {p['scenario']:<9} {p['traffic']:<4} {p['ped_type']:<16} x{p['count']} seed={p['seed']}", flush=True)
        prev_pc = time.perf_counter()
        k = 0
        deadline = t_start + self.a.trial_timeout
        while not self.stop:
            if not self.a.fast:
                target = t_start + (k + 1) * PERIOD_S
                delay = target - time.perf_counter()
                if delay > 0:
                    time.sleep(delay)
            k += 1
            now_pc = time.perf_counter()
            period_ms = (now_pc - prev_pc) * 1000
            prev_pc = now_pc
            row = dict(run_id=self.run_id, trial=i + 1, cycle=k,
                       wall_time=dt.datetime.now().isoformat(timespec="milliseconds"),
                       t_run_s=round(self.now(), 4), scenario=p["scenario"], traffic=p["traffic"],
                       ped_type=p["ped_type"], count=p["count"], seed=p["seed"], controller=p["selected"],
                       cycle_period_ms=round(period_ms, 2))
            try:
                snap, lat = call(self.base, "/api/step", {}, self.a.timeout)
            except ApiError as e:
                stats["errors"] += 1
                row.update(error=str(e)[:200])
                self.cyc.writerow(row)
                if now_pc > deadline:
                    note += "trial timeout; "
                    break
                continue
            self.gap_check(time.perf_counter(), stats)
            self.last_ok = time.perf_counter()
            stats["cycles"] += 1
            stats["max_lat"] = max(stats["max_lat"], lat)
            sysd = snap["systems"]
            ai, rule = sysd.get("ai", {}), sysd.get("rule", {})
            code = sysd.get(p["selected"], {}).get("code")
            # Safety check independent of the controller: vehicle green while the crossing is not finished.
            viol = snap["phase"] == "walk" and snap.get("actual") is None and code == "G"
            stats["viol"] += int(viol)
            changed = code != self.last_code
            if changed:
                print(f"    {dt.datetime.now().strftime('%H:%M:%S.%f')[:-3]}  SIGNAL -> {code}   (step {lat:.1f} ms)", flush=True)
            self.last_code = code
            row.update(phase=snap["phase"], sim_time_s=snap["time"], walk_elapsed_s=snap["elapsed"],
                       led_code=code, code_changed=int(changed), ai_pred_s=num(ai.get("prediction")),
                       rule_pred_s=num(rule.get("prediction")), ai_left_s=num(ai.get("left")),
                       ai_extensions=ai.get("extensions"), ai_override=int(bool(ai.get("override"))),
                       active_pedestrians=snap.get("active_count"), vehicle_queue=snap.get("queue"),
                       step_latency_ms=round(lat, 2), interlock_violation=int(viol), error="")
            self.cyc.writerow(row)
            if snap.get("done"):
                break
            if now_pc > deadline:
                note += "trial timeout; "
                break
        self.cyc_f.flush()
        status = "completed" if snap.get("done") else ("interrupted" if self.stop else "incomplete")
        self.write_trial(i, p, status, start_wall, t_start, stats, snap, note)
        if snap.get("done"):
            ai = snap["systems"]["ai"]
            print(f"           done: crossing {snap['actual']} s | AI initial {ai['initial']:.1f} s "
                  f"insufficient={ai.get('insufficient')} ext={ai['extensions']} | max step {stats['max_lat']:.1f} ms", flush=True)
        return dict(status=status)

    def write_trial(self, i, p, status, start_wall, t_start, st, snap, note):
        row = dict(run_id=self.run_id, trial=i + 1, status=status, scenario=p["scenario"], traffic=p["traffic"],
                   ped_type=p["ped_type"], count=p["count"], seed=p["seed"], controller=p["selected"],
                   start_wall_time=start_wall, duration_s=round(time.perf_counter() - t_start, 2),
                   cycles=st["cycles"], errors=st["errors"], max_step_latency_ms=round(st["max_lat"], 2),
                   max_gap_ms=round(st["max_gap_ms"], 1), failsafe_gaps=st["failsafe_gaps"],
                   interlock_violations=st["viol"], note=note.strip())
        if snap and snap.get("done"):
            s = snap["systems"]
            row["actual_crossing_s"] = snap["actual"]
            for k in ("ai", "rule"):
                row.update({f"{k}_initial_s": num(s[k]["initial"]), f"{k}_insufficient": int(bool(s[k]["insufficient"])),
                            f"{k}_unnecessary_red_s": num(s[k]["unnecessary"]), f"{k}_extensions": s[k]["extensions"],
                            f"{k}_overrides": s[k]["override_count"], f"{k}_mae_s": num(s[k]["mae"])})
            row.update(fixed_insufficient=int(bool(s["fixed"]["insufficient"])),
                       fixed_unnecessary_red_s=num(s["fixed"]["unnecessary"]), fixed_overrides=s["fixed"]["override_count"])
        self.tri.writerow(row)
        self.tri_f.flush()

    def close(self):
        try:
            call(self.base, "/api/stop", {}, self.a.timeout)
        except ApiError:
            pass
        self.cyc_f.close(); self.tri_f.close()
        print(f"\n[saved] {self.dir}", flush=True)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=["trials", "soak"], help="trials: N staged trials | soak: unattended run for M minutes")
    ap.add_argument("--n", type=int, default=30, help="number of trials (trials mode, default 30)")
    ap.add_argument("--minutes", type=float, default=60, help="duration (soak mode, default 60)")
    ap.add_argument("--host", default="127.0.0.1"); ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--seed", type=int, default=1000, help="base seed; trial i uses seed+i")
    ap.add_argument("--long-stop", type=float, default=30, help="stop length for long_stop scenario (5-120 s)")
    ap.add_argument("--timeout", type=float, default=5.0, help="HTTP timeout per request (s)")
    ap.add_argument("--trial-timeout", type=float, default=400, help="abandon a trial after this many seconds")
    ap.add_argument("--out", default=str(Path(__file__).resolve().parent / "runs"))
    ap.add_argument("--note", default="", help="free text saved in run_meta.json (e.g. 'laptop + Arduino Uno, COM3')")
    ap.add_argument("--fast", action="store_true", help="no 0.1 s pacing - software dry run only, NOT valid hardware evidence")
    a = ap.parse_args()

    r = Runner(a)
    r.write_meta(dict(n=a.n if a.command == "trials" else None,
                      minutes=a.minutes if a.command == "soak" else None, note=a.note))
    if a.fast:
        print("[warning] --fast: no real-time pacing. Use only to test the script, not as evidence.", flush=True)
    print(f"[run] {r.run_id} -> {r.dir}", flush=True)
    try:
        if a.command == "trials":
            for i in range(a.n):
                if r.stop:
                    break
                r.one_trial(i)
        else:
            end = time.perf_counter() + a.minutes * 60
            i = 0
            while not r.stop and time.perf_counter() < end:
                r.one_trial(i)
                i += 1
    finally:
        meta = json.loads((r.dir / "run_meta.json").read_text(encoding="utf-8"))
        meta.update(finished=dt.datetime.now().isoformat(), total_s=round(r.now(), 1), interrupted=r.stop)
        (r.dir / "run_meta.json").write_text(json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8")
        r.close()


if __name__ == "__main__":
    main()
