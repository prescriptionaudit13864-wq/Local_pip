"""Summarise the population load test (benchmark.population_load) into one JSON + Markdown tables with 95% CIs.

    python -m benchmark.population_report benchmark/results/population
writes docs/scalability/population_results.json (or the path given second) and prints the tables used in docs/scalability/population_study.md.
CIs: cluster bootstrap over prescriptions (1,000 resamples), because the checks of one prescription are correlated.
"""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path

from benchmark.capacity_sim import boot_ci, load_runs, pct, run_summary


def _section_waits(sessions: list[dict]) -> list[float]:
    out = []
    for s in sessions:
        rq = s["requests"]
        for a, b in zip(rq, rq[1:]):
            if a["kind"] == "section" and b["kind"] == "review" and a["section"] == b["section"]:
                out.append(a.get("result_s", 0) + b.get("result_s", 0))
    return out


def _p95(sessions):
    return pct(_section_waits(sessions), .95)


def _p50(sessions):
    return pct(_section_waits(sessions), .5)


def _slo(sessions):
    w = _section_waits(sessions)
    return sum(x <= 10 for x in w) / len(w) if w else float("nan")


def _final_p95(sessions):
    return pct([q["result_s"] for s in sessions for q in s["requests"] if q["kind"] == "final" and "result_s" in q], .95)


def main() -> None:
    folder = Path(sys.argv[1] if len(sys.argv) > 1 else "benchmark/results/population")
    rows = []
    for r in load_runs(folder, ""):
        m = run_summary(r)
        ss = r["sessions"]
        m["mode"] = r.get("mode")
        m["closed_doctors"] = r.get("closed_doctors")
        m["section_p50_ci"] = boot_ci(ss, _p50)
        m["section_p95_ci"] = boot_ci(ss, _p95)
        m["slo10_ci"] = boot_ci(ss, _slo)
        m["final_p95_ci"] = boot_ci(ss, _final_p95)
        # concurrent doctors writing at the same time (Little's law: prescriptions in progress, time-averaged)
        span = r["t_end"] - r["t_begin"]
        m["doctors_writing_mean"] = sum(s["end"] - s["start"] for s in ss) / span if span else float("nan")
        m["doctors_writing_max"] = _max_overlap(ss)
        rows.append(m)
    out = Path(sys.argv[2] if len(sys.argv) > 2 else "docs/scalability/population_results.json")
    out.write_text(json.dumps(rows, indent=1, default=lambda x: None if isinstance(x, float) and math.isnan(x) else x),
                   encoding="utf-8")
    f = lambda x: "—" if x is None or (isinstance(x, float) and math.isnan(x)) else f"{x:.1f}"  # noqa: E731
    print("| Run | Rx | Rx/min offered | Doctors writing (mean / max) | Section wait median [95% CI] | 95th pct [95% CI] "
          "| Within 10 s [95% CI] | Final check 95th | Not ok | First reply ≤4 s | Power mean/max W | Prefix-cache hit |")
    print("|---|---|---|---|---|---|---|---|---|---|---|---|")
    for m in rows:
        lo, hi = m["section_p50_ci"]
        lo2, hi2 = m["section_p95_ci"]
        lo3, hi3 = m["slo10_ci"]
        print(f"| {m['label']} | {m['rx']} | {f(m['offered_rx_per_min'])} | {f(m['doctors_writing_mean'])} / "
              f"{m['doctors_writing_max']} | {f(m['section_p50'])} [{f(lo)}–{f(hi)}] | {f(m['section_p95'])} "
              f"[{f(lo2)}–{f(hi2)}] | {m['slo10_share'] * 100:.0f}% [{lo3 * 100:.0f}–{hi3 * 100:.0f}] | "
              f"{f(m['final_p95'])} | {m['not_ok']} | {m['first_reply_le4'] * 100:.0f}% | {f(m['power_mean'])}/"
              f"{f(m['power_max'])} | {m['prefix_hit'] * 100:.0f}% |")
    print("wrote", out)


def _max_overlap(sessions: list[dict]) -> int:
    ev = sorted([(s["start"], 1) for s in sessions] + [(s["end"], -1) for s in sessions])
    cur = best = 0
    for _t, d in ev:
        cur += d
        best = max(best, cur)
    return best


if __name__ == "__main__":
    main()
