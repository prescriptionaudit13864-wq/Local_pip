# PrescribeX: scalability and tests (W01–W03, 23 Nov – 2 Dec 2026)

Owner: Tanim. Plan tasks T01.1–T01.3, T02.1–T02.3, T03.1–T03.2. All tests used synthetic prescriptions written by
the team, never patient data. Hardware: one RTX 5090 PC with a 400 W power cap. Model: Gemma 4 12B with the v5
adapter (`model-v5.0`), served by vLLM.

## 1. Summary

| Question | Answer |
|---|---|
| How many doctors can one GPU serve? | About **48** in a busy clinic (1 prescription / 4 min) and **72** in a normal one (1 / 6 min), keeping the GPU at 70% of measured capacity. Plan for about 50 doctors per PC. |
| How long does a doctor wait, 30 doctors at once? | **4.1 s** median per section (95% within 9.8 s). Medicine section 6.0 s. |
| Final check, all 30 pressing at once? | Median **29.9 s**, last one 39.4 s, no failures. |
| Errors caught (30 doctors, 150 prescriptions) | **126 of 130** planted errors. |
| False alerts | **19** (after fixes; was 50). 35 of 38 error-free prescriptions got no alert. |
| Cost per prescription | **0.96 Tk** with 25 doctors, **0.48 Tk** with 50 (limit 10 Tk). Assumed prices, see section 6. |
| Model slow or down | The doctor is never blocked: every check answers within **4 s** ("pending" if still running, result delivered later); a stopped model answers "not available" at once. |

## 2. Serving with vLLM (T01.1–T01.3)

Base model loaded once; the fine-tune is a LoRA adapter chosen per request. Layer 1 (fast check) = adapter on,
layer 2 (clinical reviewer) = adapter off. Many doctors' requests are batched on the GPU instead of waiting in line.

**Same alerts as the old engine?** 100 section checks run on both engines:

| Layer | Same alert list | Target 95% |
|---|---|---|
| Layer 1 (fast check) | 100 of 100 (100%) | pass |
| Layer 2 (clinical reviewer) | 94 of 100 (94%) | just under; the 6 differences are borderline reviewer judgements, listed in `docs/vllm_equivalence_report.md` |

| Median time per check | Old engine | vLLM |
|---|---|---|
| Layer 1 | 2.09 s | 0.61 s |
| Layer 2 | 2.78 s | 0.64 s |

## 3. Load test (T02.1)

Each simulated doctor sends section checks back to back (`benchmark/`, results in `docs/vllm_load_report.md`).

| Doctors at once | Section checks / min | Layer 1 median / 95% | Layer 2 median / 95% | Errors |
|---|---|---|---|---|
| 1 | 24.9 | 0.72 / 1.98 s | 1.56 / 1.89 s | 0 |
| 4 | 63.3 | 1.00 / 4.28 s | 1.78 / 4.10 s | 0 |
| 8 | 97.8 | 1.28 / 5.43 s | 1.45 / 4.81 s | 0 |
| 16 | 115.5 | 2.83 / 8.64 s | 2.89 / 9.05 s | 0 |

## 4. Speed tuning (T02.2)

Six settings tried on the same 20-doctor workload (100 prescriptions, 486 checks). Details: `docs/vllm_tuning_report.md`.

| Setting | Wait per section, median / 95% | Medicine section | Checks / min | Errors caught | Decision |
|---|---|---|---|---|---|
| A: bf16, GPU share 0.88 (start) | 6.8 / 16.2 s | 11.5 s | 79 | 87 / 88 | replaced |
| C: no prefix cache | 6.7 / 16.3 s | 10.9 s | 80 | — | rejected (slower) |
| **D: FP8 weights, GPU share 0.95, prefix cache on** | **2.9 / 7.5 s** | **5.1 s** | **116** | **87 / 88** | **chosen** |
| E: D + FP8 KV cache | 2.7 / 7.0 s | 5.2 s | 120 | 84 / 88 | rejected (lost correct alerts) |
| F: D + request limit 32 | 3.0 / 8.2 s | 5.3 s | 115 | 86 / 88 | rejected (no gain) |

Why FP8 helps: the limit is GPU memory for requests in progress (the KV cache), not the weights. FP8 weights take
~12 GB instead of 24 GB, so the KV cache is 6.4× larger, no requests are pushed out (49 before), and energy per
workload fell 42%. Power stayed under the 400 W cap (peak 339 W).

Other fix: the audit server's connection queue was 5; 30-doctor bursts got 3 "502" errors. Raised to 128: 0 failures since.

## 5. Pilot rehearsals over the real pilot link

Doctors sign in through the Cloudflare link, write prescriptions section by section, fix alerts (80% of correct
alerts fixed, as a careful doctor would), and press the final check. Records are stored per doctor.

| Date | Run | Doctors | Wait per section, median / 95% | Medicine section | Checks / min | Errors caught | False alerts | Clean Rx with no alert | Failures |
|---|---|---|---|---|---|---|---|---|---|
| 24 Nov | Rehearsal 1 | 10 | 3.3 / 6.7 s | 3.2 s | 56 | 39 / 44 | 29 | 10 / 15 | 0 |
| 24 Nov | Rehearsal 2: common critical errors | 20 | 5.3 / 12.0 s | 8.1 s | 93 | 56 / 88 | 52 | 14 / 25 | 0 |
| 25 Nov | + medicine-list checks | 20 | 6.8 / 16.2 s | 11.5 s | 79 | 87 / 88 | 12 | 24 / 25 | 0 |
| 28 Nov | + FP8 tuning | 20 | 2.9 / 7.5 s | 5.1 s | 116 | 87 / 88 | 30 | 19 / 25 | 0 |
| 28 Nov | 30 doctors, before tuning | 30 | 12.2 / 24.5 s | 18.4 s | 85 | 127 / 130 | 24 | 35 / 38 | 0 |
| 28 Nov | 30 doctors, after tuning | 30 | 4.1 / 9.8 s | 6.0 s | 152 | 126 / 130 | 50 | 27 / 38 | 0 |
| 28 Nov | **30 doctors, tuning + false-alert fixes** | 30 | **4.4 / 10.8 s** | **6.2 s** | **148** | **126 / 130** | **19** | **35 / 38** | **0** |

### 30 doctors at once: before vs after tuning (5 prescriptions each)

| | Before (bf16) | After (FP8) | Change |
|---|---|---|---|
| Wait per section, median | 12.2 s | 4.1 s | −67% |
| Wait per section, 95% within | 24.5 s | 9.8 s | −60% |
| Slowest single check | 125.7 s | 17.4 s | −86% |
| Checks over 10 s | 71% | 5% | |
| One doctor's 5 prescriptions (median) | 7.8 min | 4.1 min | −47% |
| Final check, all 30 at once: median / last | 44.3 / 57.1 s | 29.9 / 39.4 s | −32% / −31% |
| Energy for the workload | 46.3 Wh | 22.8 Wh | −51% |
| Failed checks | 0 / 735 | 0 / 735 | |

Wait by section after tuning (median / 95%): complaints 3.8 / 9.3 s, history 1.9 / 3.5 s, investigations
4.1 / 8.2 s, diagnosis 3.8 / 7.4 s, medicines 6.0 / 12.9 s, advice 2.7 / 6.9 s. Full timestamps per doctor:
`docs/pilot30_report.md`.

### False alerts fixed (no hand-written alert rules; the model still decides)

| False alert | Count | Fix |
|---|---|---|
| "Side not stated" for scabies, itching, ulcer, stroke | 21 | A side problem must name a paired body part with no side written (`clinical_reviewer.side_once`) |
| "Side not stated" when the side was written | 2 | Same check |
| "Severity not stated" for an ordinary headache | 9 | Reviewer's second look gives a reason first, then KEEP/DROP per problem |
| "Instructions not written" for "Apply once at night" | 2 | `Rx.instr` added to the fast check's second opinion |

### Alert tracking (30 doctors)

| Check | Result |
|---|---|
| Doctor folders | 30 / 30, 150 patients, 150 prescriptions |
| Alerts shown | 256 |
| Fixed by the doctor | 146 |
| Edited but still flagged | 4 |
| Not acted on | 106 (skipped correct alerts, reminders, false alerts) |
| Alert cleared on re-check after a fix | 107 of 108 |

### Still open

- 11 "required medicine missing" alerts for heart attack and stroke: decision needed from Dr. Israt.
- 6 "hypertension not in complaints" alerts (`Dx.cc.1`).
- Two misses that vary between runs: naproxen with an ulcer history, PSA test for a woman.

## 6. Capacity and cost (T02.3)

Measured capacity (tuned, final code): 147.5 section checks per minute. One prescription uses about 8.6
section-check equivalents (4.9–5.6 section checks including re-checks, plus the final check counted as 3).

| Clinic load | Checks per doctor per minute | Doctors at full capacity | Doctors at 70% (recommended) |
|---|---|---|---|
| Busy OPD (1 prescription / 4 min) | 2.15 | 68 | **48** |
| Normal OPD (1 prescription / 6 min) | 1.43 | 103 | **72** |

More doctors: add a second GPU/PC; capacity grows in step (one model copy per GPU).

| Doctors | Prescriptions / day | Electricity Tk / day | Hardware Tk / day | Internet Tk / day | **Tk per prescription** |
|---|---|---|---|---|---|
| 10 | 300 | 19.0 | 641 | 57.7 | 2.39 |
| 25 | 750 | 20.4 | 641 | 57.7 | **0.96** |
| 50 | 1,500 | 22.9 | 641 | 57.7 | **0.48** |
| 75 | 2,250 | 25.3 | 641 | 57.7 | 0.32 |

Worst case (PC 1,000,000 Tk over 2 years, 15 Tk/kWh, 20 prescriptions per doctor): 8.42 Tk (10 doctors), 3.37 Tk (25),
1.69 Tk (50). Under the 10 Tk limit from 72 prescriptions a day.

**Assumed prices, to replace with real ones:** electricity 12 Tk/kWh, PC 600,000 Tk over 3 years, internet
1,500 Tk/month, rest of PC 120 W, 10 hours a day, 312 working days, 30 prescriptions per doctor per day, GPU energy
0.27 Wh per prescription (measured). Model: `docs/scalability/cost_model.py`.

## 7. Never block the doctor (T03.2) and API contract (T03.1)

Every check request answers within 4 seconds. A longer check answers "pending" and keeps running; the app fetches
the result when ready. Saving the prescription never depends on the model. Spec: `docs/api/openapi_v1.yaml`; every
answer carries `alerts` with id, type, severity, message, reason, evidence, suggestion, section, layer and model version.

**Test with a fake model server** (`python -m benchmark.api_contract_check`): **PASS**

| Model state | Section check | Clinical review | Final check |
|---|---|---|---|
| Working | 200 in 0.1 s | 200 in 0.1 s | 200 in 1.5 s |
| Slow (2 s per model call) | pending at 4.0 s → result at 14.1 s | 200 in 2.0 s | pending at 4.0 s → result at 68.6 s |
| Stuck (never answers) | pending at 4.0 s → "not available" at 12.1 s | "not available" at once | "not available" in 0.4 s |
| Stopped | "not available" at once | "not available" at once | "not available" in 0.4 s |

All answers matched the spec; no request waited more than 4.0 s. The older test without the 4-second wait
(`benchmark.never_block_check`) also passes.

**Test with the real model**, through the app's own request code and proxy, prescription with 2 planted errors
(Napa with no frequency, Ciprocin with no reason):

| Check | First answer | Result | Alerts |
|---|---|---|---|
| Section check (medicines) | 200 in 2.3 s | done | Frequency missing; Duration missing; Possible overprescribing |
| Final check | pending at 4.0 s | done at 6.0 s | the same 3 + Advice missing |

Both planted errors caught.

## 8. Where the evidence is

| Item | File |
|---|---|
| Equivalence | `docs/vllm_equivalence_report.md` |
| Load test | `docs/vllm_load_report.md` |
| Tuning | `docs/vllm_tuning_report.md`, `benchmark/results/tuning/` |
| Rehearsals | `docs/pilot_simulation_report.md`, `docs/pilot_simulation_20_report.md`, `docs/pilot30_report.md` |
| Weekly progress | `docs/weekly_report_W01_W02.md` |
| Capacity and cost | `docs/scalability/measured.json`, `cost.json`, `cost_model.py`, report `.docx` / `.pptx` |
| Never block + API | `docs/api/openapi_v1.yaml`, `benchmark/api_contract_check.py`, `benchmark/results/api_contract_check.json` |
