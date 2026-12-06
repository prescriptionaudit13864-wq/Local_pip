# PrescribeX at population scale: 30 doctors at once, 500 and 1,000 doctors

Owner: Tanim · 7 Dec 2026 · answers the supervisor's feedback on the 2 Dec progress update.
Companion: `literature_and_competitors.md` (what others do, their hardships, Q1/A* evidence).

## 0. Questions

1. What happens when **30 doctors** use it at the same time — reliably, with uncertainty stated?
2. What if **500 or 1,000 doctors** use it — how many GPUs, how to spread the load, what breaks first?
3. What do competitors and the research literature do to distribute load, what goes wrong for them, and what do we
   take into PrescribeX?

## 1. Method

**System under test.** The current pilot build (`claude/tanim-vllm-09eeff`, model-v5.0): audit server on Windows,
vLLM 0.34 in WSL2 on one RTX 5090 (32 GB, 400 W cap, clock locked ~2,080 MHz), Gemma 4 12B with FP8 weights, prefix
cache on, the v5 LoRA for layer 1 and the base model for layer 2 (the tuned setting D of the 2 Dec report).

**Workload.** Synthetic prescriptions with planted errors (`pilot_simulation.make_critical`, team-written, no patient
data). Each simulated doctor writes one prescription section by section as the app does: layer-1 check, then
layer-2 review for each section, then the final check; requests use `?wait=4` and poll "pending" answers every 2 s;
the app's give-up limits (45/60/120 s) count as failures. Think time per section: lognormal, median 10 s.

**Open-loop load (new).** Earlier tests were closed-loop (a fixed group of doctors who wait for each answer), which
hides queueing delay (Schroeder et al., NSDI 2006). This test starts prescriptions as a **Poisson process** at a fixed
rate whatever the server's state — the behaviour of a large population of independent doctors. Rates: 4, 8, 12, 16,
20, 24, 28 prescriptions/min, 5 minutes each; only prescriptions started in the window count; the run then drains.

**Closed loop, 30 doctors, 3 repetitions** — to compare with the earlier 30-doctor rehearsals and measure run-to-run
variation. **Overload burst:** 150 prescriptions started within one minute (≈ 6× capacity) — what fails, and does the
4-second first reply still hold?

**Metrics.** Section wait = layer 1 + layer 2 for one section (what the doctor waits for both opinions). SLO: section
within **10 s**; first reply within 4 s (counted as ≤ 4.5 s to allow for the network and polling overhead); final check within 120 s. Goodput-style capacity (DistServe, OSDI 2024): the
highest arrival rate at which ≥ 95% of sections meet the SLO. 95% CIs by cluster bootstrap over prescriptions.
vLLM `/metrics` (running, waiting, KV use, preemptions, prefix-cache hits) and GPU power every 2 s.

**From one GPU to many.** `benchmark/capacity_sim.py`: a discrete-event simulator of N GPUs (each a
processor-sharing server whose speed S(n) = Smax·n/(n+K) is fitted on the measured sweep; per-request work = the
measured isolated time), checked against the measured runs before use (Vidur, MLSys 2024). Routing policies:
round-robin, least-loaded, sticky (prefix affinity). Population → peak load in `population_scenarios.json`.

## 2. Results

All numbers: `docs/scalability/population_results.json` (from `python -m benchmark.population_report
benchmark/results/population`), raw runs in `benchmark/results/population/`. 0 failed or abandoned requests in every
run up to 1.8× capacity; the overload burst (§2.3) had 0.2–0.6% of checks over the app's 45 s limit.

### 2.1 One GPU, open-loop sweep (7 Dec, 5-minute windows)

Rates are the realised Poisson rates (the nominal 4–28/min draws differ by chance). Section wait = layer 1 + layer 2.

| Rx/min | Rx | Requests | Section p50 s [95% CI] | Section p95 s [95% CI] | Sections ≤ 10 s [95% CI] | First reply ≤ 4.5 s | Final p95 s | Failed | Doctors writing at once (mean / max) | KV cache max | Prefix-cache hit | GPU W (mean / max) |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 4.3 | 21 | 221 | 2.0 [1.6–2.3] | 6.1 [6.0–6.1] | 100% [100–100] | 100% | 6.1 | 0 | 5 / 7 | 11% | 42% | 155 / 279 |
| 7.4 | 37 | 389 | 2.2 [2.1–2.4] | 6.7 [6.1–8.1] | 100% [100–100] | 100% | 8.1 | 0 | 8 / 18 | 29% | 36% | 185 / 307 |
| 10.7 | 53 | 557 | 2.3 [2.1–2.6] | 7.1 [6.1–8.1] | 100% [99–100] | 100% | 8.9 | 0 | 11 / 21 | 24% | 35% | 222 / 315 |
| **17.1** | 85 | 905 | **3.0 [2.7–3.2]** | **8.2 [8.1–9.0]** | **97% [95–99]** | 100% | 10.2 | 0 | 18 / 32 | 38% | 31% | 244 / 321 |
| 19.6 | 98 | 1,044 | 3.5 [3.3–3.8] | 10.2 [9.9–10.5] | 93% [90–95] | 100% | 12.4 | 0 | 23 / 41 | 41% | 30% | 262 / 322 |
| 20.9 | 102 | 1,086 | 3.4 [3.2–3.6] | 10.2 [10.1–10.3] | 91% [89–94] | 100% | 10.3 | 0 | 25 / 39 | 42% | 30% | 274 / 327 |
| 31.2 | 155 | 1,653 | 10.6 [10.0–11.7] | 21.3 [20.8–21.6] | 45% [40–50] | 94% | 24.2 | 0 | 44 / 79 | 51% | 29% | 272 / 340 |

**Finding.** One GPU meets the goal (≥ 95% of sections within 10 s) up to about **17 prescriptions a minute**
(≈ 1,000 an hour, ≈ 18 doctors writing at the same moment on average, 32 at the busiest moment). Between 17 and 21
the 95th percentile reaches 10 s; at 31/min (≈ 1.8× capacity) waits triple but nothing fails and 94% of first
replies still come within 4 s. The KV cache never passed 51%: the limit is GPU compute, not memory, so more memory
(or a bigger GPU of the same speed) would not raise capacity; more GPUs or faster prefill would. GPU energy at
capacity: 0.31 Wh per prescription above idle.

### 2.2 Thirty doctors at the same time, three repetitions

Closed loop: 30 simulated doctors, each writes prescription after prescription with no pause between patients
(think time per section only), 5 minutes, then drain.

| Repeat | Rx | Requests | Section p50 s [95% CI] | Section p95 s [95% CI] | Sections ≤ 10 s [95% CI] | First reply ≤ 4.5 s | Final p95 s | Failed |
|---|---|---|---|---|---|---|---|---|
| 1 | 103 | 1,129 | 3.3 [3.1–3.5] | 10.2 [10.1–10.4] | 92.0% [89–94] | 100% | 14.1 | 0 |
| 2 | 102 | 1,118 | 3.3 [3.0–3.5] | 10.2 [10.1–10.3] | 91.9% [89–94] | 99.6% | 14.1 | 0 |
| 3 | 106 | 1,162 | 3.2 [3.1–3.4] | 10.3 [8.5–10.3] | 93.4% [91–96] | 100% | 13.7 | 0 |
| 28 Nov (2 Dec deck, via internet link) | 148 | — | 4.4 | 10.8 | — | — | — | 0 |

**Finding.** Stable across repeats (medians 3.2–3.3 s, CIs overlap), no failures. Thirty doctors typing nonstop
start about 20 prescriptions a minute, *above* one GPU's safe rate of ~17, and the result (92–93% within 10 s) is what
the open-loop sweep predicts at that rate (93% at 19.6/min): the two methods agree. Real doctors also take history and
examine; the busy-pilot scenario (30 doctors, 7.5 Rx/min at peak) gives 99.9% within 10 s in the simulator. The pilot
plan is therefore 2 GPUs, one as a spare, which also covers the nonstop case.

### 2.3 Overload burst: 150 prescriptions within one minute

150 prescriptions started within one minute (≈ 6× one GPU's safe rate), then the system drains. Three runs: the
pilot server as it is, and the new code on its own port without and with `AUDIT_SHED_REVIEW_ABOVE=24`.

| Run | Requests | Over 45 s app limit | First reply ≤ 4.5 s | Layer 1 p50 / p95 s | Section p50 / p95 s | Sections ≤ 10 s | Final p50 / max s | Drain time |
|---|---|---|---|---|---|---|---|---|
| Pilot server as today | 1,602 | 8 (0.5%) | 88% | 26.9 / 36.2 | 32.8 / 60.0 | 12% | 37.8 / 59.2 | 379 s |
| New code, no skipping | 1,602 | 3 (0.2%) | 90% | 27.2 / 35.7 | 33.3 / 60.1 | 13% | 36.3 / 73.5 | 378 s |
| New code, layer 2 skipped above 24 | 1,602 | 10 (0.6%) | 91% | 27.6 / 39.3 | 28.1 / 40.1 | 14% | 39.4 / 65.3 | 341 s |

**Findings.** Nothing crashed and no final check passed the 120 s limit; 99.4–99.8% of checks finished. A check over
the app's 45 s limit shows no alert for that section, and the final check still covers the whole prescription.
Most late first replies came at 4.0–4.5 s (the 4 s wait plus overhead), but about 50 per run took over 6 s
(max 11 s): under 6× load the audit server itself is slow to answer, a reason to put it behind more workers or GPUs. Skipping layer 2 (292 reviews
skipped) cut the slowest section waits by a third (p95 60 → 40 s) and cleared the backlog 10% sooner, but did **not**
shorten the layer-1 queue (~27 s), which is where the doctor waits. Lesson: trimming work softens a burst, it cannot
absorb 6× overload; the fix is capacity sized for the peak minute (§2.5) plus least-busy routing. The switch stays
off by default; worth turning on only together with a spare GPU, as a last resort.

### 2.4 Is the simulator good enough to plan with?

Fitted on the runs marked "fit" (by simulation, minimising the log error of section p50/p95 and final p50), then
compared with the runs it never saw. Calibrated: Smax = 11.6, K = 9.6 (`sim_calibration.json`).

| Rx/min | Use | Section p50 measured / simulated | Section p95 | Final p50 | Sections ≤ 10 s |
|---|---|---|---|---|---|
| 4.3 | fit | 2.0 / 2.1 | 6.1 / 6.3 | 3.8 / 4.0 | 100.0% / 100.0% |
| 7.4 | held out | 2.2 / 2.4 | 6.7 / 7.3 | 4.0 / 4.7 | 100.0% / 99.8% |
| 10.7 | fit | 2.3 / 2.4 | 7.1 / 7.7 | 6.0 / 5.1 | 99.6% / 99.2% |
| 17.1 | held out | 3.0 / 3.2 | 8.2 / 10.0 | 6.1 / 5.5 | 97.1% / 94.9% |
| 19.6 | fit | 3.5 / 3.3 | 10.2 / 10.8 | 8.0 / 6.3 | 92.6% / 92.8% |
| 20.9 | held out | 3.4 / 3.4 | 10.2 / 10.8 | 8.1 / 6.2 | 91.5% / 92.6% |
| 31.2 | fit | 10.6 / 13.9 | 21.3 / 28.4 | 14.5 / 12.6 | 44.9% / 40.5% |

On held-out runs the median is within ~10% and the 95th percentile is 6–22% **too high** (pessimistic), so GPU
counts below err on the safe side. The final check is under-predicted at higher load (it has a long tail the model
does not capture); the final check is not on the 10 s goal (its limit is 120 s), so this does not change the plan.

### 2.5 GPUs for 500 and 1,000 doctors

Peak load from `population_scenarios.json`: 80% of doctors active, 10-hour day, 30/60/90 prescriptions per doctor
per day, busiest hour 1.5× (2× for 90/day) the average. Simulator: 10 minutes at the peak rate, 2 seeds per point;
"needed" = fewest GPUs with ≥ 95% of sections within 10 s.

| Scenario | Peak Rx/min | GPUs needed (round-robin / least busy / sticky) | Recommended (+1 spare) | One GPU fails at peak: sections ≤ 10 s | At the needed count, sections ≤ 10 s: random / round-robin / least busy / sticky (%) |
|---|---|---|---|---|---|
| Pilot, 30 doctors, busy | 7.5 | 1 / 1 / 1 | 2 | 99.9% | 99.3 / 99.6 / 99.6 / 99.7 |
| 500 doctors, 30/day | 30 | 2 / 2 / 2 | 3 | 98.2% | 96.5 / 97.6 / 98.0 / 97.2 |
| 500, 60/day | 60 | 4 / 4 / 4 | 5 | 98.8% | 96.3 / 96.8 / 98.2 / 98.1 |
| 500, 90/day | 120 | 7 / 7 / 7 | 8 | 98.4% | 94.5 / 95.8 / 98.1 / 97.0 |
| 1,000, 30/day | 60 | 4 / 4 / 4 | 5 | 98.8% | 96.3 / 96.8 / 98.2 / 98.1 |
| 1,000, 60/day | 120 | 7 / 7 / 7 | 8 | 98.4% | 94.5 / 95.8 / 98.1 / 97.0 |
| 1,000, 90/day | 240 | 14 / 13 / 13 | 14 | 96.6% | 92.2 / 93.4 / 97.5 / 95.2 |

**Findings.** (1) GPUs needed grow in a straight line with the peak rate: about one GPU per 17 prescriptions a
minute. (2) Least-busy routing is the best policy at every size, and the gap widens with size (97.5% vs 93.4% for
round-robin at 13 GPUs); it is what we built (`VLLM_BASE_URL` with several addresses, `vllm_provider._pick`).
(3) With one spare GPU, losing any one GPU at the peak still keeps ≥ 96.6% of sections within 10 s (simulated:
GPU 0 dies at minute 3, its in-flight work is retried elsewhere, as the router does).

### 2.6 Cost per prescription

Assumed prices of `cost_model.py` (PC 600,000 Tk per GPU over 3 years of 312 days, 12 Tk/kWh, PC base 150 W for
10 h, internet 1,500 Tk/month) plus the measured 0.31 Wh of GPU energy per prescription; one spare GPU included:

| Scenario | GPU PCs | Prescriptions/day | Tk per prescription |
|---|---|---|---|
| 500 · 30/day | 3 | 12,000 | 0.17 |
| 500 · 60/day | 5 | 24,000 | 0.14 |
| 500 · 90/day | 8 | 36,000 | 0.15 |
| 1,000 · 30/day | 5 | 24,000 | 0.14 |
| 1,000 · 60/day | 8 | 48,000 | 0.11 |
| 1,000 · 90/day | 14 | 72,000 | 0.13 |

Hardware is ~93% of the cost. Staff, maintenance and the server room are not included. All well under the 10 Tk
limit; the margin leaves room for them.

## 3. What we built from the lessons (all with passing checks)

| Lesson (source) | Built | Check |
|---|---|---|
| Spread load to the least busy server (Llumnix OSDI 2024; vLLM production stack; llm-d) | `VLLM_BASE_URL` takes several vLLM servers; each request goes to the one with fewest requests in flight | `benchmark/replica_router_check.py`: 40 calls split 21/19 — PASS |
| Survive a server failure (OpenAI 11 Dec 2024 incident) | Connection error → server marked down for `VLLM_DOWN_SECONDS`, request retried once on another; all down → "model unavailable" in 2 s | same check: dead server skipped, server killed mid-run 0 failures, all down → 503 — PASS |
| Shed load early and smoothly (Mooncake FAST 2025; Azure OpenAI 429s) | `AUDIT_SHED_REVIEW_ABOVE=N`: above N checks in progress, layer 2 for a section is skipped (reported as reviewer "off", reason "busy"); the final check still runs fully | burst A/B, §2.3: slowest waits −33%, layer-1 queue unchanged |
| Watch it (all large services) | `GET /metrics` (Prometheus text), `GET /status` (team page: per-section counts, latency, replicas, GPU); counts only | `benchmark/monitoring_check.py` PASS 5/5 |
| Patient data stays local | Found: the server log printed the model's reasoning (diagnoses, medicines). Now only counts, unless `AUDIT_LOG_CONTENT=1` | monitoring_check: no prescription words in pages or log |
| Repeatable install on another machine | `deploy/docker/compose.yaml` (vLLM + audit + app, `gpu2` and `monitoring` profiles), `docs/INSTALL_DOCKER.md` | full stack (vLLM + audit + app containers) on the GPU PC: 289 checks at 11 Rx/min, 0 failed, same latency as native vLLM — PASS; two-GPU profile needs a second GPU |

## 4. Threats to validity

- **Synthetic doctors.** Prescriptions are team-written with planted errors; think time (median 10 s per section)
  is an assumption. Real doctors' pace and the shape of the busy hour come from the pre-pilot logs; then re-run
  `capacity_sim plan` with the measured rates.
- **One PC, one GPU.** Many-GPU results are simulated from it. The simulator was checked on held-out runs (§2.4), not
  on a real multi-GPU cluster; the routing code was tested with stand-in servers and one real server.
- **One repetition per sweep level.** Uncertainty within a run is in the CIs; run-to-run spread was measured only
  for 30 doctors (§2.2).
- **Same machine for load and server.** The load generator, the audit server and vLLM share the PC; no internet
  link in the path (the pilot adds its own delay).
- **Model fixed.** model-v5.0 + base-model reviewer. A larger or slower model changes Smax; re-calibrate with the
  sweep (≈ 1 hour).
- **Cost** uses assumed prices; replace with quotes.
