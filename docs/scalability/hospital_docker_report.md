# A 1,000-doctor hospital on one GPU, with PrescribeX running in Docker

Owner: Tanim · 7 Dec 2026 · follows the supervisor's feedback of 2 Dec (30 / 500 / 1,000 doctors, load spreading,
vLLM). Deck: `PrescribeX_Hospital_OneGPU_Docker_Dec2026.pptx` (built by `build_hospital_deck.py`). Companion:
`population_study.md` (open-loop sweep, simulator, GPUs for 500/1,000 doctors) and `literature_and_competitors.md`.

## Question

A hospital system has 1,000+ doctors, and all of them use PrescribeX on **one** GPU. At any one moment 10, 20 or 50
of them are writing a prescription. How long do they wait, does anything fail, and what does this mean for the whole
hospital? And can the complete system run in Docker without losing speed?

## Set-up

- **System:** the complete PrescribeX stack from `deploy/docker/compose.yaml`: a vLLM 0.34 container (Gemma 4 12B,
  FP8 weights, v5 LoRA for layer 1, base model for layer 2), the audit API container and the app container. All three
  were on one RTX 5090 (400 W cap) in Docker Desktop 29.10 (WSL2), and the pilot's own vLLM was stopped during the test.
  Test-only override: the model folders came from a Docker volume (Docker Desktop cannot mount a folder inside
  Ubuntu), and the ports were moved off the pilot's.
- **Doctors:** closed loop (`benchmark/population_load.py closed`). Each simulated doctor writes a made-up prescription
  with planted errors section by section through the app container (`/audit-api`), exactly as the app does: layer-1
  check, layer-2 review, about 10 s of typing per section (lognormal), then the final check, then straight on to the
  next patient. **No pause between patients**, so this is a worst case for the server.
- **Levels:** 10, 20, 50 doctors at once, 5 minutes each, **2 repetitions**, run in order 10-20-50-10-20-50.
- **Goal:** for each section both checks are back within 10 s, the first reply comes within 4 s (counted as ≤ 4.5 s),
  and the final check finishes within 120 s. 95% CIs by bootstrap over prescriptions.
- Raw runs: `benchmark/results/hospital_docker/`; summary: `docs/scalability/hospital_docker_results.json`.

## Results

| Doctors at once | Run | Rx | Checks | Rx started / min | Section p50 s [95% CI] | Section p95 s [95% CI] | Sections ≤ 10 s | Final p95 s | First reply ≤ 4.5 s | Failed | GPU W mean / max |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 10 | 1 | 41 | 445 | 8.2 | 2.1 [1.8–2.3] | 6.1 [6.1–8.1] | 100% | 8.1 | 100% | 0 | 221 / 291 |
| 10 | 2 | 41 | 445 | 8.2 | 2.0 [1.8–2.2] | 6.1 [6.1–8.0] | 100% | 8.1 | 100% | 0 | 225 / 307 |
| 20 | 1 | 75 | 821 | 15.0 | 2.5 [2.4–2.7] | 8.1 [8.1–8.7] | 97% [95–99] | 10.1 | 100% | 0 | 262 / 318 |
| 20 | 2 | 75 | 821 | 15.0 | 2.6 [2.3–2.9] | 8.1 [8.1–8.1] | 98% [96–99] | 10.7 | 100% | 0 | 259 / 309 |
| 50 | 1 | 143 | 1,563 | 28.6 | 6.6 [6.2–7.9] | 14.4 [14.2–16.2] | 67% [64–71] | 18.2 | 100% | 0 | 281 / 331 |
| 50 | 2 | 142 | 1,552 | 28.4 | 6.7 [6.1–7.5] | 14.7 [14.3–16.2] | 70% [67–73] | 16.3 | 100% | 0 | 281 / 329 |

**0 of 5,647 checks failed** or passed an app time limit; every first reply came within 4.5 s; the audit container's
log held no medicine or diagnosis words. The two repetitions agree within their confidence intervals.

**Findings.**
1. **10 and 20 doctors at once: within the goal.** The typical section takes 2–2.6 s and 97–100% are under 10 s.
   Twenty nonstop writers start about 15 prescriptions a minute, 88% of one GPU's safe rate (17/min, measured in
   the open-loop sweep).
2. **50 doctors at once: over one GPU.** They start about 28 prescriptions a minute (1.7× the safe rate). Nothing
   fails, but the typical wait triples (6.7 s) and only 67–70% of sections finish within 10 s. The GPU is the limit:
   mean power 281 W and the fast-check queue grows.
3. **The numbers agree with the earlier study:** 30 nonstop doctors without Docker (≈ 20/min) gave 92–93% within
   10 s, which sits between the 20- and 50-doctor results here.

## What this means for a 1,000-doctor hospital on one GPU

What decides the load is how many prescriptions **start per minute at the busy hour**, not the number of doctors
on the list. With 80% of doctors active over a 10-hour day (assumptions in `population_scenarios.json`):

| Patients per doctor a day | Busy hour vs average | Busy-hour prescriptions / min for 1,000 doctors | Doctors one GPU serves (17/min) | GPUs for 1,000 doctors (needed + 1 spare) |
|---|---|---|---|---|
| 30 | 1.5× | 60 | ≈ 285 | 4 + 1 = 5 |
| 60 | 1.5× | 120 | ≈ 143 | 7 + 1 = 8 |
| 90 | 2× | 240 | ≈ 71 | 13 + 1 = 14 |

So **one GPU is not enough for 1,000 doctors at the busy hour**, even at the lightest workload (60/min is twice the
load of the 50-doctor test, where waits had already tripled). One GPU is enough for about 70–285 doctors depending
on patients per day, or for a 1,000-doctor hospital outside its busy hours. Under overload the doctor is still never
blocked: the prescription is saved and the check arrives late or as "please wait" (never-block design, T03.2). The
fix is more GPUs with least-busy routing (built and tested, `population_study.md` §2.5, §3).

## Does Docker cost speed?

| Same load on one GPU | Section p50 | Section p95 | Within 10 s | KV cache (memory for waiting work) |
|---|---|---|---|---|
| Without Docker (vLLM in WSL), 10.7 Rx/min | 2.3 s | 7.1 s | 99.6% | 63,286 tokens |
| In Docker (full stack), 11.1 Rx/min | 2.1 s | 6.1 s | 100% | 58,487 tokens (−8%) |

No speed difference within noise. The container has 8% less KV-cache room, which matters only near overload. The
stack starts in under 2 minutes (model load about 70 s).

## Docker or Cloudflare?

They do different jobs, and PrescribeX uses both:

- **Cloudflare Tunnel** is the safe road from doctors' browsers to the app (HTTPS, no open router ports). Keep it in
  every setting. It can run as one more container in the same compose file.
- **Docker** packs and runs vLLM, the audit API and the app the same way on any server: one command to start,
  upgrades by swapping an image tag, more GPUs by adding vLLM containers.

**Recommendation.** For the pilot PC, keep the current native scripts plus Cloudflare Tunnel: they work, and Docker
Desktop on Windows adds a 36 GB image and the model-folder workaround. For CMED and hospital deployments, use Docker
Engine on a Linux server plus Cloudflare Tunnel (or the hospital's own HTTPS proxy). Docker Engine is free and open
source. Docker Desktop is free for education and small companies; larger companies need a paid plan.

## Limits

- The doctors are scripts with made-up prescriptions, and they type nonstop. Real doctors also talk to and examine
  patients, so real doctors at once produce less load than these. The pre-pilot logs will give the real pace.
- One GPU, one PC: the load generator shared the machine with the server. Cloudflare's internet delay was not
  timed.
- The hospital mapping uses assumed patients per day and busy-hour factors, and the many-GPU counts come from the
  simulator (checked on held-out runs), not from a many-GPU cluster.
- Two repetitions per level.

## How to repeat

```
# stop the pilot's vLLM first (it needs the whole GPU), then from deploy/docker:
docker compose up -d
python -m benchmark.population_load closed --doctors 10 20 50 --reps 2 --minutes 5 --server http://127.0.0.1:4173/audit-api --tag docker --out benchmark/results/hospital_docker
python -m benchmark.population_report benchmark/results/hospital_docker docs/scalability/hospital_docker_results.json
python docs/scalability/build_hospital_deck.py
```
