"""Monitoring for the audit server (plan T04.2): requests, seconds per section, errors, GPU state.

Only counts and timings are kept: never prescription text, patient data or alert wording. Two views:
  GET /metrics  Prometheus text format (scraped by Prometheus/Grafana in the Docker stack, or read by any tool)
  GET /status   one plain HTML page for the team: is it up, how busy, how fast, any errors, per GPU replica

GPU numbers come from each vLLM replica's own /metrics (requests running and waiting, KV-cache use, preemptions) and,
when the audit server runs on the GPU machine, from nvidia-smi (memory, power, utilisation).
"""

from __future__ import annotations

import html
import re
import subprocess
import threading
import time
import urllib.request
from collections import defaultdict, deque
from typing import Any

BUCKETS = (0.5, 1, 2, 4, 6, 8, 10, 15, 20, 30, 45, 60, 120)
KINDS = {"/audit/section": "section", "/audit/review": "review", "/audit": "final"}
VLLM_KEYS = ("vllm:num_requests_running", "vllm:num_requests_waiting", "vllm:kv_cache_usage_perc",
             "vllm:num_preemptions_total")


class Metrics:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.started = time.time()
        self.count: dict[tuple[str, str, str], int] = defaultdict(int)          # (kind, section, outcome)
        self.hist: dict[tuple[str, str], list[int]] = defaultdict(lambda: [0] * (len(BUCKETS) + 1))
        self.sum: dict[tuple[str, str], float] = defaultdict(float)
        self.recent: dict[str, deque] = defaultdict(lambda: deque(maxlen=2000))  # (time, seconds) per kind
        self.pending = 0

    def record(self, path: str, section: str, http_status: int, seconds: float) -> None:
        kind = KINDS.get(path.replace("/api", "", 1), "other")
        section = re.sub(r"[^A-Za-z]", "", section or "all")[:20] or "all"   # a section name, never free text
        outcome = ("ok" if http_status == 200 else "unavailable" if http_status == 503
                   else "bad_request" if http_status == 400 else "error")
        with self.lock:
            self.count[(kind, section, outcome)] += 1
            if http_status == 200:
                h = self.hist[(kind, section)]
                h[next((i for i, b in enumerate(BUCKETS) if seconds <= b), len(BUCKETS))] += 1
                self.sum[(kind, section)] += seconds
                self.recent[kind].append((time.time(), seconds))

    # ------------------------------------------------------------------------------------------------ views
    def prometheus(self, service: Any) -> str:
        out = ["# HELP prescribex_checks_total Checks answered, by kind, section and outcome.",
               "# TYPE prescribex_checks_total counter"]
        with self.lock:
            for (k, s, o), n in sorted(self.count.items()):
                out.append(f'prescribex_checks_total{{kind="{k}",section="{s}",outcome="{o}"}} {n}')
            out += ["# HELP prescribex_check_seconds Seconds to answer a check (successful checks).",
                    "# TYPE prescribex_check_seconds histogram"]
            for (k, s), h in sorted(self.hist.items()):
                acc = 0
                for b, n in zip(BUCKETS, h):
                    acc += n
                    out.append(f'prescribex_check_seconds_bucket{{kind="{k}",section="{s}",le="{b}"}} {acc}')
                acc += h[-1]
                out.append(f'prescribex_check_seconds_bucket{{kind="{k}",section="{s}",le="+Inf"}} {acc}')
                out.append(f'prescribex_check_seconds_sum{{kind="{k}",section="{s}"}} {self.sum[(k, s)]:.3f}')
                out.append(f'prescribex_check_seconds_count{{kind="{k}",section="{s}"}} {acc}')
        out += ["# TYPE prescribex_checks_in_progress gauge", f"prescribex_checks_in_progress {service.inflight}",
                "# TYPE prescribex_reviews_skipped_busy_total counter",
                f"prescribex_reviews_skipped_busy_total {service.shed_reviews}",
                "# TYPE prescribex_uptime_seconds gauge", f"prescribex_uptime_seconds {time.time() - self.started:.0f}"]
        for url, vals in replica_state(service).items():
            for key, val in vals.items():
                if key.startswith("vllm:") and val is not None:
                    name = "prescribex_replica_" + key.split(":", 1)[1]
                    out.append(f'{name}{{replica="{url}"}} {val}')
            out.append(f'prescribex_replica_up{{replica="{url}"}} {1 if vals.get("up") else 0}')
        for key, val in gpu_state().items():
            out.append(f"prescribex_gpu_{key} {val}")
        return "\n".join(out) + "\n"

    def window(self, kind: str, minutes: float = 15) -> dict[str, float]:
        since = time.time() - minutes * 60
        with self.lock:
            xs = sorted(s for t, s in self.recent[kind] if t >= since)
        if not xs:
            return {"n": 0}
        q = lambda p: xs[min(len(xs) - 1, int(p * (len(xs) - 1)))]  # noqa: E731
        return {"n": len(xs), "p50": q(.5), "p95": q(.95), "max": xs[-1], "per_min": len(xs) / minutes}

    def status_page(self, service: Any) -> str:
        health = service.status()
        with self.lock:
            totals = defaultdict(int)
            for (_kind, _sec, o), n in self.count.items():
                totals[o] += n
        rows = "".join(
            f"<tr><td>{k}</td><td>{w.get('n', 0)}</td><td>{w.get('per_min', 0):.1f}</td>"
            f"<td>{_s(w.get('p50'))}</td><td>{_s(w.get('p95'))}</td><td>{_s(w.get('max'))}</td></tr>"
            for k, w in ((k, self.window(k)) for k in ("section", "review", "final")))
        reps = "".join(
            f"<tr><td>{html.escape(u)}</td><td class='{'ok' if v.get('up') else 'bad'}'>{'up' if v.get('up') else 'DOWN'}"
            f"</td><td>{_n(v.get('vllm:num_requests_running'))}</td><td>{_n(v.get('vllm:num_requests_waiting'))}</td>"
            f"<td>{_pct(v.get('vllm:kv_cache_usage_perc'))}</td><td>{_n(v.get('vllm:num_preemptions_total'))}</td></tr>"
            for u, v in replica_state(service).items())
        gpu = gpu_state()
        gpu_line = (f"GPU memory {gpu.get('memory_used_mib', 0):.0f} / {gpu.get('memory_total_mib', 0):.0f} MiB · "
                    f"power {gpu.get('power_watts', 0):.0f} W (limit {gpu.get('power_limit_watts', 0):.0f} W) · "
                    f"busy {gpu.get('utilization_percent', 0):.0f}%") if gpu else "GPU: not visible from this server"
        ok = health.get("ok")
        return f"""<!doctype html><html><head><meta charset="utf-8"><meta http-equiv="refresh" content="10">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>PrescribeX status</title><style>
body{{font:15px Arial,sans-serif;margin:24px;color:#222;background:#fff}}h1{{font-size:22px}}
table{{border-collapse:collapse;margin:8px 0 20px}}td,th{{border-bottom:1px solid #ddd;padding:6px 12px;text-align:left}}
th{{background:#EE5F1D;color:#fff}}.ok{{color:#1b8f5a;font-weight:bold}}.bad{{color:#c0392b;font-weight:bold}}
small{{color:#5f5f5f}}</style></head><body>
<h1>PrescribeX audit server: <span class="{'ok' if ok else 'bad'}">{'UP' if ok else 'PROBLEM'}</span></h1>
<p>Model {html.escape(str(health.get('model_version')))} · provider {html.escape(str(health.get('provider')))} ·
checks in progress {service.inflight} · reviews skipped when busy {service.shed_reviews} ·
up {(time.time() - self.started) / 3600:.1f} h</p>
<p>Since start: {totals['ok']} answered, {totals['unavailable']} "not available", {totals['error']} errors,
{totals['bad_request']} bad requests.</p>
<h2>Last 15 minutes</h2><table><tr><th>Check</th><th>Answered</th><th>Per minute</th><th>Median</th>
<th>95% within</th><th>Slowest</th></tr>{rows}</table>
<h2>Model servers (vLLM)</h2><table><tr><th>Replica</th><th>State</th><th>Running</th><th>Waiting</th>
<th>KV cache used</th><th>Preemptions</th></tr>{reps}</table><p>{gpu_line}</p>
<small>Counts and timings only; no prescription or patient data is kept here. Refreshes every 10 s.
Prometheus: /metrics</small></body></html>"""


def _s(x: Any) -> str:
    return "—" if x is None else f"{x:.1f} s"


def _n(x: Any) -> str:
    return "—" if x is None else f"{x:.0f}"


def _pct(x: Any) -> str:
    return "—" if x is None else f"{x * 100:.0f}%"


_CACHE: dict[str, tuple[float, Any]] = {}


def _cached(key: str, seconds: float, fn):
    hit = _CACHE.get(key)
    if hit and time.time() - hit[0] < seconds:
        return hit[1]
    val = fn()
    _CACHE[key] = (time.time(), val)
    return val


def replica_state(service: Any) -> dict[str, dict[str, Any]]:
    """vLLM /metrics of each replica (cached 3 s)."""
    provider = getattr(service, "_provider", None)
    reps = getattr(provider, "replicas", None) or []

    def read() -> dict[str, dict[str, Any]]:
        out = {}
        for url in reps:
            base = re.sub(r"/v1/?$", "", url)
            vals: dict[str, Any] = {"up": False}
            try:
                text = urllib.request.urlopen(base + "/metrics", timeout=2).read().decode("utf-8")
                vals["up"] = True
                for key in VLLM_KEYS:
                    found = [float(m.group(1)) for m in re.finditer(rf"^{re.escape(key)}{{[^}}]*}} ([0-9.e+-]+)$", text, re.M)]
                    vals[key] = sum(found) if found else None
            except Exception:  # noqa: BLE001 - a replica that does not answer is shown as down
                pass
            out[base] = vals
        return out

    return _cached("replicas", 3, read)


def gpu_state() -> dict[str, float]:
    """nvidia-smi on this machine (cached 5 s); {} when there is no GPU tool here (e.g. inside the audit container)."""
    def read() -> dict[str, float]:
        q = "memory.used,memory.total,power.draw,power.limit,utilization.gpu"
        try:
            line = subprocess.check_output(["nvidia-smi", f"--query-gpu={q}", "--format=csv,noheader,nounits"],
                                           text=True, timeout=3).strip().splitlines()[0]
            mu, mt, pw, pl, ut = (float(x) for x in line.split(","))
            return {"memory_used_mib": mu, "memory_total_mib": mt, "power_watts": pw, "power_limit_watts": pl,
                    "utilization_percent": ut}
        except Exception:  # noqa: BLE001
            return {}

    return _cached("gpu", 5, read)


METRICS = Metrics()
