# One-prompt section checks: findings

What a generic prompt on the base model can and cannot do, section by section. Whatever stays unsolved here is a
fine-tuning target: the training data should be chosen for exactly these cases.

Model: Gemma 4 12B (QAT), base model with the fine-tuned adapter off, served by vLLM. Each test case was run 3 times;
a case counts only when all 3 runs give the expected alerts. All test cases are synthetic (no patient data).

- **Tuned cases**: the cases used while writing the prompt.
- **Held-out cases**: new wordings written after the prompt, never used to tune it (Bangla wording, other ages,
  other body parts). This is the number that shows how the check will do on real prescriptions.

## Method

1. Each question states its principle, plus this clinic's own standard where it is narrower than general practice
   (from `configs/protocol.yaml` and the physicians' standard in `clinical_reviewer.py`). Hand-written symptom or
   condition lists were removed; one example is allowed where a principle alone is misread.
2. Score on tuned and held-out cases (`python -m benchmark.prompt_regress out.json [--heldout]`), then on the live
   suite (`benchmark.live_suite`).
3. A failure is fixed only by a clearer principle. A failure that keeps coming back in new forms is logged below.

## Results (Dec 2026)

| Prompt version | Live suite (caught / missed / wrong) | Tuned runs right (CC · Hx) | Held-out runs right (CC · Hx) | Prompt tokens (CC · Hx) |
|---|---|---|---|---|
| Lists added one test at a time | 19 / 2 / 3 | 60/60 · 39/39 | 45/57 · 30/39 | 1,154 · 1,048 |
| Principles, no clinic standard | 17 / 4 / 7 | 39/60 · 39/39 | 24/57 · 30/39 | 752 · 741 |
| **Principles + clinic standard (current)** | **19 / 2 / 2** | 57/60 · 36/39 | **48/57 · 36/39** | 852 · 701 |

Finding 1: the list version scored 100% on its own tuned cases but much less on new wordings: lists overfit.

Finding 2: with principles alone, the base model applies **general medical judgement** where the clinic has its own
threshold: it asked severity for fever, toothache and vomiting, accepted "fever for 5 months", and accepted
"cough" as explaining a high temperature. None of that is medically wrong; it is not this clinic's standard. Stating
the clinic's standard inside each question fixed most of it.

## Not solved by prompting: fine-tuning targets

| # | Issue | Evidence | Training data needed |
|---|---|---|---|
| 1 | **Severity threshold (CC.2).** The clinic asks severity only where it decides emergency care. The model cannot hold that line: small wording changes flip it between asking severity for an ordinary headache (3 false alerts in the live suite) and never asking it for "sudden headache", "breathing difficulty" or "shortness of breath". | Held-out: sudden headache, breathing difficulty 0/3. Tuned: shortness of breath 0/3. | Labelled complaints across many wordings: urgent symptoms without severity (alert) and ordinary symptoms (no alert), including Bangla. |
| 2 | **"Specific enough" for a past history detail (Hx.detail).** "Heart disease" is accepted as specific, while "Gall bladder operation" is flagged as an unnamed operation. | Tuned: heart disease 0/3. Held-out: gall bladder operation 0/3. | The clinic's own decisions on vague vs acceptable history terms (doctor feedback on Hx.detail alerts). |
| 3 | **Body parts the patient does not have.** "Vaginal cramp" in a man was answered "possible" until one concrete example was added. Shows a default of "unusual is possible" that a principle does not override. | Live suite case 1, before the example. | Sex- and age-specific complaints and histories in the wrong patient. |
| 4 | **Open "any other problem" questions repeat other sections.** Past history's open question kept re-reporting a complaint problem (pregnancy in a man) even when told not to; removed. CC keeps its open question; watch it. | Live suite case 1. | Not a training target: keep questions closed and section-specific. |
| 5 | **A complaint's own duration in a multi-complaint entry list.** The model borrowed another line's duration for "Fever"; fixed by "read only this entry's text". Solved, but fragile. | Live suite case 1. | Multi-line complaint lists with some durations missing. |

## Next sections

Run the same method on Investigations, Diagnosis, Advice, then Rx, and add each section's unsolved issues here.
