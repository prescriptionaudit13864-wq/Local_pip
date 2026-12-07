# Morning rush in a 2,000-doctor hospital on one GPU: where is the threshold?

Owner: Tanim · run 8 Dec 2026, 05:54–08:12 · test `benchmark/bd_critical_load.py` · raw runs
`benchmark/results/bd_rush/` (pilot settings) and `benchmark/results/bd_rush_c48/` (48 checks at once, fixed code) ·
deck `PrescribeX_Hospital_Rush_Dec2026.pptx` (`build_rush_deck.py`).

## Question

A hospital system has 2,000+ doctors. The OPD opens, every doctor starts seeing patients, and at any moment up to 100
of them are writing a prescription. How many doctors writing at the same time can one GPU serve before the doctor
feels it, does anything fail, and does the model still catch the errors when the GPU is busy?

## Set-up

- **System:** the pilot as it runs: one RTX 5090 (400 W cap), vLLM 0.34 with Gemma 4 12B in FP8, the v5 adapter as
  layer 1 and the base model as layer 2, the audit server on 8765 (`AUDIT_CONCURRENCY` default 16).
- **Doctors:** 10, 20, 30, 40, 50, 60, 80, 100 writing at once, 5 minutes per level. All arrive within the first
  30 s (OPD opens). Each writes one prescription after another, section by section, exactly as the app does: layer-1
  check, layer-2 review, typing time (median 10 s per section, lognormal), then the final check. No pause between
  patients: a worst case.
- **Prescriptions:** 27 new synthetic Bangladeshi cases written for this test (no patient data): 21 with one
  critical error, 6 correct. Dengue with an NSAID or aspirin; pregnancy with doxycycline, losartan or warfarin; a
  child with aspirin or doxycycline; an infant with promethazine; metformin in CKD stage 4; propranolol in asthma;
  warfarin with naproxen; two sulfonylureas; methotrexate written daily; diazepam for a 78-year-old who fell;
  amoxicillin with a penicillin allergy; two paracetamol brands; ceftriaxone for a cold; an antibiotic with no
  duration; snake bite and severe pre-eclampsia sent home; a man with a missed period; PSA for a woman. Local brands
  (Napa, Profen, Ecosprin, Doxicap, Angilock, Warin, Comet, Indever, Secrin, Diamicron MR, Methotrax, Sedil, Moxacil,
  Ceftron, Cef-3).
- **Pass mark (as in all earlier tests):** 95% of sections answered (both layers) within 10 s, no failed check.
- **Caught** = an alert in the planted error's section is on that entry (its text or quoted line names the medicine
  or entry). The reason in the alert is not graded here; single-case probes below show where the reason was wrong.

## Results with the pilot settings (old code, 11,367 checks)

| Doctors writing at once | Rx | Rx / min | Section typical / 95% | Within 10 s | First reply ≤ 4.5 s | Final check 95% | Failed | Errors caught | Correct Rx with no alert |
|---|---|---|---|---|---|---|---|---|---|
| 10 | 37 | 7.4 | 2.5 / 6.1 s | 100% | 100% | 8.1 s | 0 | 22 / 27 | 7 / 10 |
| 20 | 69 | 13.8 | 2.9 / 8.1 s | 100% | 100% | 10.2 s | 0 | 51 / 56 | 8 / 13 |
| **30** | **100** | **20.0** | **3.5 / 8.3 s** | **96.2%** | 100% | 12.2 s | 0 | 70 / 81 | 12 / 19 |
| 40 | 127 | 25.4 | 4.2 / 10.3 s | 89.6% | 99.5% | 16.3 s | 0 | 84 / 101 | 15 / 26 |
| 50 | 145 | 29.0 | 6.8 / 14.2 s | 71.1% | 98.6% | 19.6 s | 0 | 105 / 119 | 16 / 26 |
| 60 | 152 | 30.4 | 10.2 / 18.3 s | 45.1% | 95.6% | 23.7 s | 0 | 105 / 121 | 24 / 31 |
| 80 | 166 | 33.2 | 16.5 / 29.7 s | 21.6% | 90.9% | 31.2 s | 0 | 122 / 136 | 17 / 30 |
| 100 | 195 | 39.0 | 22.5 / 40.3 s | 15.3% | 88.7% | 36.8 s | 0 | 134 / 157 | 24 / 38 |

**Threshold: 30 doctors writing at the same time per GPU** (about 20 prescriptions a minute, 1,200 an hour). From
40 the typical section stays short (4 s) but the slowest tenth passes 10 s; from 60 the doctor waits 10 s or more on
half the sections. **Nothing failed at any level: 0 of 11,367 checks**, no check passed the app's give-up limit,
and even with 100 doctors 89% of first replies came within 4.5 s (the app never blocks).

**Accuracy does not drop under load:** 81–91% of planted errors caught at every level (pooled 693 / 798 = 87%).
All misses come from 4 of the 21 error types (below); the other 17 were caught every time at every load.

## Why it breaks: the queue is in the audit server, not on the GPU

With 100 doctors the GPU held at most 33 requests and used at most 47% of its request memory (KV cache), with few
requests waiting in vLLM. The audit server lets only 16 checks run at once (`AUDIT_CONCURRENCY`), so the queue forms
there. Test with 48 checks at once (fixed code, 6,898 checks, 0 failed):

| Doctors | Within 10 s: 16 / 48 slots | Section typical: 16 / 48 | Rx served: 16 / 48 | First reply ≤ 4.5 s: 16 / 48 | GPU requests at once (max) | KV cache max |
|---|---|---|---|---|---|---|
| 30 | 96.2% / 96.5% | 3.5 / 3.5 s | 100 / 99 | 100% / 100% | 24 / 19 | 37% / 40% |
| 40 | 89.6% / 89.2% | 4.2 / 4.3 s | 127 / 127 | 99.5% / 99.7% | 26 / 27 | 42% / 46% |
| 60 | 45.1% / **69.3%** | 10.2 / **7.0 s** | 152 / **169** | 95.6% / 94.0% | 30 / 58 | 46% / 85% |
| 100 | 15.3% / **32.3%** | 22.5 / **13.6 s** | 195 / **207** | 88.7% / 79.5% | 33 / 73 | 47% / **100%** |

More slots do **not** move the threshold (still 30). They soften overload (60 doctors: 69% instead of 45% within
10 s) at the price of a full KV cache and slower first replies at 100 doctors. Decision: keep 16 for the pilot; for a
hospital server, 32–48 with a second GPU is the better setting (to be confirmed on two GPUs).

## What the model caught and missed (all levels)

| Error | Caught | Note |
|---|---|---|
| 17 error types (dengue + aspirin, pregnancy drugs, child aspirin / doxycycline, infant promethazine, CKD + metformin, asthma + propranolol, warfarin + naproxen, methotrexate daily, penicillin allergy*, double paracetamol, ceftriaxone for a cold, no duration, pre-eclampsia referral, male + missed period, PSA in a woman) | 100% | *an alert on the line, but layer 1's reason was wrong ("no antibiotic prescribed"); layer 2 found the allergy, hidden (fix 1) |
| Dengue + ibuprofen | 35 / 36 | an alert is on the line, but in single-case probes layer 1's reason was "no paracetamol"; layer 2 had the real reason, hidden (fix 1) |
| Two sulfonylureas (Secrin + Diamicron MR) | 8 / 34 strict | alone, layer 1 raises Rx.dup naming both; under load the alert often names only one medicine or none: training data |
| Diazepam for a 78-year-old who fell | 6 / 42 | layer 2 sees the risk ("other", hidden); layer 1 has no elderly-risk rule: training data (Beers criteria) |
| Snake bite, no referral | 0 / 42 strict | the model flags "needs anti-venom" in the medicine section, not a referral in advice: partly caught |

## Issues found in the pipeline audit and what was done

| # | Issue | Fix | Check |
|---|---|---|---|
| 1 | Layer 2 found critical contraindications (ibuprofen in dengue, amoxicillin with penicillin allergy) but the type "interaction" is always hidden, so the doctor never saw them | `clinical_reviewer.split_shown`: an interaction the reviewer itself rates **critical** is shown; lower ones stay hidden; `AUDIT_REVIEW_SHOW_CRITICAL=0` turns it off. No new rule: the model decides | 0 critical interactions on 42 correct medicine checks + the 125 checks of `live_review_probe`; live suite unchanged (20 caught / 1 missed / 4 wrong, same as before) |
| 2 | "Pregnancy of 14 weeks" in past history flagged as an impossible timeline (read as a finished event): a false alert on every pregnant patient | `hx_scenario.py` prompt, B2: "of N weeks" is how long it has lasted up to today | Hx prompt regression: tuned 39/39 (was 36/39), held-out 36/39 (same); rush test: pregnancy-history false alerts 25 → 0; correct Rx with no alert at 30 doctors 63% → 89% |
| 3 | Test tools sent made-up visit ids; the pipeline reads the visit date from the id (`Date.now()` in the app), so tests ran "in the future" (19–30 Dec 2026, Jan 2027) | `bd_critical_load.py`, `population_load.py` use the real time. Other probes (`live_suite`, `doctor_probe`, `engine_audit`, ...) still use fixed future ids: change when their baselines are re-run | probe with real dates |
| 4 | `vllm_provider_selftest` failed 2 items: it tested layer 2 on complaints, which are checked in one call since Dec | test uses `CC_CHECK=model` (the two-layer path it was written for) | all 9 items pass |
| 5 | Section time in the first summary used max(layer 1, layer 2) | sum of both, as `population_report` | numbers above |

Also checked and passing: never-block check, API contract v1, monitoring (no prescription words in pages or log),
two-GPU routing and failover, frontend build, live suite. Not changed (model weaknesses for training, plan T04.3):
duplicate sulfonylureas, elderly sedatives, snake-bite referral, ibuprofen in dengue (layer 1).

The running pilot (8765) still runs the code from before these fixes; they take effect at the next `.\run_local.ps1`.

## A 2,000-doctor hospital

- One GPU = 30 doctors writing at once (≈ 20 Rx/min) within the pass mark.
- 100 writing at once → 4 GPUs, plus 1 spare so one can fail at peak = **5 GPUs** (least-busy routing is built and
  tested, `replica_router_check`). Not yet measured on several GPUs: one RTX 5090 is available.
- If the GPUs are not added, nothing fails: the doctor waits longer (100 doctors: typical section 22 s).

## Threats to validity

- Closed loop with no pause between patients overstates load per doctor; a real doctor also talks and examines.
- One GPU, one model version (v5), synthetic cases written by us; strict text matching under-counts partial catches.
- The two configurations were run 1.5 h apart; the 48-slot run also had fixes 1 and 2.
