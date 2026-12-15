#!/usr/bin/env python3
"""Summarise one or more runs from loop_logger.py for the final report (Section 6, Appendix).

    python measurement/analyze_loop_log.py measurement/runs/<run folder> [<run folder> ...]

Writes into the first run folder (or --out):
  summary.md / summary.json      numbers for Section 6 (latency, errors, uptime, results)
  loop_log_sample.csv            25-row sample around a signal change (Appendix)
  loop_log_columns.md            one-line definition of every column (Appendix)
  fig_latency.png, fig_timeline.png
If led_video_latency.csv (filled from slow-motion video) is in a run folder, it is summarised too.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

FAILSAFE_GAP_S = 2.0
TARGET_LED_S = 2.0          # declared on slide 8: decision -> LED <= 2.0 s

COLUMNS = {
    "run_id": "측정 실행 ID (날짜_시각_모드)",
    "trial": "실행 안에서의 시험 번호",
    "cycle": "시험 안에서의 루프 사이클 번호 (0.1초마다 1 증가)",
    "wall_time": "사이클 시작 시각 (로컬 시간, ms)",
    "t_run_s": "측정 시작 후 경과 시간 (s)",
    "scenario": "보행 시나리오 (normal/stops/slow/long_stop/reverse/combined)",
    "traffic": "교통량 조건 (low/high)",
    "ped_type": "보행자 유형 (adult/elderly/child/limited_mobility)",
    "count": "보행자 수",
    "seed": "보행 궤적 생성 seed (재현용)",
    "controller": "LED에 반영되는 제어 방식 (ai)",
    "phase": "신호 단계 (approach/yellow/all_red_in/walk/done)",
    "sim_time_s": "시뮬레이션 시간 (s)",
    "walk_elapsed_s": "보행 신호 시작 후 경과 시간 (s)",
    "led_code": "이번 사이클에 LED로 보낸 신호 (G 차량녹색, Y 황색, R 전체적색, W 보행녹색)",
    "code_changed": "직전 사이클 대비 신호가 바뀌었으면 1",
    "ai_pred_s": "AI(Random Forest) 예측 잔여 횡단시간 (s, 1초마다 갱신)",
    "rule_pred_s": "섀도 베이스라인(거리÷속도) 예측 잔여시간 (s) - LED에는 반영되지 않음",
    "ai_left_s": "AI 방식의 남은 보행 보호시간 (s)",
    "ai_extensions": "AI 방식의 누적 연장 횟수",
    "ai_override": "Safety Override 작동 중이면 1 (보호시간 만료 후에도 보행자가 남음)",
    "active_pedestrians": "횡단보도에 남아 있는 보행자 수",
    "vehicle_queue": "대기 차량 수",
    "step_latency_ms": "제어 1사이클 처리 시간: 요청→특성 갱신→RF 추론→결정→LED 명령 전송→응답 (ms)",
    "cycle_period_ms": "직전 사이클과의 간격 (목표 100 ms)",
    "interlock_violation": "보행 미완료 상태에서 차량 녹색이면 1 (항상 0이어야 함)",
    "error": "요청 실패 시 오류 메시지 (정상이면 빈칸)",
}


def pct(x, q):
    return float(np.percentile(x, q)) if len(x) else float("nan")


def load(runs):
    cyc, tri, meta, led = [], [], [], []
    for r in runs:
        r = Path(r)
        cyc.append(pd.read_csv(r / "loop_log.csv"))
        tri.append(pd.read_csv(r / "trials.csv"))
        meta.append(json.loads((r / "run_meta.json").read_text(encoding="utf-8")))
        if (r / "led_video_latency.csv").exists():
            led.append(pd.read_csv(r / "led_video_latency.csv", encoding="utf-8-sig"))
    return pd.concat(cyc, ignore_index=True), pd.concat(tri, ignore_index=True), meta, (pd.concat(led, ignore_index=True) if led else None)


def uptime(c):
    """Share of run time during which the loop was healthy: no request error and no command gap > 2 s.
    Gap time beyond 2 s (when the fail-safe would be active) and errored cycles count as down."""
    up, down = 0.0, 0.0
    for _, g in c.sort_values(["run_id", "t_run_s"]).groupby("run_id"):
        t = g["t_run_s"].to_numpy()
        ok = g["error"].isna().to_numpy() | (g["error"].astype(str) == "")
        if len(t) < 2:
            continue
        d = np.diff(t)
        for dt_, good in zip(d, ok[1:]):
            if not good:
                down += dt_
            elif dt_ > FAILSAFE_GAP_S:
                up += FAILSAFE_GAP_S; down += dt_ - FAILSAFE_GAP_S
            else:
                up += dt_
    total = up + down
    return (100 * up / total if total else float("nan")), total


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("runs", nargs="+")
    ap.add_argument("--out")
    a = ap.parse_args()
    try:  # Windows consoles (cp949) cannot print some symbols
        sys.stdout.reconfigure(errors="replace")
    except Exception:
        pass
    out = Path(a.out or a.runs[0]); out.mkdir(parents=True, exist_ok=True)
    c, t, meta, led = load(a.runs)
    c["error"] = c["error"].fillna("")
    ok = c[c["error"] == ""]
    lat = ok["step_latency_ms"].dropna().to_numpy()
    per = ok["cycle_period_ms"].dropna().to_numpy()
    per = per[per > 0]
    up_pct, total_s = uptime(c)
    done = t[t["status"] == "completed"]
    hours = total_s / 3600 if total_s else float("nan")
    fast = any(m.get("fast") for m in meta)

    s = dict(
        runs=[m["run_id"] for m in meta], dry_run_fast_mode=fast,
        notes=[m.get("note", "") for m in meta],
        total_run_time_min=round(total_s / 60, 1),
        trials_attempted=int(len(t)), trials_completed=int(len(done)),
        completion_rate_pct=round(100 * len(done) / len(t), 1) if len(t) else None,
        cycles_total=int(len(c)), cycles_ok=int(len(ok)), request_errors=int((c["error"] != "").sum()),
        error_rate_pct=round(100 * (c["error"] != "").mean(), 3) if len(c) else None,
        step_latency_ms=dict(n=int(len(lat)), median=round(pct(lat, 50), 2), p95=round(pct(lat, 95), 2),
                             p99=round(pct(lat, 99), 2), max=round(float(lat.max()), 2) if len(lat) else None),
        cycle_period_ms=dict(median=round(pct(per, 50), 1), p95=round(pct(per, 95), 1),
                             over_150ms_pct=round(100 * float((per > 150).mean()), 2) if len(per) else None),
        failsafe_gaps_over_2s=int(t["failsafe_gaps"].sum()),
        max_gap_ms=round(float(t["max_gap_ms"].max()), 1) if len(t) else None,
        uptime_pct=round(up_pct, 3),
        interlock_violations=int(c["interlock_violation"].fillna(0).sum()),
        signal_changes=int(c["code_changed"].fillna(0).sum()),
    )
    # Declared target: decision -> LED <= 2.0 s. The step latency already includes the serial/GPIO write.
    s["led_target_met_by_step_latency"] = bool(len(lat) and lat.max() / 1000 <= TARGET_LED_S)
    if len(done):
        for k in ("ai", "rule"):
            s[f"{k}_live"] = dict(
                insufficient=int(done[f"{k}_insufficient"].sum()), n=int(len(done)),
                insufficient_pct=round(100 * done[f"{k}_insufficient"].mean(), 1),
                mean_unnecessary_red_s=round(done[f"{k}_unnecessary_red_s"].mean(), 2),
                extensions_per_trial=round(done[f"{k}_extensions"].mean(), 2),
                overrides=int(done[f"{k}_overrides"].sum()),
                mean_mae_s=round(done[f"{k}_mae_s"].mean(), 2))
        s["fixed_live"] = dict(insufficient=int(done["fixed_insufficient"].sum()), n=int(len(done)),
                               overrides=int(done["fixed_overrides"].sum()))
        s["per_hour"] = dict(ai_misses_per_h=round(done["ai_insufficient"].sum() / hours, 2),
                             ai_overrides_per_h=round(done["ai_overrides"].sum() / hours, 2),
                             request_errors_per_h=round(s["request_errors"] / hours, 2))
        s["by_scenario"] = (done.groupby("scenario").agg(n=("trial", "size"),
                                                         ai_insufficient=("ai_insufficient", "sum"),
                                                         rule_insufficient=("rule_insufficient", "sum"),
                                                         ai_ext=("ai_extensions", "mean"))
                            .round(2).reset_index().to_dict("records"))
    if led is not None and len(led):
        led = led.dropna(subset=["frame_terminal", "frame_led", "fps"])
        # LED frame minus terminal-line frame. The terminal line is printed AFTER the server has already
        # written the command, so values near 0 or negative are expected; display lag adds ~10-30 ms.
        ms = (led["frame_led"] - led["frame_terminal"]) / led["fps"] * 1000
        s["led_video_latency_ms"] = dict(n=int(len(ms)), median=round(float(ms.median()), 1),
                                         min=round(float(ms.min()), 1), max=round(float(ms.max()), 1),
                                         resolution_ms=round(1000 / float(led["fps"].min()), 1))

    (out / "summary.json").write_text(json.dumps(s, indent=2, ensure_ascii=False), encoding="utf-8")

    # --- appendix sample: 25 rows around the first W -> R change (protection end) ---
    ch = ok[(ok["code_changed"] == 1) & (ok["led_code"] == "R") & (ok["phase"] == "walk")]
    if len(ch):
        idx = ch.index[0]
    else:
        idx = ok.index[min(len(ok) - 1, 40)] if len(ok) else 0
    sample = c.loc[max(0, idx - 15): idx + 9]
    sample.to_csv(out / "loop_log_sample.csv", index=False)
    (out / "loop_log_columns.md").write_text(
        "# Loop log 열 정의\n\n| 열 | 정의 |\n|---|---|\n" + "".join(f"| `{k}` | {v} |\n" for k, v in COLUMNS.items()),
        encoding="utf-8")

    # --- figures ---
    if len(lat):
        fig, ax = plt.subplots(figsize=(6.4, 3.4))
        ax.hist(lat, bins=60, color="#138b7c")
        ax.axvline(np.median(lat), color="#152c3b", ls="--", lw=1, label=f"median {np.median(lat):.1f} ms")
        ax.axvline(pct(lat, 95), color="#cf792c", ls=":", lw=1.2, label=f"p95 {pct(lat, 95):.1f} ms")
        ax.set_xlabel("control cycle latency: request → RF inference → LED command → reply (ms)")
        ax.set_ylabel("cycles"); ax.legend(frameon=False); ax.spines[["top", "right"]].set_visible(False)
        fig.tight_layout(); fig.savefig(out / "fig_latency.png", dpi=160); plt.close(fig)
        fig, ax = plt.subplots(figsize=(7.2, 3.0))
        ax.plot(ok["t_run_s"] / 60, ok["step_latency_ms"], lw=0.5, color="#138b7c")
        ax.set_xlabel("run time (min)"); ax.set_ylabel("cycle latency (ms)")
        ax.spines[["top", "right"]].set_visible(False)
        fig.tight_layout(); fig.savefig(out / "fig_timeline.png", dpi=160); plt.close(fig)

    # --- markdown summary ---
    L = s["step_latency_ms"]
    md = [f"# Loop log 요약 ({', '.join(s['runs'])})", ""]
    if fast:
        md += ["> ⚠️ --fast 드라이런이 포함되어 있습니다. 보고서 근거로 쓰지 마세요.", ""]
    md += [
        "| 항목 | 값 |", "|---|---|",
        f"| 총 측정 시간 | {s['total_run_time_min']} 분 |",
        f"| 시험 완료 / 시도 | {s['trials_completed']} / {s['trials_attempted']} ({s['completion_rate_pct']}%) |",
        f"| 루프 사이클 수 | {s['cycles_total']:,} (오류 {s['request_errors']}건, {s['error_rate_pct']}%) |",
        f"| 제어 사이클 지연 (중앙값 / p95 / 최대) | {L['median']} / {L['p95']} / {L['max']} ms |",
        f"| 사이클 주기 (중앙값 / p95, 목표 100 ms) | {s['cycle_period_ms']['median']} / {s['cycle_period_ms']['p95']} ms |",
        f"| 2초 이상 명령 공백 (fail-safe 진입) | {s['failsafe_gaps_over_2s']}회 (최대 공백 {s['max_gap_ms']} ms) |",
        f"| 가동률 (uptime) | {s['uptime_pct']}% |",
        f"| 신호 충돌 (보행 중 차량 녹색) | {s['interlock_violations']}건 |",
        f"| 목표 'LED 지연 ≤ 2.0 s' (사이클 지연 최대값 기준) | {'달성' if s['led_target_met_by_step_latency'] else '미달'} |",
    ]
    if "ai_live" in s:
        A, R = s["ai_live"], s["rule_live"]
        md += ["", "## 실시간 시험 결과 (하드웨어 연결 상태, AI가 LED 제어 / Rule은 섀도)", "",
               "| | AI | Rule (섀도) | Fixed 20 s |", "|---|---|---|---|",
               f"| 초기 보호 부족 | {A['insufficient']}/{A['n']} ({A['insufficient_pct']}%) | {R['insufficient']}/{R['n']} ({R['insufficient_pct']}%) | {s['fixed_live']['insufficient']}/{A['n']} |",
               f"| 평균 불필요 적색 (s) | {A['mean_unnecessary_red_s']} | {R['mean_unnecessary_red_s']} | |",
               f"| 시험당 연장 횟수 | {A['extensions_per_trial']} | {R['extensions_per_trial']} | 0 |",
               f"| Safety Override 횟수 | {A['overrides']} | {R['overrides']} | {s['fixed_live']['overrides']} |",
               f"| 그룹 평균 예측 오차 (s) | {A['mean_mae_s']} | {R['mean_mae_s']} | |",
               "", f"시간당: AI 미탐(초기 부족) {s['per_hour']['ai_misses_per_h']}회, Override {s['per_hour']['ai_overrides_per_h']}회, 요청 오류 {s['per_hour']['request_errors_per_h']}회",
               "", "※ 시나리오를 일부러 어렵게 섞은 소수 시험입니다. V1 6,000회 비교 결과와 합치거나 대체하지 마세요."]
    if "led_video_latency_ms" in s:
        v = s["led_video_latency_ms"]
        md += ["", f"슬로모션 영상 교차 확인: LED 변화 − 터미널 표시 시각 중앙값 {v['median']} ms (범위 {v['min']}~{v['max']} ms, n={v['n']}, 해상도 ±{v['resolution_ms']} ms)"]
    (out / "summary.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print("\n".join(md))
    print(f"\n[saved] {out}")


if __name__ == "__main__":
    main()
