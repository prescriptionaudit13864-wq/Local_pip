# PrescribeX for CMED — technical proposal (contract annex, plan task T03.5)

Draft v0.1, 7 Dec 2026 · owner: Tanim · goes with the collaboration agreement (`docs/CMED_collaboration_agreement_draft.md`).
Numbers come from our own tests on synthetic prescriptions (no patient data); evidence files are named in each section.

## 1. What CMED's system calls

One HTTP API, specified in `docs/api/openapi_v1.yaml` (version 1):

| Call | When | Answer |
|---|---|---|
| `POST /audit/section?wait=4` | The doctor saves a section | Layer-1 alerts for that section |
| `POST /audit/review?wait=4` | Right after, in the background | Layer-2 (clinical reviewer) alerts |
| `POST /audit?wait=4` | The doctor presses Save / final check | Alerts for the whole prescription |
| `GET /audit/result/<job>` | Only after a "pending" answer | The finished result |
| `GET /health` | Monitoring | Up/down, model version, checks in progress |

Every alert carries id, type, severity, message, reason, evidence, suggestion, section, layer and model version.

**Never block the doctor.** Each call answers within 4 seconds: the result, or `202 pending` with a link to fetch
it, or `503 unavailable` at once if the model is down. CMED saves the prescription without waiting for any check.
Tested: `benchmark/api_contract_check.py` (PASS, all four model states).

## 2. Data flow

```
CMED prescription screen ──(section JSON: entries + age + sex, HTTPS, API key)──► PrescribeX audit API
                                                                                    │   (no names, phones, IDs)
                                                        ┌───────────────────────────┴─────────────┐
                                                        │ Router: least-busy GPU, skips a dead one│
                                                        └───────┬───────────────────────┬─────────┘
                                                           vLLM GPU 1               vLLM GPU 2 (N+1 spare)
                                                     base model + LoRA adapter   same model, same adapter
CMED screen ◄────────────(alerts JSON)──────────────────── audit API
```

Nothing leaves the PrescribeX server: no outside AI service, no cloud model API. Requests are held in memory only
while being checked (results for at most 10 minutes for "pending" fetches).

## 3. Capacity: how many doctors per GPU

See `docs/scalability/population_study.md` for the method (open-loop load test, 95% confidence intervals,
simulator checked against measured runs). Summary (measured 7 Dec 2026, model-v5.0 on vLLM, one RTX 5090):

- One GPU keeps 95% of sections (fast check + clinical review) under 10 s up to about **17 prescriptions a minute**
  (about 1,000 an hour); 97% [95–99%] under 10 s at that rate. No check failed at any tested rate (4–31 a minute).
- 30 doctors typing nonstop (no pause between patients) start about 20 a minute: no failures, 92–93% of sections
  under 10 s. Realistic busy-hour load for 30 doctors (about 7.5 a minute) is well inside one GPU; the pilot plan is
  2 GPUs, one as a spare.
- At 6× overload, 99.4–99.8% of checks still finish but waits reach about 30 s; capacity must be sized for the
  peak minute.
- Peak demand and GPUs needed (simulator checked against the measured runs; one spare GPU added):

| Doctors | Prescriptions / doctor / day | Peak prescriptions / min | GPUs needed | With 1 spare |
|---|---|---|---|---|
| 500 | 30 / 60 / 90 | 30 / 60 / 120 | 2 / 4 / 7 | 3 / 5 / 8 |
| 1,000 | 30 / 60 / 90 | 60 / 120 / 240 | 4 / 7 / 13 | 5 / 8 / 14 |

With one GPU failing at the peak, 96.6–98.8% of sections still finish within 10 s. Requests go to the least busy
GPU server (built in: `VLLM_BASE_URL` takes several addresses).

## 4. Hosting options for the pilot and after

| Option | For | Pros | Cons |
|---|---|---|---|
| A. Project GPU PC (RTX 5090) at the university, HTTPS link | Pilot, up to the measured one-GPU capacity | Ready now; data never leaves the project | One PC = single point of failure; needs UPS and the GPU power cap |
| B. Two GPU PCs (N+1) at the university or CMED | Pilot with no single point of failure; first scale-up | One can fail without stopping checks (router tested) | Second PC to buy |
| C. GPU server in CMED's own data centre | After the pilot, when CMED owns operations | Data stays inside CMED | CMED needs GPU and ops skills |
| D. Rented cloud GPU in a region CMED's data rules allow | Burst capacity, disaster backup | No hardware purchase | Monthly cost; data-residency approval needed; must keep "no outside AI service" — we run our own model on the rented GPU |

Recommendation for the pilot: **B** (two PCs, least-loaded routing, either can carry the pilot alone).

## 5. Cost per prescription

Electricity, hardware and internet, from `docs/scalability/cost_model.py` (assumed prices marked there; to be
replaced with real quotes): **0.11–0.17 Tk per prescription** for 500 or 1,000
doctors (with the spare GPU; one PC of 600,000 Tk per GPU written off over 3 years, 12 Tk/kWh, measured GPU energy
0.31 Wh per prescription). Hardware is about 93% of this; staff, maintenance and server room are not included. Limit agreed in the project
plan: 10 Tk per prescription.

## 6. Security note

- HTTPS only; API key per client; IP allow-list for CMED's servers.
- No patient identifiers accepted; incoming free text scanned for names and phone numbers before any storage.
- Logs hold timings, alert ids and model version, never prescription text, unless the pilot protocol allows it.
- Server patching monthly; access by named team members; access logged.
- Model files and adapters versioned in `docs/model_register.md`; every alert names the model version.

## 7. Clinical safety note (to be completed and signed by Dr. Israt)

- Decision support only; the doctor decides and stays responsible.
- Alert types shown in the pilot: [list from the model register]; known weak types not shown.
- Known limits: [from `docs/evaluation_note_for_supervisor.md`].
- How a doctor reports a wrong or missed alert: "disagree" + reason, or "missed error", in the app; reviewed daily.
