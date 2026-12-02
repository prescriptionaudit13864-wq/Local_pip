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
   condition lists were removed; one example is allowed where a principle alone is misread. From the Investigation
   section on (Dec 2026), stricter: no named diseases, symptoms or tests at all to steer a judgement. What the
   model then gets wrong is logged as a fine-tuning need instead of being patched with words.
2. Score on tuned and held-out cases (`python -m benchmark.prompt_regress out.json [--heldout]`), then on the live
   suite (`benchmark.live_suite`).
3. A failure is fixed only by a clearer principle. A failure that keeps coming back in new forms is logged below.

## Results (Dec 2026)

| Prompt version | Live suite (caught / missed / wrong) | Tuned runs right (CC · Hx) | Held-out runs right (CC · Hx) | Prompt tokens (CC · Hx) |
|---|---|---|---|---|
| Lists added one test at a time | 19 / 2 / 3 | 60/60 · 39/39 | 45/57 · 30/39 | 1,154 · 1,048 |
| Principles, no clinic standard | 17 / 4 / 7 | 39/60 · 39/39 | 24/57 · 30/39 | 752 · 741 |
| Principles + clinic standard, with named examples | 19 / 2 / 2 | 57/60 · 36/39 | 48/57 · 36/39 | 852 · 701 |
| **Principles + clinic standard, no named examples ** | 18 / 3 / 3 | 39/60 · 36/39 | 42/57 · 36/39 | 794 · 711 |
| No named examples, A1 and A5 reworded | 19 / 2 / 5 | 36/60 · 36/39 | 39/57 · 36/39 | 865 · 711 |
| **Facts before each decision (current)** | **20 / 1 / 3** | **54/60** · 36/39 | **54/57** · 36/39 | 982 · 711 |

Finding 1: the list version scored 100% on its own tuned cases but much less on new wordings: lists overfit.

Finding 2: with principles alone, the base model applies **general medical judgement** where the clinic has its own
threshold: it asked severity for fever, toothache and vomiting, accepted "fever for 5 months", and accepted
"cough" as explaining a high temperature. None of that is medically wrong; it is not this clinic's standard. Stating
the clinic's standard inside each question fixed most of it.

Finding 3 (no named examples, Dec 2026): removing every named symptom, disease and body part from the prompts left
Past History unchanged (36/39 tuned and held-out): its examples did no work. The complaint check fell (tuned 57 ->
39 of 60, held-out 48 -> 42 of 57, live suite one more miss and one more wrong alert). Every complaint failure is a
clinic threshold the base model does not hold from a principle alone: issues 1, 3 and 10-13 below. These are the
complaint check's fine-tuning targets.

## Not solved by prompting: fine-tuning targets

| # | Issue | Evidence | Training data needed |
|---|---|---|---|
| 1 | **Severity threshold (CC.2).** The clinic asks severity only where it decides emergency care. The model cannot hold that line: small wording changes flip it between asking severity for an ordinary headache (3 false alerts in the live suite) and never asking it for "sudden headache", "breathing difficulty" or "shortness of breath". Without named examples it asks for fever and ear pain and misses shortness of breath and short abdominal pain. | Held-out: sudden headache, breathing difficulty, abdominal pain for 3 hours 0/3. Tuned: shortness of breath 0/3, fever 0/3. | Labelled complaints across many wordings: urgent symptoms without severity (alert) and ordinary symptoms (no alert), including Bangla. |
| 2 | **"Specific enough" for a past history detail (Hx.detail).** "Heart disease" is accepted as specific, while "Gall bladder operation" is flagged as an unnamed operation. | Tuned: heart disease 0/3. Held-out: gall bladder operation 0/3. | The clinic's own decisions on vague vs acceptable history terms (doctor feedback on Hx.detail alerts). |
| 3 | **Body parts the patient does not have.** "Vaginal cramp" in a man is answered "possible" whenever no concrete example is given (it then gets a site alert instead). A default of "unusual is possible" that a principle does not override. | Live suite case 1, with and without examples. | Sex- and age-specific complaints and histories in the wrong patient. |
| 4 | **Open "any other problem" questions repeat other sections.** Past history's open question kept re-reporting a complaint problem (pregnancy in a man) even when told not to; removed. CC keeps its open question; watch it. | Live suite case 1. | Not a training target: keep questions closed and section-specific. |
| 5 | **A complaint's own duration in a multi-complaint entry list.** The model borrowed another line's duration for "Fever"; fixed by "read only this entry's text". Solved, but fragile. | Live suite case 1. | Multi-line complaint lists with some durations missing. |

| 10 | **How exact a site must be (CC.4).** Without named examples the model asks for a finer place for "abdominal pain", "chest pain" and "sudden headache", though the clinic accepts a named region. | Held-out: four abdominal pain and headache cases 0/3; tuned: chest pain 0/3. | Complaints with a named region (no alert) and with no place at all (alert). |
| 11 | **Unbelievable duration (CC.time).** The clinic queries a duration far longer than the symptom usually lasts; the model accepts "fever for 5 months" (chronic fever exists). | Tuned: fever for 5 months 0/3. | Short-lived symptoms with durations in months or years, labelled as typing errors. |
| 12 | **Which complaint accounts for an abnormal reading (CC.hs).** The clinic wants the felt symptom written (fever for a high temperature); the model accepts a complaint whose illness could cause it (cough). | Tuned: cough with 102 F 0/3. | Readings paired with complaints, labelled "written as a symptom" or not. |
| 13 | **Everyday statements as complaints (CC.1).** "Ate rice for two days" passes as a valid complaint. Fixed in the pilot (Dec 2026) by principle: "judge the entry exactly as written" (a name such as "aNIK" was read as medical shorthand) and "a bodily state the patient comes in with, or a visit for follow up, paperwork or test results, is valid" ("Pregnancy for 3 months" was called non-medical). Everyday statements are still accepted. | Held-out 0/3. | Ordinary activities and statements written in the complaint field. |

## Investigations (Dec 2026)

`audit_pipeline/inv_scenario.py`. The note adds the patient's earlier visits of the last 90 days (tests, results,
diagnosis). Per test: C1 a test name as written, C2 can apply to this patient, C3 justified by the case so far, C4
repeats a still-valid earlier test (only when earlier visits exist). For the case: C5 a missing confirming test, asked
only once a diagnosis is written. No named diseases or tests in the prompt.

| Version | Tuned runs right | Held-out runs right | Live suite | Prompt tokens | Median time |
|---|---|---|---|---|---|
| First draft, with a "region's usual test" question | 9/36 | - | - | 585 | 1.5 s |
| Without the side question | 24/36 | 39/42 | 19 / 2 / 2 (unchanged) | 478 | 0.8 s |
| side question ("naming the part is not its side"), repeat asked before justified | 30/36 | 39/42 | 19 / 2 / 3 (the investigation miss is now caught) | 541 | 1.1 s |
| **Current: facts before each decision** (known_as -> term; part, paired, side found -> side; last_done -> repeat; because -> justified; uncertain -> missing) | **33/36** | **39/42** | 19 / 2 / 5 (no Investigation alert wrong) | 685 | 1.7 s |

With the diagnosis "Suspected dengue fever" written, the re-check flags both the chest X-ray and the missing NS1
test; before a diagnosis is written it flags neither (issue 6).

| # | Issue | Evidence | Training data needed |
|---|---|---|---|
| 6 | **The region's usual test (Inv.demo.2).** Asked as a principle ("the test usually done in Bangladesh for the illness the complaints suggest"), the model read it as "any standard workup" and suggested urine tests, chest X-rays and ultrasounds in 11 of 12 cases. Removed from the prompt. | First draft, tuned 9/36. | Complaints with and without the region's expected test (fever in the first days, a long cough), labelled by the clinic. |
| 7 | **Justification threshold (Inv.relevance).** The model is more lenient than the clinic and not consistent: it accepts a chest X-ray for fever and headache and a CBC for headache with anemia recorded absent, yet rejects Hb% for weakness with anemia absent, and calls a lipid profile unjustified in a patient with hypertension. An MRI of the knee is "not indicated" for "Knee pain for 3 days" but justified for "Left knee pain for 3 days" (3/3 each): writing the side changes the verdict. | Tuned: chest X-ray, CBC, lipid profile 0/3; held-out Hb% 0/3. | Test orders with the clinic's justified / not justified label and its reason (finding, monitoring of a known disease, screening). |
| 8 | **Unfamiliar test abbreviations.** "CBX" is accepted as a valid test name, while "S. createnine" and "Xyz test" are caught. Fixed by writing the known name first (finding 4). | Tuned CBX 0/3. | Local test names, abbreviations and common misspellings, labelled recognizable or not. |
| 14 | **Side of a test (Inv.side).** Clinic change (Dec 2026, from the pilot): a test of a body part people have more than one of must make the side clear, from the test or the note, even when the complaint already got a side alert. In the pilot the model first read "MRI KNEE" as side "written" (naming the part as its side); stating "naming the body part is not its side" fixed it: "MRI KNEE" with "Knee pain": alert; with "Left knee pain": none (3/3 each). It fails when the test does not name the part: "Slit lamp examination" got a side alert with "Right eye redness" and none with "Eye redness" (3/3 each, inverted). Pilot, 2 Dec 2026: with the complaint "Earache" (no side), "MRI ear" alone gets the side alert 3/3, but "XR Ear" listed with three other tests is answered "not_needed" 3/3: the same question flips with the test's wording and the tests around it. Fixed by writing the part, whether it is paired and the side found first (finding 4). | Direct test, Dec 2026. | Tests of paired organs that do and do not name the organ, with and without the side in the complaint. |
| 15 | **How long a test result stays valid (Inv.followup.redundant).** The model has no stable sense of a result's validity period: with one question order it missed an HbA1c repeated after 14 days, with the other it flagged an HbA1c repeated after 88 days (when it is due again). | Held-out, both orders 0/3 on one of the two cases. | Repeated tests with the interval since the last result, labelled redundant or due, per test type. |
| 16 | **Side for areas in the middle of the body (CC.4).** The clinic asks no side for midline areas and single organs. Without naming them, the model asks a side for abdominal, chest and back pain (3/3 each), and for headache in two live suite cases; a principle sentence ("an area in the middle of the body or a single organ has no side") changed nothing. In general medicine the side of abdominal or chest pain does matter, so this is a clinic threshold. | Direct test Dec 2026; live suite 2 wrong alerts. | Complaints about midline areas and single organs (no side needed) next to paired parts (side needed). |
| 17 | **The complaint check is unstable under small wording changes.** Changing one question (A1: "judge the entry exactly as written") moved other answers: tuned 39 -> 36 of 60, held-out 42 -> 39 of 57, and headache gained a side alert in the live suite, while A1 itself improved. Each fix of one threshold shifts others. | Tuned and held-out runs before and after the A1 change. | Not one issue: the reason to train the thresholds (issues 1, 10-13, 16) instead of prompting them. |
| 9 | **Answer format.** The model sometimes writes one test as two objects; the code now merges them. Not a training target. | Pap smear case before the fix. | - |

Finding 4 (facts before each decision, Dec 2026, from the pilot): the model often knows the answer but does not use
it when one answer covers several judgements for several tests. "XR Ear" in a list of four tests was answered side
"not_needed" although the model, asked alone, knows the ear is paired. Making the model write the facts each decision
rests on, in order, before deciding (the test's known name; the body part, whether it is paired and the side found;
when the test was last done; which entry in the case calls for it; the diagnosis written as uncertain) fixed issue 8
("CBX" now caught) and issue 14 (all side cases right, 3/3, including the slit lamp examination), raised the tuned
score 30 -> 33 of 36, and kept held-out at 39/42. Cost: longer answers, 1.1 -> 1.7 s per check. This is a
prompting method, not a training target: apply it to every section.

Finding 5 (facts first in the complaint check, Dec 2026): the same method as finding 4. For each complaint the
model first writes its known name, the body part (or "whole body", "not written"), whether that part is paired,
whether the symptom can be in just one of them, the side found, the duration as written in that entry, and whether
how bad it is could decide emergency care; then it decides. With still no named examples, tuned 36 -> 54 of 60,
held-out 39 -> 54 of 57 (the best of any version, above the version with named examples, 48), live suite 20 caught /
1 missed / 3 wrong (the knee side and shortness-of-breath severity alerts follow the clinic standard; the live suite
expects otherwise). Cost: 1.4 -> 1.9 s per check. Fixed: issues 1 (severity for sudden headache and shortness of
breath), 3 (a symptom of an organ the patient does not have), 13 (everyday statements), 16 (side for midline areas).
Still open: 11 (fever for 5 months accepted), 12 (a fast pulse with fever flagged as not described), and issue 19.

| # | Issue | Evidence | Training data needed |
|---|---|---|---|
| 18 | **Wrong medical reasons.** With the facts written out, the model's stated reasons can be medically wrong while the decision is defensible: colonoscopy "contraindicated in pregnancy due to radiation" (colonoscopy uses no radiation). | Pilot case, Dec 2026. | Reasons reviewed by the clinic's doctors (the "Is this alert right?" feedback in the app). |
| 19 | **Symptoms of a paired part that can be one-sided or not.** "Sneezing" got a side alert until the model was asked first whether the symptom can be in just one of the pair; then "Runny nose" got one (3/3 in a direct test, not in the next live suite run). Medically one nostril can run alone; whether the clinic wants its side is a clinic threshold. | Direct test and live suite, Dec 2026. | Paired-part symptoms labelled side needed or not by the clinic. |

## Next sections

Run the same method on Diagnosis, Advice, then Rx, and add each section's unsolved issues here.
