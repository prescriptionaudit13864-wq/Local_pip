"""How many GPUs for 500 or 1,000 doctors, and how should requests be spread over them?

We have one GPU, so multi-GPU behaviour is *simulated*, calibrated on what that GPU measured (the approach of Vidur,
Agrawal et al., MLSys 2024: a simulator fitted on single-device profiles, then checked against measured runs).

Model of one GPU (vLLM continuous batching = a processor-sharing server whose total speed depends on how many requests
are running at once):
  * each request has a *work* w (seconds it takes alone on an idle GPU; measured per request kind and section)
  * with n requests running, the GPU completes work at total rate S(n) = Smax * n / (n + K)  (n requests share it
    equally); Smax and K are fitted on the measured open-loop sweep (benchmark.population_load)
  * at most `slots` requests run at once on the audit server per GPU (AUDIT_CONCURRENCY, 16); the rest wait in FIFO

Workload: prescriptions arrive as a Poisson process (rate from the doctor population); each one is a doctor writing
sections with lognormal think time; per section a layer-1 check then a layer-2 check, then a final check (same as
the load test). Routing policies compared when there are several GPUs:
  random       pick any GPU
  round_robin  next GPU in turn (what a plain load balancer / Kubernetes Service does)
  least_loaded GPU with the fewest requests in progress (join-shortest-queue; vLLM production-stack, llm-d)
  sticky       a whole prescription stays on one GPU (session affinity: reuses that doctor's cached prefix, Preble /
               SGLang router idea); falls back to least_loaded if its GPU is down
Output: p50/p95/p99 wait per section, final-check wait, share of sections answered within the SLO, GPU utilisation.

    python -m benchmark.capacity_sim calibrate benchmark/results/population      # fit Smax, K, work per kind
    python -m benchmark.capacity_sim validate  benchmark/results/population      # simulated vs measured, 1 GPU
    python -m benchmark.capacity_sim plan --out docs/scalability/population_plan.json
"""

from __future__ import annotations

import argparse
import heapq
import json
import math
import random
import statistics
from pathlib import Path

CAL = Path("docs/scalability/sim_calibration.json")
SECTIONS = ["chiefComplaints", "pastHistory", "investigations", "diagnosis", "rx", "advice"]


# ----------------------------------------------------------------------------------------------- measured data
def load_runs(folder: Path, prefix: str = "open_") -> list[dict]:
    runs = []
    for f in sorted(folder.glob(f"{prefix}*.json")):
        r = json.loads(f.read_text(encoding="utf-8"))
        r["file"] = f.name
        runs.append(r)
    return runs


def pct(xs: list[float], q: float) -> float:
    xs = sorted(xs)
    if not xs:
        return float("nan")
    k = (len(xs) - 1) * q
    lo, hi = math.floor(k), math.ceil(k)
    return xs[lo] + (xs[hi] - xs[lo]) * (k - lo)


def run_summary(r: dict) -> dict:
    window = r["t_last_start"] - r["t_begin"]
    reqs = [q for s in r["sessions"] for q in s["requests"]]
    sec = [q["result_s"] for q in reqs if q["kind"] == "section" and "result_s" in q]
    rev = [q["result_s"] for q in reqs if q["kind"] == "review" and "result_s" in q]
    both = []                                  # what the doctor waits for one section: layer 1 + layer 2
    for s in r["sessions"]:
        rq = s["requests"]
        for a, b in zip(rq, rq[1:]):
            if a["kind"] == "section" and b["kind"] == "review" and a["section"] == b["section"]:
                both.append(a.get("result_s", 0) + b.get("result_s", 0))
    fin = [q["result_s"] for q in reqs if q["kind"] == "final" and "result_s" in q]
    first = [q.get("first_s", 0) for q in reqs]
    s_rows = [x for x in r["samples"] if "power_w" in x]
    span = (r["t_end"] - r["t_begin"]) or 1
    return {
        "label": r["label"], "rx": len(r["sessions"]), "offered_rx_per_min": round(len(r["sessions"]) / window * 60, 2)
        if window > 0 else None, "requests": len(reqs),
        "not_ok": sum(q.get("outcome") != "ok" for q in reqs),
        "outcomes": {o: sum(q.get("outcome") == o for q in reqs) for o in {q.get("outcome") for q in reqs}},
        "l1_p50": pct(sec, .5), "l1_p95": pct(sec, .95), "l1_p99": pct(sec, .99),
        "l2_p50": pct(rev, .5), "l2_p95": pct(rev, .95),
        "section_p50": pct(both, .5), "section_p95": pct(both, .95), "section_p99": pct(both, .99),
        "final_p50": pct(fin, .5), "final_p95": pct(fin, .95), "final_max": max(fin) if fin else float("nan"),
        "first_reply_max": max(first) if first else float("nan"),
        "first_reply_le4": sum(f <= 4.5 for f in first) / len(first) if first else float("nan"),
        "pending_share": sum(bool(q.get("pending")) for q in reqs) / len(reqs) if reqs else float("nan"),
        "slo10_share": sum(b <= 10 for b in both) / len(both) if both else float("nan"),
        "running_mean": statistics.mean([x.get("num_requests_running", 0) for x in r["samples"]] or [0]),
        "waiting_max": max([x.get("num_requests_waiting", 0) for x in r["samples"]] or [0]),
        "kv_max": max([x.get("kv_cache_usage_perc", 0) for x in r["samples"]] or [0]),
        "preemptions": (r["samples"][-1].get("num_preemptions_total", 0) - r["samples"][0].get("num_preemptions_total", 0))
        if r["samples"] else 0,
        "prefix_hit": _ratio(r["samples"], "prefix_cache_hits_total", "prefix_cache_queries_total"),
        "power_mean": statistics.mean([x["power_w"] for x in s_rows]) if s_rows else float("nan"),
        "power_max": max([x["power_w"] for x in s_rows]) if s_rows else float("nan"),
        "energy_wh": sum(x["power_w"] for x in s_rows) * 2 / 3600 if s_rows else float("nan"),
        "wall_s": span,
        "completed_rx_per_min": len(r["sessions"]) / span * 60,
    }


def _ratio(samples: list[dict], a: str, b: str) -> float:
    if len(samples) < 2:
        return float("nan")
    da = samples[-1].get(a, 0) - samples[0].get(a, 0)
    db = samples[-1].get(b, 0) - samples[0].get(b, 0)
    return da / db if db else float("nan")


def boot_ci(sessions: list[dict], stat, n: int = 1000, seed: int = 1) -> tuple[float, float]:
    """95% CI by resampling whole prescriptions (cluster bootstrap: requests of one prescription are correlated)."""
    rng = random.Random(seed)
    vals = []
    for _ in range(n):
        smp = [sessions[rng.randrange(len(sessions))] for _ in sessions]
        v = stat(smp)
        if not math.isnan(v):
            vals.append(v)
    return (pct(vals, .025), pct(vals, .975)) if vals else (float("nan"), float("nan"))


# ----------------------------------------------------------------------------------------------- simulator
class Sim:
    def __init__(self, gpus: int, policy: str, cal: dict, rate_per_min: float, minutes: float, think_med: float,
                 seed: int, slots: int = 16, down_at: float | None = None, affinity_gain: float = 0.0,
                 shed_l2_above: int | None = None, mix: list | None = None) -> None:
        self.g, self.policy, self.cal = gpus, policy, cal
        self.rate, self.minutes, self.think = rate_per_min, minutes, think_med
        self.rng = random.Random(seed)
        self.slots = slots
        self.down_at = down_at                      # seconds: GPU 0 fails at this time (failover test)
        self.affinity_gain = affinity_gain           # share of work saved when the prescription stays on one GPU
        self.shed_l2_above = shed_l2_above           # graceful degradation: skip layer 2 when this many wait
        self.mix = mix or cal.get("mix") or [SECTIONS]  # section lists of real prescriptions (measured mix)
        self.ev: list = []
        self.seq = 0
        self.t = 0.0
        self.run = [dict() for _ in range(gpus)]     # gpu -> {req_id: remaining work}
        self.queue = [[] for _ in range(gpus)]
        self.last = [0.0] * gpus
        self.busy = [0.0] * gpus
        self.alive = [True] * gpus
        self.rr = 0
        self.req = {}
        self.out = {"section": [], "final": [], "shed": 0, "l1": []}

    def push(self, t, kind, *data):
        self.seq += 1
        heapq.heappush(self.ev, (t, self.seq, kind, data))

    def speed(self, n: int) -> float:
        return self.cal["smax"] * n / (n + self.cal["k"]) if n else 0.0

    def advance(self, gi: int) -> None:
        dt = self.t - self.last[gi]
        n = len(self.run[gi])
        if n and dt > 0:
            each = self.speed(n) / n * dt
            for rid in self.run[gi]:
                self.run[gi][rid] -= each
            self.busy[gi] += dt
        self.last[gi] = self.t

    def schedule_next(self, gi: int) -> None:
        n = len(self.run[gi])
        if not n:
            return
        rid, rem = min(self.run[gi].items(), key=lambda kv: kv[1])
        self.push(self.t + max(rem, 0) / (self.speed(n) / n), "done", gi, rid, self.seq)

    def pick(self, sess: dict) -> int:
        alive = [i for i in range(self.g) if self.alive[i]]
        load = lambda i: len(self.run[i]) + len(self.queue[i])  # noqa: E731
        if self.policy == "random":
            return self.rng.choice(alive)
        if self.policy == "round_robin":
            for _ in range(self.g):
                self.rr = (self.rr + 1) % self.g
                if self.alive[self.rr]:
                    return self.rr
        if self.policy == "sticky" and sess.get("gpu") is not None and self.alive[sess["gpu"]]:
            return sess["gpu"]
        gi = min(alive, key=lambda i: (load(i), self.rng.random()))
        if self.policy == "sticky":
            sess["gpu"] = gi
        return gi

    def submit(self, sess: dict, kind: str, section: str) -> None:
        gi = self.pick(sess)
        samples = self.cal.get("work_samples", {}).get(f"{kind}:{section}")
        # a measured isolated time of this kind of request (keeps the real spread), else the median
        w = self.rng.choice(samples) if samples else self.cal["work"].get(f"{kind}:{section}", self.cal["work"][kind])
        if self.policy == "sticky" and sess.get("n_req", 0) > 0:
            w *= 1 - self.affinity_gain
        sess["n_req"] = sess.get("n_req", 0) + 1
        self.seq += 1
        rid = self.seq
        self.req[rid] = {"sess": sess, "kind": kind, "section": section, "t0": self.t, "gpu": gi, "w": w}
        self.advance(gi)
        if len(self.run[gi]) < self.slots:
            self.run[gi][rid] = w
            self.schedule_next(gi)
        else:
            self.queue[gi].append(rid)

    def start_section(self, sess: dict) -> None:
        if sess["i"] < len(sess["sections"]):
            sess["cur"] = {"start": self.t}
            self.submit(sess, "section", sess["sections"][sess["i"]])
        else:
            sess["final_start"] = self.t
            self.submit(sess, "final", "final")

    def simulate(self) -> dict:
        t = 0.0
        end = self.minutes * 60
        while True:
            t += self.rng.expovariate(self.rate / 60)
            if t > end:
                break
            secs = list(self.rng.choice(self.mix))
            self.push(t + self.rng.lognormvariate(math.log(self.think), .6), "think", {"sections": secs, "i": 0})
        if self.down_at is not None:
            self.push(self.down_at, "fail", 0)
        while self.ev:
            self.t, _s, kind, data = heapq.heappop(self.ev)
            if kind == "think":
                self.start_section(data[0])
            elif kind == "fail":
                gi = data[0]
                self.advance(gi)
                self.alive[gi] = False
                moved = list(self.run[gi]) + self.queue[gi]   # in-flight requests are retried elsewhere
                self.run[gi], self.queue[gi] = {}, []
                for rid in moved:
                    r = self.req.pop(rid)
                    self.submit(r["sess"], r["kind"], r["section"])
            elif kind == "done":
                gi, rid, stamp = data
                if rid not in self.run[gi]:
                    continue
                self.advance(gi)
                if self.run[gi][rid] > 1e-9:          # stale event; a newer one is scheduled
                    self.schedule_next(gi)
                    continue
                del self.run[gi][rid]
                if self.queue[gi]:
                    nxt = self.queue[gi].pop(0)
                    self.run[gi][nxt] = self.req[nxt]["w"]
                self.schedule_next(gi)
                r = self.req.pop(rid)
                sess = r["sess"]
                if r["kind"] == "section":
                    self.out["l1"].append(self.t - r["t0"])
                    waiting = sum(len(q) for q in self.queue)
                    if self.shed_l2_above is not None and waiting > self.shed_l2_above:
                        self.out["shed"] += 1
                        self.out["section"].append(self.t - sess["cur"]["start"])
                        sess["i"] += 1
                        self.push(self.t + self.rng.lognormvariate(math.log(self.think), .6), "think", sess)
                    else:
                        self.submit(sess, "review", r["section"])
                elif r["kind"] == "review":
                    self.out["section"].append(self.t - sess["cur"]["start"])
                    sess["i"] += 1
                    nxt_think = self.think if sess["i"] < len(sess["sections"]) else self.think / 2
                    self.push(self.t + self.rng.lognormvariate(math.log(nxt_think), .6), "think", sess)
                else:
                    self.out["final"].append(self.t - sess["final_start"])
        span = max(self.t, 1)
        sec = self.out["section"]
        return {"gpus": self.g, "policy": self.policy, "rate_per_min": self.rate,
                "section_p50": pct(sec, .5), "section_p95": pct(sec, .95), "section_p99": pct(sec, .99),
                "l1_p50": pct(self.out["l1"], .5), "l1_p95": pct(self.out["l1"], .95),
                "final_p50": pct(self.out["final"], .5), "final_p95": pct(self.out["final"], .95),
                "slo10_share": sum(x <= 10 for x in sec) / len(sec) if sec else float("nan"),
                "util": [round(b / span, 2) for b in self.busy], "l2_shed": self.out["shed"],
                "sections": len(sec)}


# ----------------------------------------------------------------------------------------------- calibration
def calibrate(folder: Path) -> dict:
    runs = load_runs(folder)
    low = min(runs, key=lambda r: len(r["sessions"]) / max(1, r["t_last_start"] - r["t_begin"]))
    reqs = [q for s in low["sessions"] for q in s["requests"] if q.get("outcome") == "ok"]
    work: dict = {}
    samples: dict = {}
    for kind in ("section", "review", "final"):
        xs = [q["result_s"] for q in reqs if q["kind"] == kind]
        work[kind] = statistics.median(xs)
        for sec in SECTIONS + ["final"]:
            ys = [q["result_s"] for q in reqs if q["kind"] == kind and q["section"] == sec]
            if len(ys) >= 3:
                work[f"{kind}:{sec}"] = statistics.median(ys)
                samples[f"{kind}:{sec}"] = ys
    # Fit S(n) = smax n/(n+k). Little's law per run: n = requests in progress = total latency / wall time;
    # service rate = (isolated work completed) / wall time.
    best = None
    pts = []
    for r in runs:
        win = [q for s in r["sessions"] for q in s["requests"] if q.get("outcome") == "ok"]
        tot_lat = sum(q["result_s"] for q in win)
        wall = r["t_end"] - r["t_begin"]
        n = tot_lat / wall
        done = sum(work.get(f"{q['kind']}:{q['section']}", work[q["kind"]]) for q in win) / wall
        pts.append((n, done))
    for smax in [x / 20 for x in range(20, 400)]:
        for k in [x / 4 for x in range(0, 160)]:
            err = sum((smax * n / (n + k) - y) ** 2 for n, y in pts if n > 0)
            if best is None or err < best[0]:
                best = (err, smax, k)
    mix = [[q["section"] for q in s["requests"] if q["kind"] == "section"] for r in runs for s in r["sessions"]]
    cal = {"smax": best[1], "k": best[2], "work": work, "work_samples": samples, "points": pts, "mix": mix,
           "source_runs": [r["file"] for r in runs], "fit": "littles-law"}
    return cal


def fit_by_simulation(folder: Path, cal: dict, train: list[str], think: float) -> dict:
    """Refine (smax, k) so simulated section-wait median and 95th percentile match the measured TRAIN levels
    (least squares on log waits); the other levels are kept back to test the simulator."""
    runs = [r for r in load_runs(folder) if r["label"] in train]
    meas = [(run_summary(r)["offered_rx_per_min"], run_summary(r)["section_p50"], run_summary(r)["section_p95"],
             run_summary(r)["final_p50"]) for r in runs]
    best = None
    for smax in [cal["smax"] * f for f in (0.8, 0.9, 1.0, 1.1, 1.25, 1.4, 1.6, 1.8, 2.0, 2.3)]:
        for k in [cal["k"] * f for f in (0.25, 0.4, 0.6, 0.8, 1.0, 1.3, 1.6)]:
            c = dict(cal, smax=smax, k=k)
            err = 0.0
            for rate, p50, p95, f50 in meas:
                sims = [Sim(1, "least_loaded", c, rate, 5, think, seed).simulate() for seed in range(3)]
                for key, m in (("section_p50", p50), ("section_p95", p95), ("final_p50", f50)):
                    v = statistics.mean(x[key] for x in sims)
                    err += (math.log(max(v, .05)) - math.log(max(m, .05))) ** 2
            if best is None or err < best[0]:
                best = (err, smax, k)
    return dict(cal, smax=best[1], k=best[2], fit="simulation", fit_levels=train, fit_error=best[0])


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["calibrate", "validate", "plan", "summary"])
    ap.add_argument("--train", nargs="*", default=[], help="levels to fit on by simulation (others are held out)")
    ap.add_argument("folder", nargs="?", type=Path, default=Path("benchmark/results/population"))
    ap.add_argument("--think", type=float, default=10.0)
    ap.add_argument("--out", type=Path, default=Path("docs/scalability/population_plan.json"))
    a = ap.parse_args()
    if a.cmd == "summary":
        rows = [run_summary(r) for r in load_runs(a.folder, "")]
        print(json.dumps(rows, indent=1, default=float))
        return
    if a.cmd == "calibrate":
        cal = calibrate(a.folder)
        if a.train:
            cal = fit_by_simulation(a.folder, cal, a.train, a.think)
        CAL.write_text(json.dumps(cal, indent=1), encoding="utf-8")
        print(json.dumps({k: cal[k] for k in ("smax", "k")}), "points", [(round(n, 1), round(y, 2)) for n, y in cal["points"]])
        return
    cal = json.loads(CAL.read_text(encoding="utf-8"))
    if a.cmd == "validate":
        rows = []
        for r in load_runs(a.folder):
            m = run_summary(r)
            sims = [Sim(1, "least_loaded", cal, m["offered_rx_per_min"], 5, a.think, seed).simulate() for seed in range(5)]
            s = {k: statistics.mean(x[k] for x in sims) for k in ("section_p50", "section_p95", "final_p50", "slo10_share")}
            rows.append({"label": m["label"], "rate": m["offered_rx_per_min"], "held_out": m["label"] not in cal.get("fit_levels", []),
                         **{f"meas_{k}": m[k] for k in s}, **{f"sim_{k}": v for k, v in s.items()}})
            print(f"{'held-out' if rows[-1]['held_out'] else 'fitted  '} {m['label']:>22} rate {m['offered_rx_per_min']:5.1f} | section p50 meas {m['section_p50']:5.1f} sim "
                  f"{s['section_p50']:5.1f} | p95 meas {m['section_p95']:5.1f} sim {s['section_p95']:5.1f} | final p50 "
                  f"meas {m['final_p50']:5.1f} sim {s['final_p50']:5.1f}")
        Path("docs/scalability/sim_validation.json").write_text(json.dumps(rows, indent=1), encoding="utf-8")
        return
    # plan: for each population scenario, the fewest GPUs that keep >= 95% of sections within 10 s (goodput SLO),
    # per routing policy; then N+1: that number plus one spare, with one GPU failing mid-peak.
    sc = json.loads(Path("docs/scalability/population_scenarios.json").read_text(encoding="utf-8"))["peak_rx_per_min"]
    minutes, seeds = 10, 2
    out = {"scenarios": {}, "settings": {"minutes": minutes, "seeds": seeds, "slo": "95% of sections within 10 s",
                                         "smax": cal["smax"], "k": cal["k"]}}

    def run(g, pol, rate, **kw):
        sims = [Sim(g, pol, cal, rate, minutes, a.think, seed, **kw).simulate() for seed in range(seeds)]
        return {k: statistics.mean(x[k] for x in sims) for k in
                ("section_p50", "section_p95", "section_p99", "final_p95", "slo10_share")} | {
                "util_mean": statistics.mean(statistics.mean(x["util"]) for x in sims)}

    for name, rate in sc.items():
        rows = {}
        for pol in ("round_robin", "least_loaded", "sticky"):
            g = max(1, math.floor(rate / 17.1 * 0.8))
            while True:
                r = run(g, pol, rate)
                if r["slo10_share"] >= 0.95:
                    rows[pol] = {"gpus": g, **r}
                    break
                g += 1
        need = min(v["gpus"] for v in rows.values())
        spare = need + 1
        fail = run(spare, "least_loaded", rate, down_at=minutes * 60 / 2)
        cmp = {pol: run(need, pol, rate) for pol in ("random", "round_robin", "least_loaded", "sticky")}
        out["scenarios"][name] = {"rate_per_min": rate, "min_gpus_by_policy": rows, "gpus_needed": need,
                                  "gpus_with_spare": spare, "failover_one_gpu_down": fail, "policies_at_need": cmp}
        print(name, rate, "needs", need, "GPUs;", {p: v["gpus"] for p, v in rows.items()},
              "| N+1 with one failing: within 10 s", round(fail["slo10_share"] * 100, 1), "%", flush=True)
    a.out.write_text(json.dumps(out, indent=1), encoding="utf-8")
    print("wrote", a.out)


if __name__ == "__main__":
    main()
