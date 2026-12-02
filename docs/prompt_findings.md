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

## Diagnosis (Dec 2026)

`audit_pipeline/dx_scenario.py`. Code builds the patient's problem list with ids from what the doctor entered:
complaints [C], screening and examination findings [F], today's results [R], results from earlier visits [P]; the
diagnoses are listed apart [D], with the ICD-11 code the doctor picked. Order of the answer:
S1 the model's own view of the case from the problems alone (before judging the doctor's diagnosis, against
anchoring); per diagnosis D1 known name -> term, D2 written as certain or not, D3 possible for the patient, its rank
in the own view, D3b what the picked code means -> code matches, D4 supported by / against (ids) -> fits; per problem
E1 what it shows -> needs explaining -> covered by which diagnosis; E2 a missed disease. No named diseases in the
prompt. Rule split (the protocol's examples): a complaint the diagnosis does not account for -> Dx.cc.1; nothing at
all supports it -> Dx.cc.2; a finding against it -> Dx.hs.1; a result against it -> Dx.inv.1; an abnormal finding,
result or earlier result left unexplained -> Dx.hs.2 / Dx.inv.1 / Dx.followup. An unusable diagnosis (not
recognisable, impossible) is the only alert. `Dx.missed` is not a protocol rule yet (waiting for the clinic's
decision).

With knowledge (`--knowledge`): the reference facts of each diagnosis' ICD-11 code are added as [K] lines, Bangladesh
guidelines first (`audit_pipeline/dx_knowledge.py`: 6,867 diagnosis facts indexed by ICD-11 code by the local model,
78% coded, Bangladesh guidelines 73%; a diagnosis typed without a code is looked up by the ICD search's best match).

| Version | Tuned runs right | Held-out runs right | Prompt tokens | Mean time |
|---|---|---|---|---|
| First draft | 9/54 | - | 854 | 4.4 s |
| Missed disease and its problems not alerted twice; code judged apart from fit | 30/54 | - | 890 | 4.5 s |
| Protocol rule split; missed only above every written diagnosis in the model's own view | 48/54 | 24/42 (36/42 with the expected answers moved to the rule split) | 931 | 4.7 s |
| **Current**: normal reading principle; missed needs two problems; unusable diagnosis is the only alert | **51/54** | **39/42** | 952-985 | 4.1-4.6 s |
| Current + knowledge references | 51/54 | 39/42 | up to 1,226 | 4.0-4.5 s |

The held-out expected answers were written before the rule split was settled; seven were moved to it (hepatitis with
a normal bilirubin is a result against the diagnosis, Dx.inv.1, not a finding, Dx.hs.1). No prompt change was tested
against the held-out cases before that run.

Finding 6 (the model's own view first, Dec 2026): asking the model what the case points to before it judges the
doctor's diagnosis gives a reference to compare with. Without it the "missed diagnosis" question repeated the
model's differential on almost every case (it fired on 14 of 18). With the diagnosis' rank in the own view, a missed
disease is raised only when the model ranks it above every written diagnosis: the doctor's own first choice is not
second-guessed. It catches "Viral fever" with NS1 positive (dengue) and "Gastritis" for chest pain with sweating.

Finding 7 (knowledge references, Dec 2026): adding the guideline and textbook facts of each diagnosis changed no
answer in these 32 cases (51/54 and 39/42 both ways); 22 of 32 cases got references. These cases test judgements the
base model already makes (contradiction, unexplained findings). Knowledge should matter where the clinic's standard
is a Bangladesh guideline threshold the model does not hold (hypertension needs repeated readings; the child
pneumonia breathing rate; dengue warning signs). Cases built on those thresholds are needed before the value of
retrieval can be judged; the three-way comparison (prompt only, + knowledge, + clinic memory) is the method.

Finding 8 (guideline cases, the three-way comparison, Dec 2026): 11 cases built on Bangladesh guideline thresholds
(`--guideline`: hypertension from one reading, malaria without a test, a child breathing fast called a cold, fever of
6 weeks called viral fever, dengue with warning signs written "without warning signs", tuberculosis written as
certain with only the sputum test ordered, HbA1c 6.0% called diabetes; each with a control the check must leave
silent). Memory (the clinic's approved verdicts) does not exist yet, so the third arm is not run.

| Version | Guideline runs right |
|---|---|
| Prompt only | 18/33 |
| + knowledge references | 24/33 |
| + near-duplicate facts removed (the same fact from two books took two of the three places) | 24/33 (dengue fixed, malaria lost) |
| + "a fact that needs a result to confirm, result absent, certain diagnosis -> not confirmed; a diagnosis the history already records is confirmed" (said only when references are given) | 30/33, but tuned 45/54 and held-out 30/42: cystitis, viral fever and scabies without a test were flagged |
| + narrowed: "only when a fact says it cannot be made from symptoms and examination alone ... a fact naming a test that confirms or helps does not make the test required" | **30/33**, tuned **54/54**, held-out **36/42** |

The held-out drop (39 -> 36) is one case: type 2 diabetes written as certain for "frequent urination for 2 months"
with no blood sugar or HbA1c anywhere, now Dx.cc.2. The expected answer (silent) was written before the guideline
work; by the Bangladesh guideline the alert is right. Left as written until the clinic decides. With knowledge the
tuned set is 54/54: issue 21 (headache with uncontrolled hypertension) is solved by the references.

Cause of each prompt-only miss: malaria, persistent fever, dengue and tuberculosis are **knowledge** (the base model
does not hold the guideline's confirmation rule or warning signs; retrieval fixes them). The model also needed to be
told how to use a "needs a test to confirm" fact: with the right fact in front of it, it still left malaria and
tuberculosis silent until the instruction was added (a **model** weakness worth training: applying a retrieved
criterion to the note). Hypertension from one reading is a **clinic decision**: the knowledge base holds both a
Bangladesh fact that in low-resource settings the diagnosis "may be based on clinic blood pressure measurement only"
and textbook facts asking for repeated readings; the model follows the first and raises Dx.cc.1, not Dx.cc.2.

Retrieval findings: references are ranked by closeness of the fact's condition name to the written diagnosis plus
overlap with the patient's problems, Bangladesh guidelines first, near-duplicates removed. Many references are still
background (hypertension gets a fact on diabetes monitoring; diabetes gets the HbA1c-glucose table). The pilot
gives the reference facts (on since Dec 2026; `DX_KNOWLEDGE=0` in `.env` turns them off). The facts are not yet
reviewed by the clinic. The "needs a test to confirm" instruction is off in the pilot (`DX_CONFIRM_RULE=1` turns it
on): in the live suite it added four false alerts (Dx.cc.2 on UTI from burning micturition, asthma with a 6-year
history, diabetes with HbA1c ordered, a hyperlipidaemia follow-up), which the offline cases did not show. With facts
on and that instruction off the live suite is unchanged (20 caught, 1 missed, 4 wrong) and the offline sets are
tuned 54/54, held-out 39/42, guideline 24/33. Malaria and tuberculosis without a confirming result stay silent in
the pilot: a **model** target (apply a retrieved "must be confirmed by a test" criterion only where the guideline
requires it, and never to a diagnosis the history records as known).

Pilot connection (Dec 2026): the app's diagnosis section now runs this check (`DX_CHECK`, the picked ICD code is
passed, each diagnosis on its own line). Live test 7/7 synthetic cases; the live suite: 20 caught, 1 missed, 4
"wrong", of which the new one is a clinically right alert (heartburn not explained by "Viral fever"). "Viral fever" with NS1
positive is caught only through the low platelets (Dx.inv.1) while Dx.missed stays off.

Finding 9 (a severity written in the name, Dec 2026): a pilot test wrote "Severe dengue" for fever, a pulse of 160
and dehydration, with no shock, bleeding or organ sign and no dengue test; no alert. The model counted fever and the
fast pulse as support and never asked whether the case reaches the *severe* level; its "own view" also repeated the
written diagnosis (it read the diagnosis before writing the view), and two of the three reference facts were about
dengue in pregnancy for a 58-year-old man. Three changes were tested:
- D5, the level question: "level_named" (the severity, stage or complication the name states; a type or subtype is
  not a level) and "level_shown" (the defining features, the reference fact's criteria when given; "a sign that only
  suggests a defining feature (a fast pulse, dehydration) is not that feature"). A certain diagnosis with a level not
  shown -> Dx.cc.2. Kept: the pilot case and 4 new guideline cases (severe dengue and severe falciparum malaria, each
  with a control that shows the level) are right; the first wording counted "type 2" as a level and flagged clean
  diabetes.
- Reference facts filtered by sex: a fact about pregnancy (its patient group or its own words) is left out for a
  man, a child or a woman past 55. Kept.
- The own view in a separate first call that does not show the diagnoses (`DX_VIEW_CALL=1`). It does stop the
  copying (the pilot case's view became sepsis, otitis media, respiratory infection), but tuned fell 54 -> 48 and
  held-out 36 -> 30 (a typo silently corrected, a wrong code also judged as a wrong diagnosis). **Off**; D5 catches
  the pilot case without it.

Result (facts on, `DX_CONFIRM_RULE` off, `DX_VIEW_CALL` off): tuned 54/54, held-out 36/42, guideline 36/45 (the
severity cases 12/12; hypertension, malaria and tuberculosis without confirmation as in finding 8), live suite
unchanged (20 caught, 1 missed, 4 wrong). The held-out misses are issue 20 and the diabetes-without-a-blood-test case
(finding 8, waiting for the clinic). Copying the written diagnosis into the own view is a **model** target: training
pairs where the written diagnosis is wrong and the right answer is the case's own reading.

Clinic decisions (Dr. Israt, 2 Dec 2026, answered on the decision sheet with notes):
1. **Dx.missed** is a soft note (`concern_level` "note"), never an error, and only when a guideline fact backs it.
   Built without new rules: the model names the condition; code looks up that condition's facts by the same ICD
   lookup as for a written diagnosis (`code_for_text`); a second short call (`BACKING_TASK`, only when a candidate
   exists) asks whether a fact ties the problems to it; the note quotes the fact. `DX_MISSED=note` is the default;
   `1` shows it unchecked, `0` hides it. Spot checks: dengue (NS1, low platelets), acute coronary syndrome (chest
   pain, sweating) and tuberculosis (3-week cough, fever, weight loss) are backed; "brain tumour" for a headache is
   not and stays hidden.
2. **Hypertension from one clinic reading is not flagged**: the assistant enters BP in screening, possibly after
   several readings, and the app has one BP field. The guideline case now expects no alert.
3. **A certain diagnosis without the test its guideline requires is flagged**, also when the test is ordered but the
   result is not entered, for diseases she approves. `audit_pipeline/dx_test_needed.py` had the local model read
   each condition's diagnostic facts: 368 of 799 conditions tie the diagnosis to a test (51 from Bangladesh
   guidelines). The list is on an approval page; the approved codes become data the check reads, so the prompt
   names a disease only when the clinic approved it. Not wired in until she has approved.
4. Unreviewed facts: her choice (review the 50 most common first) was made without understanding the question; it
   was reworded and asked again. The facts stay on meanwhile.
5. Agree/disagree: yes, and learn without clicks too: an edit of the flagged line is agreement, an alert left
   unchanged after being seen is useful disagreement, an alert never seen is left out. The app already records
   like/dislike and the outcome of each alert (fixed, not acted on, gone on recheck); whether the doctor saw it is
   not recorded yet.

| # | Issue | Evidence | Training data needed |
|---|---|---|---|
| 20 | **A normal reading today against a reported symptom (Dx.hs.1).** "Fever" as the diagnosis for "Fever for 2 days" with 98.4 F today is called contradicted by the temperature. The principle "a normal reading at this visit does not speak against a symptom the patient reports having had" and the reference facts changed nothing. | Held-out 0/3, with and without knowledge. | Diagnoses of intermittent or reported symptoms with a normal reading at the visit, labelled not contradicted. |
| 21 | **Which symptoms a known disease explains (Dx.cc.1).** "Headache for 3 days" with BP 160/100 and "Uncontrolled hypertension" written is flagged as not explained. Whether the clinic accepts uncontrolled hypertension as the explanation of a headache is a clinic standard. | Tuned 0/3, with and without knowledge. | The clinic's decision, then complaints paired with chronic diseases, labelled explained or not. |
| 22 | **Knowledge index gaps.** Common names find no reference facts: "common cold", "uncontrolled hypertension" and "acute cystitis" typed without a code; about 10-17% of coded names in spot checks have a wrong code ("falls" -> a fall in hospital). | dx_knowledge spot checks; 10 of 32 test cases without references. | Not a model target: clinic-reviewed name -> code pairs for the common clinic diagnoses (the memory loop). |

## Next sections

Run the same method on Advice, then Rx, and add each section's unsolved issues here. Diagnosis next steps: the
clinic's decisions on `Dx.missed`, hypertension from one reading and using unreviewed facts in the pilot; an
agree/disagree button on alerts to start the memory (approved verdicts by ICD code, then preference pairs for
training).
