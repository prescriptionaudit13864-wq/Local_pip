"""What if 500 or 1,000 doctors use PrescribeX? Open-loop load test of the audit server on vLLM.

Earlier tests (vllm_load_test, pilot_simulation) were *closed-loop*: a fixed group of N doctors, each waiting for an
answer before sending the next request. A closed loop slows its own senders when the server slows down, so it hides
queueing delay ("coordinated omission", Schroeder et al., NSDI 2006). A real population of doctors does not wait for
each other: new patients keep arriving. This script therefore offers prescriptions at a fixed *arrival rate*
(Poisson process; the sum of many independent doctors' patient streams tends to Poisson, Palm-Khintchine theorem),
whatever the server's state.

Each prescription is one simulated doctor writing one synthetic prescription (pilot_simulation.make_critical: team-
written cases with planted errors, no patient data) section by section, exactly as the app does:
  POST /audit/section?wait=4  (layer 1, fast check)  -> if 202 pending, GET /audit/result/<job> every 2 s
  POST /audit/review?wait=4   (layer 2, clinical reviewer), same polling
  think time between sections (lognormal)
  POST /audit?wait=4          (final check), same polling
The app's own give-up limits are applied (section 45 s, review 60 s, final 120 s) and counted as SLO misses.

Modes
  open   --rates 4 8 12 ... --minutes 5    prescriptions started per minute (Poisson), one level after another
  closed --doctors 30 --minutes 5          N doctors, each writing prescriptions back to back (the old test shape)
  burst  --burst 120 --minutes 3           N prescriptions all started within the first minute (overload)

Only sessions that *start* inside the measurement window count; the script then drains (waits for them to finish).
A sampler records vLLM /metrics (running, waiting, KV-cache use, preemptions, prefix-cache hits) and nvidia-smi
(power, utilisation, memory) every 2 s. Output: one JSON file per run with every request and every sample.

    python -m benchmark.population_load open --rates 4 8 12 16 20 24 --minutes 5 --out benchmark/results/population
"""

from __future__ import annotations

import argparse
import json
import math
import random
import re
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from datetime import date, datetime
from pathlib import Path

_args, sys.argv[1:] = sys.argv[1:], []
from benchmark.live_suite import ORDER  # noqa: E402
from benchmark.pilot_simulation import make_critical  # noqa: E402

sys.argv[1:] = _args

APP_LIMIT_S = {"section": 45.0, "review": 60.0, "final": 120.0}   # prescribex-app/src/App.jsx CHECK_TIME_LIMIT_MS
WAIT_S = 4                                                         # App.jsx CHECK_WAIT_SECONDS
METRICS = ("vllm:num_requests_running", "vllm:num_requests_waiting", "vllm:kv_cache_usage_perc",
           "vllm:num_preemptions_total", "vllm:prefix_cache_hits_total", "vllm:prefix_cache_queries_total",
           "vllm:prompt_tokens_total", "vllm:generation_tokens_total")


def _http(method: str, url: str, body: dict | None = None, timeout: float = 30.0) -> tuple[int, dict]:
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(url, data, {"Content-Type": "application/json"}, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8") or "{}")
    except urllib.error.HTTPError as exc:
        try:
            return exc.code, json.loads(exc.read().decode("utf-8") or "{}")
        except ValueError:
            return exc.code, {}


def check(base: str, kind: str, payload: dict) -> dict:
    """One check the way the app makes it. Returns first-reply time, result time, outcome."""
    path = {"section": "/audit/section", "review": "/audit/review", "final": "/audit"}[kind]
    t0 = time.perf_counter()
    out: dict = {"kind": kind, "t0": time.time()}
    try:
        status, body = _http("POST", f"{base}{path}?wait={WAIT_S}", payload, timeout=20)
        out["first_s"] = round(time.perf_counter() - t0, 3)
        out["pending"] = status == 202
        while status == 202 and body.get("pending"):
            if time.perf_counter() - t0 > APP_LIMIT_S[kind]:
                out.update(outcome="too_slow", result_s=round(time.perf_counter() - t0, 3))
                return out
            time.sleep(float(body.get("retry_after_seconds") or 2))
            status, body = _http("GET", f"{base}{body['result_url']}", timeout=20)
        out["result_s"] = round(time.perf_counter() - t0, 3)
        if body.get("unavailable"):
            out["outcome"] = "unavailable"
        elif status == 200 and body.get("success", True):
            out["outcome"] = "ok"
            if kind == "section":
                out["texts"] = [str(a.get("why", "")) for a in (body.get("live_audit") or {}).get("findings") or []]
        else:
            out["outcome"] = f"http_{status}"
    except Exception as exc:  # noqa: BLE001 - every failure is counted
        out.update(outcome=f"error:{type(exc).__name__}", result_s=round(time.perf_counter() - t0, 3))
        out.setdefault("first_s", out["result_s"])
    return out


def session(base: str, rx: dict, sid: int, think_med: float, rng: random.Random, sink: list, lock) -> None:
    """One doctor writes one prescription."""
    patient = {"id": 880000000 + sid, "serial": f"LOADTEST-{sid}", "name": f"Load {sid}", "gender": rx["sex"],
               "dob": date(date.today().year - rx["age"], 1, 1).isoformat(), "ageValue": rx["age"], "ageUnit": "years"}
    visit: dict = {"id": int(time.time() * 1000)}   # the app uses Date.now(): the pipeline reads the visit date from it
    started = time.time()
    rows = []
    for section, key in ORDER:
        if not rx.get(key):
            continue
        time.sleep(min(120.0, rng.lognormvariate(math.log(think_med), 0.6)))   # the doctor writes this section
        value = rx[key]
        visit[key] = value if key == "rxList" else [{"id": i + 1, "text": t} for i, t in enumerate(value)]
        payload = {"patient": patient, "visit": dict(visit), "section": section, "revision": 1}
        r1 = check(base, "section", payload)
        r2 = check(base, "review", {**payload, "layer1": r1.pop("texts", [])})
        for r in (r1, r2):
            r["section"] = section
            rows.append(r)
    time.sleep(min(60.0, rng.lognormvariate(math.log(think_med / 2), 0.6)))      # the doctor presses "AI Audit"
    final = check(base, "final", {"patient": patient, "visit": visit, "history": [], "live_audits": {}})
    final["section"] = "final"
    rows.append(final)
    with lock:
        sink.append({"sid": sid, "start": started, "end": time.time(), "requests": rows})


class Sampler(threading.Thread):
    """vLLM Prometheus metrics + nvidia-smi every `every` seconds."""

    def __init__(self, vllm: str, every: float = 2.0) -> None:
        super().__init__(daemon=True)
        self.vllm, self.every, self.rows, self.stop = vllm, every, [], threading.Event()

    def run(self) -> None:
        q = ["nvidia-smi", "--query-gpu=utilization.gpu,memory.used,power.draw,clocks.gr",
             "--format=csv,noheader,nounits"]
        while not self.stop.is_set():
            row: dict = {"t": time.time()}
            try:
                text = urllib.request.urlopen(self.vllm + "/metrics", timeout=5).read().decode("utf-8")
                for name in METRICS:
                    vals = [float(m.group(1)) for m in re.finditer(rf"^{re.escape(name)}{{[^}}]*}} ([0-9.e+-]+)$",
                                                                     text, re.M)]
                    if vals:
                        row[name.split(":", 1)[1]] = sum(vals)
            except Exception:  # noqa: BLE001 - a missed sample is fine
                pass
            try:
                u, m, p, c = (float(x) for x in subprocess.check_output(q, text=True, timeout=5).strip().split(","))
                row.update(gpu_util=u, gpu_mem_mib=m, power_w=p, clock_mhz=c)
            except Exception:  # noqa: BLE001
                pass
            self.rows.append(row)
            self.stop.wait(self.every)


def run_level(base: str, vllm: str, label: str, starts: list[float], rxs: list[dict], think_med: float,
              seed: int, closed_doctors: int = 0, minutes: float = 0) -> dict:
    """starts = session start offsets in seconds (open/burst). closed_doctors > 0 = closed loop for `minutes`."""
    sink: list = []
    lock = threading.Lock()
    rng = random.Random(seed)
    sampler = Sampler(vllm)
    sampler.start()
    t_begin = time.time()
    threads = []
    sid0 = int(t_begin) % 100000 * 1000
    if closed_doctors:
        stop_at = t_begin + minutes * 60

        def doctor(d: int) -> None:
            local = random.Random(seed * 1000 + d)
            n = 0
            time.sleep(d * 1.0)                                  # doctors open the app one after another
            while time.time() < stop_at:
                session(base, rxs[(d * 37 + n) % len(rxs)], sid0 + d * 100 + n, think_med, local, sink, lock)
                n += 1
        threads = [threading.Thread(target=doctor, args=(d,), daemon=True) for d in range(closed_doctors)]
        for t in threads:
            t.start()
    else:
        for i, off in enumerate(starts):
            delay = t_begin + off - time.time()
            if delay > 0:
                time.sleep(delay)
            t = threading.Thread(target=session, args=(base, rxs[i % len(rxs)], sid0 + i, think_med,
                                                       random.Random(rng.random()), sink, lock), daemon=True)
            t.start()
            threads.append(t)
    t_last_start = time.time()
    for t in threads:
        t.join(timeout=1800)
    t_end = time.time()
    sampler.stop.set()
    sampler.join()
    return {"label": label, "began": datetime.fromtimestamp(t_begin).isoformat(timespec="seconds"),
            "t_begin": t_begin, "t_last_start": t_last_start, "t_end": t_end, "offered_sessions": len(starts) or None,
            "closed_doctors": closed_doctors or None, "think_median_s": think_med,
            "sessions": sink, "samples": sampler.rows}


def poisson_starts(rate_per_min: float, minutes: float, rng: random.Random) -> list[float]:
    out, t = [], 0.0
    while True:
        t += rng.expovariate(rate_per_min / 60.0)
        if t > minutes * 60:
            return out
        out.append(t)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("mode", choices=["open", "closed", "burst"])
    ap.add_argument("--server", default="http://127.0.0.1:8765")
    ap.add_argument("--vllm", default="http://127.0.0.1:8000")
    ap.add_argument("--rates", type=float, nargs="+", default=[4, 8, 12, 16, 20, 24], help="prescriptions / min")
    ap.add_argument("--doctors", type=int, nargs="+", default=[30])
    ap.add_argument("--burst", type=int, default=120, help="prescriptions started within the first minute")
    ap.add_argument("--minutes", type=float, default=5.0, help="measurement window per level")
    ap.add_argument("--think", type=float, default=10.0, help="median seconds a doctor spends writing one section")
    ap.add_argument("--reps", type=int, default=1)
    ap.add_argument("--seed", type=int, default=2026)
    ap.add_argument("--rest", type=float, default=30.0, help="seconds idle between levels")
    ap.add_argument("--out", type=Path, default=Path("benchmark/results/population"))
    ap.add_argument("--tag", default="", help="added to the run label, e.g. shed")
    a = ap.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    health = _http("GET", a.server + "/health")[1]
    print("server:", health.get("provider"), health.get("model_version"), flush=True)
    rxs = make_critical(n=400, seed=a.seed)
    rng = random.Random(a.seed)
    plan = []
    for rep in range(a.reps):
        if a.mode == "open":
            plan += [(f"open_{r:g}pm_rep{rep + 1}", poisson_starts(r, a.minutes, rng), 0) for r in a.rates]
        elif a.mode == "burst":
            plan.append((f"burst_{a.burst}_rep{rep + 1}", sorted(rng.uniform(0, 60) for _ in range(a.burst)), 0))
        else:
            plan += [(f"closed_{d}doc_rep{rep + 1}", [], d) for d in a.doctors]
    if a.tag:
        plan = [(label.replace("_rep", f"_{a.tag}_rep"), starts, docs) for label, starts, docs in plan]
    for label, starts, docs in plan:
        print(f"{datetime.now():%H:%M:%S} start {label}: {len(starts) or str(docs) + ' doctors'}", flush=True)
        res = run_level(a.server, a.vllm, label, starts, rxs, a.think, a.seed, docs, a.minutes)
        res.update(mode=a.mode, server=a.server, model_version=health.get("model_version"))
        (a.out / f"{label}.json").write_text(json.dumps(res), encoding="utf-8")
        reqs = [r for s in res["sessions"] for r in s["requests"]]
        bad = sum(r.get("outcome") != "ok" for r in reqs)
        sec = sorted(r["result_s"] for r in reqs if r["kind"] == "section" and "result_s" in r)
        p = (lambda q: sec[min(len(sec) - 1, int(q * (len(sec) - 1)))] if sec else float("nan"))
        print(f"{datetime.now():%H:%M:%S} done  {label}: {len(res['sessions'])} Rx, {len(reqs)} requests, "
              f"not ok {bad}, layer-1 p50 {p(.5):.1f}s p95 {p(.95):.1f}s, wall {res['t_end'] - res['t_begin']:.0f}s",
              flush=True)
        time.sleep(a.rest)


if __name__ == "__main__":
    main()
