"""Prompt regression for the one-call section checks (cc_scenario.py, hx_scenario.py): expected alert kinds per
case, 3 runs each, on the base model via vLLM. Findings: docs/prompt_findings.md.

  python -m benchmark.prompt_regress out.json             tuned cases (used while writing the prompts)
  python -m benchmark.prompt_regress out.json --heldout   held-out cases (new wordings, never used for tuning)
All cases are synthetic.
"""
import json, os, sys, time
sys.path.insert(0, ".")
from audit_pipeline.app_server import load_env
load_env()
from transformers import AutoTokenizer
from audit_pipeline.vllm_provider import VLLMProvider
from audit_pipeline import cc_scenario as cc, hx_scenario as hx, inv_scenario as inv

p = VLLMProvider()
tok = AutoTokenizer.from_pretrained(os.environ["HF_MODEL"])
R = lambda age, sex, **kw: {"Age": age, "Gender": sex, **{k: v for k, v in kw.items()}}
CC = [  # (row, expected rule ids)
    (R("49", "M", Chief_Complaint="pregnancy for two days\nvaginal cramp\nfever"), {"CC.demo", "CC.3"}),
    (R("49", "M", Chief_Complaint="Pregnancy for 3 days\nFever\nknee joint pain for 3 weeks"), {"CC.demo", "CC.3", "CC.4"}),
    (R("49", "M", Chief_Complaint="Period pain for 2 days"), {"CC.demo"}),
    (R("30", "F", Chief_Complaint="Erectile dysfunction for 1 month"), {"CC.demo"}),
    (R("35", "F", Chief_Complaint="Fever\nTanim\nAnik\n56"), {"CC.3", "CC.1"}),
    (R("35", "F", Chief_Complaint="Fever\nEarpain"), {"CC.3", "CC.4"}),
    (R("42", "M", Chief_Complaint="Fever for 5 months"), {"CC.time"}),
    (R("42", "M", Chief_Complaint="Weight loss for 1 day"), {"CC.time"}),
    (R("50", "F", Chief_Complaint="Joint pain for 6 months\nCough for 3 months"), {"CC.4"}),
    (R("55", "M", Chief_Complaint="Chest pain for 2 hours"), {"CC.2"}),
    (R("40", "M", Chief_Complaint="Headache for 2 days\nRight knee pain for 1 week"), set()),
    (R("35", "F", Chief_Complaint="Fever for 3 days\nLeft ear pain for 2 days"), set()),
    (R("35", "F", Chief_Complaint="Fever for 3 days", Health_Screening="Temperature: 999 F, Pulse Rate: 88 bpm"), {"CC.hs"}),
    (R("35", "F", Chief_Complaint="Fever", Health_Screening="Temperature: 990 F"), {"CC.3", "CC.hs"}),
    (R("40", "M", Chief_Complaint="Cough for 2 days", Health_Screening="Temperature: 102 F"), {"CC.hs"}),
    (R("40", "M", Chief_Complaint="Fever for 2 days", Health_Screening="Temperature: 102 F, Pulse Rate: 120 bpm"), set()),
    (R("40", "M", Chief_Complaint="Itching for 1 week", Health_Screening="Blood Pressure: 190/120"), {"CC.hs"}),
    (R("40", "M", Chief_Complaint="Shortness of breath for 2 days", Health_Screening="SpO2: 88%"), {"CC.2"}),
    (R("35", "F", Chief_Complaint="", Health_Screening="Temperature: 999 F"), {"CC.hs"}),
    (R("35", "F", Chief_Complaint="", Health_Screening="Temperature: 101 F"), set()),
]
HX = [
    (R("49", "M", Chief_Complaint="fever", Past_History="Allergic\nG/H: High Pressure\nDiabetic\nSurgical History"), {"Hx.detail"}),
    (R("45", "M", Chief_Complaint="Cough for 5 days", Past_History="Hysterectomy"), {"Hx.context.demo"}),
    (R("50", "F", Chief_Complaint="Headache for 3 days", Past_History="Hypertension for 5 years\nDiabetes mellitus for 3 years", Health_Screening="Blood Pressure: 150/95"), set()),
    (R("25", "M", Chief_Complaint="Thirst for 1 week", Past_History="Diabetes for 30 years"), {"Hx.time.plausibility"}),
    (R("36", "F", Chief_Complaint="Cough for 5 days", Past_History="Asthma for 6 years", On_Examination="Anemia (Absent)", Systemic_Examination="Lung (NAD), Heart (NAD)"), set()),
    (R("60", "M", Chief_Complaint="Chest pain for 1 day", Past_History="Heart disease\nHTN\nHypertension"), {"Hx.detail", "Hx.duplicate"}),
    (R("40", "F", Chief_Complaint="Fever for 3 days", Past_History="Tanim\nDM for 5 years"), {"Hx.term.unclear"}),
    (R("30", "F", Chief_Complaint="Lower abdominal pain for 2 days", Past_History="Caesarean section 2 years back\nDrug allergy"), {"Hx.detail"}),
    (R("55", "M", Chief_Complaint="Breathlessness for 3 days", Past_History="Never had any lung disease\nCOPD for 10 years", Systemic_Examination="Lung (Abnormal: wheeze both sides)"), "dup-or-conflict"),
    (R("8", "F", Chief_Complaint="Cough for 3 days", Past_History="Menopause"), {"Hx.context.demo"}),
    (R("35", "M", Chief_Complaint="Fever for 2 days", Past_History="Appendectomy 2010\nTB treated 2018\nSmoker"), set()),
    (R("50", "M", Chief_Complaint="Knee pain for 3 weeks", Past_History="Peptic ulcer for 3 years"), set()),
    (R("62", "M", Chief_Complaint="Palpitation for 2 days", Past_History="Atrial fibrillation for 2 years\nKidney problem"), {"Hx.detail"}),
]
HELDOUT_CC = [
    (R("62", "M", Chief_Complaint="Sudden headache for 1 hour"), {"CC.2"}),
    (R("45", "F", Chief_Complaint="Breathing difficulty for 1 day"), {"CC.2"}),
    (R("40", "M", Chief_Complaint="Abdominal pain for 3 hours"), {"CC.2"}),
    (R("40", "M", Chief_Complaint="Severe abdominal pain for 3 hours"), set()),
    (R("40", "M", Chief_Complaint="Abdominal pain for 2 weeks"), set()),
    (R("30", "F", Chief_Complaint="Burning micturition for 3 days"), set()),
    (R("30", "F", Chief_Complaint="Toothache for 2 days"), {"CC.4"}),
    (R("30", "F", Chief_Complaint="Swelling of eyelid for 2 days"), {"CC.4"}),
    (R("50", "M", Chief_Complaint="Pain in the left hip for 1 month"), set()),
    (R("35", "M", Chief_Complaint="Loose motion for 2 years"), {"CC.time"}),
    (R("28", "F", Chief_Complaint="Testicular pain for 2 days"), {"CC.demo", "CC.4"}),
    (R("30", "M", Chief_Complaint="Jor for 3 din"), set()),
    (R("30", "M", Chief_Complaint="Matha betha"), {"CC.3"}),
    (R("30", "M", Chief_Complaint="Ate rice for two days"), {"CC.1"}),
    (R("30", "M", Chief_Complaint="Report collection"), set()),
    (R("30", "M", Chief_Complaint="Cough\nRahim"), {"CC.3", "CC.1"}),
    (R("60", "F", Chief_Complaint="Dizziness for 2 days", Health_Screening="Blood Pressure: 80/50"), set()),
    (R("30", "M", Chief_Complaint="Vomiting for 1 day", Health_Screening="SpO2: 85%"), {"CC.hs"}),
    (R("30", "M", Chief_Complaint="Body ache for 2 days", Health_Screening="Pulse Rate: 1100 bpm"), {"CC.hs"}),
]
HELDOUT_HX = [
    (R("40", "F", Chief_Complaint="Rash for 2 days", Past_History="Penicillin allergy"), set()),
    (R("40", "F", Chief_Complaint="Fever for 2 days", Past_History="Allergy to sulfa drugs - rash\nHypothyroidism on thyroxine"), set()),
    (R("40", "M", Chief_Complaint="Fever for 2 days", Past_History="Operation done 5 years back"), {"Hx.detail"}),
    (R("50", "F", Chief_Complaint="Fever for 2 days", Past_History="Prostatectomy"), {"Hx.context.demo"}),
    (R("40", "M", Chief_Complaint="Cough for 2 weeks", Past_History="TB in 2035"), {"Hx.time.plausibility"}),
    (R("45", "F", Chief_Complaint="Pain abdomen for 2 days", Past_History="Gall bladder operation\nSugar\nPressure"), set()),
    (R("50", "M", Chief_Complaint="Cough for 2 weeks", Past_History="Non smoker\nSmoker 20 pack years"), {"Hx.duplicate"}),
    (R("50", "M", Chief_Complaint="Yellow eyes for 1 week", Past_History="Liver problem"), {"Hx.detail"}),
    (R("40", "M", Chief_Complaint="Cough for 3 weeks", Past_History="Pulmonary TB 2 years back, completed treatment"), set()),
    (R("65", "M", Chief_Complaint="Headache for 2 days", Past_History="Stroke 1 year back", Systemic_Examination="Heart (NAD)"), set()),
    (R("30", "F", Chief_Complaint="Wheeze for 2 days", Past_History="Asthma since childhood\nBronchial asthma\nBA"), {"Hx.duplicate"}),
    (R("45", "F", Chief_Complaint="Fever for 2 days", Past_History="Hysterectomy 2015\nRahim"), {"Hx.term.unclear"}),
    (R("20", "M", Chief_Complaint="Thirst for 1 week", Past_History="Diabetes since 1990"), {"Hx.time.plausibility"}),
]


PV_CBC = "- 27 Nov 2026 (5 days ago); complaints: Fever for 2 days; diagnosis: Viral fever; tests ordered: CBC; results: CBC: Normal."
INV = [
    (R("25", "F", Chief_Complaint="Fever for 3 days\nHeadache for 3 days", Investigation="Chest X-ray"), {"Inv.relevance"}),
    (R("55", "M", Chief_Complaint="Frequent urination for 2 months", Investigation="HbA1c, Fasting blood sugar", Diagnosis="Type 2 diabetes mellitus"), set()),
    (R("35", "M", Chief_Complaint="Burning micturition for 3 days", Investigation="Urine R/E", Diagnosis="Acute cystitis"), set()),
    (R("30", "F", Chief_Complaint="Cough for 3 days", Investigation="CBX"), {"Inv.term.unrecognized"}),
    (R("40", "M", Chief_Complaint="Lower abdominal pain for 1 week", Investigation="Pap smear"), {"Inv.demo.1"}),
    (R("28", "F", Chief_Complaint="Headache for 2 days", On_Examination="Anemia (Absent)", Investigation="CBC"), {"Inv.relevance"}),
    (R("30", "M", Chief_Complaint="Fever for 7 days", Investigation="CBC", Diagnosis="Suspected typhoid fever"), {"Inv.dx"}),
    (R("45", "M", Chief_Complaint="Cough for 4 weeks", Investigation="CBC"), set()),  # regional test not asked (finding)
    (R("30", "M", Chief_Complaint="Fever for 3 days", Investigation="CBC", Prior_Visits=PV_CBC), {"Inv.followup.redundant"}),
    (R("35", "F", Chief_Complaint="Headache for 1 month", Investigation="CT scan of brain", Diagnosis="Tension headache"), {"Inv.relevance"}),
    (R("60", "M", Chief_Complaint="Headache for 2 days", Past_History="Hypertension for 10 years", Health_Screening="Blood Pressure: 160/100", Investigation="S. creatinine, Lipid profile, ECG"), set()),
    (R("26", "F", Chief_Complaint="Routine antenatal check-up", ANC_Notes="24 weeks pregnant", Investigation="OGTT"), set()),
]
HELDOUT_INV = [
    (R("30", "M", Chief_Complaint="Fever for 2 days", Investigation="Platelet count, NS1 antigen"), set()),
    (R("40", "F", Chief_Complaint="Pain abdomen for 3 days", Investigation="USG of whole abdomen"), set()),
    (R("35", "F", Chief_Complaint="Weight gain for 3 months\nTiredness for 3 months", Investigation="Thyroid function test"), set()),
    (R("50", "M", Chief_Complaint="Left knee pain for 2 weeks", Investigation="X-ray left knee"), set()),
    (R("30", "F", Chief_Complaint="Burning micturition for 3 days", Investigation="X-ray chest"), {"Inv.relevance"}),
    (R("30", "F", Chief_Complaint="Infertility for 2 years", Investigation="Semen analysis"), {"Inv.demo.1"}),
    (R("50", "M", Chief_Complaint="Leg swelling for 1 week", Investigation="S. createnine"), {"Inv.term.unrecognized"}),
    (R("30", "M", Chief_Complaint="Cough for 3 days", Investigation="Xyz test"), {"Inv.term.unrecognized"}),
    (R("25", "M", Chief_Complaint="Fever with chills for 4 days", Investigation="CBC", Diagnosis="Suspected malaria"), {"Inv.dx"}),
    (R("55", "M", Chief_Complaint="Follow up of diabetes", Investigation="HbA1c", Prior_Visits="- 18 Nov 2026 (14 days ago); diagnosis: Type 2 diabetes mellitus; tests ordered: HbA1c; results: HbA1c: 8.2%."), {"Inv.followup.redundant"}),
    (R("55", "M", Chief_Complaint="Follow up of diabetes", Investigation="HbA1c", Prior_Visits="- 05 Sep 2026 (88 days ago); diagnosis: Type 2 diabetes mellitus; tests ordered: HbA1c; results: HbA1c: 8.2%."), set()),
    (R("5", "F", Chief_Complaint="Fever for 2 days", Investigation="CBC, NS1 antigen"), set()),
    (R("40", "F", Chief_Complaint="Weakness for 2 months", On_Examination="Anemia (Absent)", Investigation="Hb%"), set()),
    (R("55", "M", Chief_Complaint="Chest pain for 2 hours", Investigation="ECG, Troponin I"), set()),
]
if "--heldout" in sys.argv:
    CC, HX, INV = HELDOUT_CC, HELDOUT_HX, HELDOUT_INV
out = {"cases": [], "tokens": {}}
ONLY = next((a.split("=", 1)[1].upper().split(",") for a in sys.argv if a.startswith("--only=")), ["CC", "HX", "INV"])
for name, cases, fn, build in (("CC", CC, cc.audit_complaints, cc.build_messages), ("HX", HX, hx.audit_history, hx.build_messages), ("INV", INV, inv.audit_investigations, inv.build_messages)):
    if name not in ONLY:
        continue
    m = build(cases[0][0]); out["tokens"][name] = len(tok(m[0]["content"] + m[1]["content"])["input_ids"])
    for row, want in cases:
        runs, times = [], []
        for _ in range(3):
            t = time.perf_counter(); r = fn(p, row); times.append(time.perf_counter() - t)
            runs.append(sorted({f["rule_id"] for f in r["findings"]}) if r else None)
        ok = sum((set(x or []) in ({"Hx.duplicate"}, {"Hx.context.conflict"})) if want == "dup-or-conflict" else set(x or []) == want for x in runs)
        text = (fn(p, row) or {}).get("findings", [])
        out["cases"].append({"check": name, "input": row.get({"CC": "Chief_Complaint", "HX": "Past_History", "INV": "Investigation"}[name]),
                             "want": want if isinstance(want, str) else sorted(want), "runs": runs, "ok": ok, "time": sum(times) / 3, "why": [f["why"] for f in text]})
        print(f"{name} {ok}/3 {sum(times)/3:.2f}s {row.get({'CC': 'Chief_Complaint', 'HX': 'Past_History', 'INV': 'Investigation'}[name], '')!r:60.60} want={want if isinstance(want, str) else sorted(want)} got={runs[0]}")
for name in ONLY:
    cs = [c for c in out["cases"] if c["check"] == name]
    print(f"== {name}: {sum(c['ok'] for c in cs)}/{3 * len(cs)} runs right | mean {sum(c['time'] for c in cs)/len(cs):.2f}s | prompt {out['tokens'][name]} tokens")
json.dump(out, open(sys.argv[1], "w", encoding="utf-8"), indent=1)
