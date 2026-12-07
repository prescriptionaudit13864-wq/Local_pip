"""Competitor and research-gap study deck (style of Progress_Update_December.pptx).

    python docs/market/build_competitor_deck.py
Sources and grades: docs/market/competitor_study.md. Writes PrescribeX_Competitors_Research_Gaps_Dec2026.pptx here.
"""

from __future__ import annotations

import sys
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE.parent / "scalability"))
from deck_kit import BLUE, GREEN, GREY, INK, ORANGE, ORANGE_TXT, RED, TINT, WHITE, Deck, PP_ALIGN  # noqa: E402

OUT = HERE / "PrescribeX_Competitors_Research_Gaps_Dec2026.pptx"
N = 15
d = Deck("PrescribeX · competitors and gaps", HERE.parent / "scalability" / "prescribex_logo.png", N)


def step(k, label):
    return f"Step {k} of {N}: {label}"


# 1 ------------------------------------------------------------------------------------------------ title
d.title_slide("PrescribeX", "Who else checks prescriptions, and where can we lead?",
              "Deployed competitors, their evidence, market strategies and research gaps",
              "Only systems in real use with peer-reviewed evidence (Q1 journal or top venue) are compared",
              "Presenter: Tanim   ·   December 2026")

# 2 ------------------------------------------------------------------------------------------------ bottom line
s = d.slide(step(1, "The answer first"),
            "No deployed system checks the whole prescription as the doctor writes it, privately, in a low-income setting",
            "Source: steps 3 to 12; sources and grades in docs/market/competitor_study.md")
cards = [("4 kinds", "of competitors: drug-rule databases, machine-learning outlier alerts, AI co-pilots for "
          "pharmacists, AI answer engines"),
         ("46–96%", "of classic drug alerts are overridden by doctors: too many, too little context (JMIR Med Inform 2020)"),
         ("1.3–1.5×", "better error-catching when a pharmacist works with an AI co-pilot (Cell Rep Med 2025)"),
         ("0", "Q1 studies of a doctor-side AI prescription check in South Asia: our opening")]
for i, (big, small) in enumerate(cards):
    d.card(d.p.slides[-1], 0.6 + i * 3.08, 1.75, 2.9, 2.2, big, small, big_size=30)
d.bullets(s, 0.6, 4.3, 12.1, 2.5, [
    "Everyone checks medicines; almost no one checks whether the medicine fits the complaint, the diagnosis and the "
    "tests: the gap PrescribeX already covers section by section",
    "The winners grew by fitting the doctor's workflow (inside the record system, free for doctors, answers in "
    "seconds) and by publishing real-world evidence early",
    "Our next step is the same: a prospective pilot study in Bangladesh clinics, and a US provisional patent filed "
    "before we publish"], 14)

# 3 ------------------------------------------------------------------------------------------------ method
s = d.slide(step(2, "How we searched"), "We kept only systems that run in real care and have strong evidence",
            "Source: PubMed/PMC, journal sites, FDA, USPTO, WHO, company reports; searched 7 Dec 2026")
rows = [["Grade", "Meaning", "Examples used"],
        ["A", "Peer-reviewed, Q1 journal or top venue", "JAMIA, Nature Medicine, Nature, Cell Rep Med, Lancet, npj Digit Med, NEJM AI"],
        ["B", "Peer-reviewed lower tier, or large real-world report", "Jt Comm J Qual Patient Saf, JMIR Med Inform, Penda/OpenAI 40,000-visit study"],
        ["G", "Company, regulator or market data (facts, not effect)", "FDA, USPTO, WHO, company releases, funding reports"]]
d.table(s, 0.6, 1.7, 7.4, rows, col_w=[0.9, 3.0, 3.5], size=12, row_h=0.72)
d.box(s, 8.3, 1.7, 4.4, 4.9, TINT)
d.text(s, 8.45, 1.8, 4.1, 0.4, "Included", 16, True, ORANGE_TXT)
d.bullets(s, 8.45, 2.25, 4.1, 1.8, ["Used in real hospitals, clinics or pharmacies", "Effect measured on real or "
                                     "expert-built cases", "Still running in 2024–2026"], 13)
d.text(s, 8.45, 4.05, 4.1, 0.4, "Left out", 16, True, ORANGE_TXT)
d.bullets(s, 8.45, 4.5, 4.1, 2.0, ["Preprints and benchmarks only (e.g. RxBench)", "Demos without users",
                                    "Symptom checkers for patients (different job)"], 13)
d.text(s, 0.6, 4.85, 7.4, 1.7, ["Search terms: medication / prescribing error detection, clinical decision support, "
                                "alert override, machine learning and large language model medication safety, "
                                "clinical AI market, FDA CDS guidance, USPTO AI eligibility."], 13, False, GREY)

# 4 ------------------------------------------------------------------------------------------------ problem size
s = d.slide(step(3, "Why this market matters"), "Medication errors are the largest preventable harm in health care",
            "Source: WHO Medication Without Harm (G); Radley et al., JAMIA 2013 (A); Health Sci Rep 2024, Dhaka (B)")
for i, (big, small) in enumerate([
        ("US$ 42 bn", "yearly global cost of medication errors, about 1% of all health spending (WHO)"),
        ("50%", "of all preventable harm in health care is medication harm; most starts at prescribing (WHO)"),
        ("−48%", "chance of an error on each order when it goes through electronic ordering with checks (JAMIA 2013)"),
        ("52–71%", "of private-hospital prescriptions in Dhaka carry antibiotics / polypharmacy (2024)")]):
    x, y = 0.6 + (i % 2) * 6.15, 1.7 + (i // 2) * 2.3
    d.card(s, x, y, 5.95, 2.05, big, small, big_size=32)
d.text(s, 0.6, 6.4, 12.1, 0.5, "Bangladesh has little published research on prescription errors: the local evidence "
       "base is thin, which is a gap and an opportunity.", 13, True, ORANGE_TXT)

# 5 ------------------------------------------------------------------------------------------------ landscape
s = d.slide(step(4, "The landscape"), "Four kinds of systems do parts of our job; none does all of it",
            "Source: step 5; docs/market/competitor_study.md")
fams = [("1  Drug-rule databases", "First Databank, Medi-Span / Lexidrug (Wolters Kluwer), Micromedex", "Fixed rules "
         "inside the record system: interactions, allergy, dose ranges"),
        ("2  Machine-learning outlier alerts", "MedAware (Israel)", "Learns what is usual from millions of records; "
         "flags unusual prescriptions"),
        ("3  AI co-pilots for medication review", "Duke-NUS / Singapore General co-pilot; Amazon Pharmacy MEDIC; "
         "Chinese hospital pre-review", "An LLM reads the order and the patient, a pharmacist decides"),
        ("4  AI answer engines and visit co-pilots", "OpenEvidence, UpToDate Expert AI, ClinicalKey AI; Penda Health "
         "AI Consult (Kenya)", "The doctor asks or the AI watches the visit; answers with sources")]
for i, (head, who, how) in enumerate(fams):
    x, y = 0.6 + (i % 2) * 6.15, 1.7 + (i // 2) * 2.45
    d.box(s, x, y, 5.95, 2.25, TINT)
    d.text(s, x + 0.15, y + 0.1, 5.65, 0.45, head, 17, True, ORANGE_TXT)
    d.text(s, x + 0.15, y + 0.6, 5.65, 0.75, who, 13, True, INK)
    d.text(s, x + 0.15, y + 1.35, 5.65, 0.85, how, 13, False, GREY)

# 6 ------------------------------------------------------------------------------------------------ evidence table
s = d.slide(step(5, "The evidence, side by side"), "The strongest results come from AI working with people, not alone",
            "Source: references 4–12 (grades in brackets)")
rows = [["System", "Where it runs", "Best evidence", "Headline result"],
        ["MedAware", "Sheba (Israel), US health systems, athenahealth", "JAMIA 2017, 2019 (A); JCJQPS 2020 (B)",
         "75% of alerts valid; 68% missed by rule systems; 0.4% of orders alerted"],
        ["Pharmacist + LLM co-pilot", "Singapore General Hospital (study)", "Cell Rep Med 2025 (A)",
         "61% errors found vs 46% pharmacist alone; serious-harm errors 1.5×"],
        ["MEDIC (Amazon Pharmacy)", "Online pharmacy, in production", "Nature Medicine 2024 (A)",
         "Near-miss direction errors −33%"],
        ["PINCER (pharmacist + IT)", "72 UK practices; NICE guidance", "Lancet 2012 (A)",
         "Fewer hazardous prescriptions; about £75 per error avoided"],
        ["AI Consult (Penda + OpenAI)", "15 clinics, Nairobi", "40,000-visit real-world study (B)",
         "Diagnostic errors −16%, treatment errors −13%"],
        ["Drug-rule alerts (FDB, Medi-Span)", "Most US/UK record systems", "JAMIA 2018 (A); review 2020 (B)",
         "73% of alerts overridden; 46–96% across studies"]]
d.table(s, 0.6, 1.65, 12.1, rows, col_w=[2.6, 3.0, 2.6, 3.9], size=12, row_h=0.66)

# 7 ------------------------------------------------------------------------------------------------ chart
s = d.slide(step(6, "Human plus AI"), "A pharmacist with an AI co-pilot finds a third more errors than alone",
            "Source: Ong et al., Cell Reports Medicine 2025 (A): 91 error scenarios, 40 cases, 16 specialties")
d.bar_chart(s, 0.6, 1.6, 7.0, 4.9, ["Pharmacist alone", "AI alone", "Pharmacist + AI"],
            [("Errors correctly found (%)", [46, 51, 61])], y_title="% of prescribing errors found", legend=False,
            colors=[ORANGE])
d.bullets(s, 8.0, 1.7, 4.7, 4.9, [
    "Best model in the study: retrieval-augmented LLM over drug references",
    "Limits: written case stories, not live prescriptions; pharmacist side, after the doctor has written",
    "Lesson for us: show the AI's reason and let the clinician decide; this is also what keeps CDS outside FDA "
    "device rules (step 12)",
    "PrescribeX works one step earlier: at the doctor, while writing"], 14)

# 8 ------------------------------------------------------------------------------------------------ gaps per competitor
s = d.slide(step(7, "Their weak points"), "Each approach has a gap that real users feel",
            "Source: references 4–16")
rows = [["Approach", "Gap", "Why it matters"],
        ["Drug-rule databases", "No patient context; alert overload", "Doctors stop reading alerts; real errors pass"],
        ["Outlier learning (MedAware)", "Needs millions of local records; flags unusual, not wrong", "Cannot start in a new country; common errors look normal"],
        ["LLM co-pilots", "Tested on case stories; pharmacist side; mostly cloud models", "Patient data leaves the hospital; no live trial"],
        ["Answer engines", "Doctor must ask; does not read the prescription", "Misses errors nobody thought to ask about"],
        ["Visit co-pilots (Penda)", "Not randomised; alerts ignored in 2 deaths", "Uptake and trust decide the benefit"],
        ["All of them", "Little evidence in South Asia; English, US/UK drugs", "Local brands, guidelines and costs differ"]]
d.table(s, 0.6, 1.65, 12.1, rows, col_w=[2.9, 4.6, 4.6], size=13, row_h=0.66)

# 9 ------------------------------------------------------------------------------------------------ market strategies
s = d.slide(step(8, "How they win the market"), "Winners sit inside the doctor's daily tools and prove value early",
            "Source: company releases and funding reports (G); Wolters Kluwer 2025; OpenEvidence 2025–26; Abridge 2025")
rows = [["Company", "Who pays", "How it reaches doctors", "Scale"],
        ["First Databank, Wolters Kluwer", "Licence to record-system vendors and hospitals", "Built into Epic, Oracle etc.", "Most US hospitals"],
        ["UpToDate Expert AI", "Upsell to existing subscribers ($699/yr tier)", "AI added to a tool doctors already use", "≈ 2,500 US hospitals (2025)"],
        ["OpenEvidence", "Advertisers and CME; free for doctors", "Doctor-to-doctor spread, mobile", "≈ US$ 100 M revenue 2025; US$ 12 bn value"],
        ["Abridge (AI scribe)", "Health-system contracts", "Built into Epic", "150–300+ systems; US$ 5.3 bn value"],
        ["MedAware", "Health-system subscription", "Record-system marketplaces, research partners", "Small; ≈ US$ 12–21 M raised"],
        ["Penda + OpenAI", "Clinic network (research partnership)", "Inside the clinic's own software", "15 clinics"]]
d.table(s, 0.6, 1.65, 12.1, rows, col_w=[2.6, 3.4, 3.4, 2.7], size=12, row_h=0.64)
d.text(s, 0.6, 6.25, 12.1, 0.6, "Pattern: free or bundled for the doctor, paid by the institution or a sponsor; "
       "distribution through software the doctor already opens every day.", 13, True, ORANGE_TXT)

# 10 ----------------------------------------------------------------------------------------------- matrix
s = d.slide(step(9, "Where PrescribeX stands"), "PrescribeX covers more of the prescription; our weak side is evidence",
            "Source: steps 5–8; PrescribeX technical documentation and test reports (7 Dec 2026)")
Y, P, X = "Yes", "Partly", "No"
rows = [["What is checked or offered", "Drug rules", "MedAware", "LLM co-pilot", "Answer engines", "PrescribeX"],
        ["Medicine safety (dose, interactions, duplicates)", Y, Y, Y, P, Y],
        ["Medicine fits complaint, diagnosis and tests", X, P, P, X, Y],
        ["Checks while the doctor writes (< 10 s)", Y, Y, X, X, Y],
        ["Reason given for every alert", P, X, Y, Y, Y],
        ["Runs locally: no patient data leaves", Y, P, X, X, Y],
        ["Local brands and guidelines (Bangladesh)", X, X, X, X, Y],
        ["Peer-reviewed real-world evidence", Y, Y, Y, P, X],
        ["Used at scale", Y, P, P, Y, X]]
gt = d.table(s, 0.6, 1.65, 12.1, rows, col_w=[4.1, 1.5, 1.5, 1.6, 1.7, 1.7], size=12, row_h=0.52)
for r in range(1, len(rows)):
    for c in range(1, 6):
        run = gt.cell(r, c).text_frame.paragraphs[0].runs[0]
        run.font.bold = True
        run.font.color.rgb = {Y: GREEN, P: ORANGE_TXT, X: RED}[rows[r][c]]
d.text(s, 0.6, 6.4, 12.1, 0.5, "PrescribeX evidence so far: planted-error rehearsals (126 of 130 caught with 30 doctors) "
       "and held-out tests with 95% CIs: internal, not yet peer-reviewed.", 12, False, GREY)

# 11 ----------------------------------------------------------------------------------------------- improvements
s = d.slide(step(10, "What we take from them"), "Six changes turn their lessons into our advantage",
            "Source: steps 5–9")
items = [("Prove it in real clinics", "Stepped-wedge pilot study: errors that reach the patient, alert acceptance, "
          "time; target JAMIA / npj Digit Med / Lancet Digit Health", "PINCER, Penda"),
         ("Few, precise alerts", "Track alert rate and override rate; aim near MedAware's 0.4% of orders and show "
          "only reliable alert types", "Alert-fatigue studies"),
         ("Human decides, AI explains", "Every alert shows its facts and reason; doctor and pharmacist co-pilot "
          "view", "Ong 2025, FDA CDS rule"),
         ("Learn from edits", "Doctors' accept/ignore and edits become feedback for the next model", "MedAware, Penda"),
         ("Free for doctors, paid by institutions", "Through CMED and e-prescription platforms; hospital licence "
          "per prescription (cost ≈ 0.11–0.17 Tk)", "OpenEvidence, UpToDate"),
         ("Plug into record systems", "Open API (v1 done) and FHIR medication resources; Docker install for "
          "hospitals", "FDB, Abridge")]
for i, (head, body, src) in enumerate(items):
    x, y = 0.6 + (i % 3) * 4.1, 1.7 + (i // 3) * 2.55
    d.box(s, x, y, 3.9, 2.35, TINT)
    d.text(s, x + 0.12, y + 0.08, 3.66, 0.45, head, 15, True, ORANGE_TXT)
    d.text(s, x + 0.12, y + 0.55, 3.66, 1.4, body, 12)
    d.text(s, x + 0.12, y + 1.95, 3.66, 0.35, "From: " + src, 11, False, GREY)

# 12 ----------------------------------------------------------------------------------------------- research gaps
s = d.slide(step(11, "Research gaps we can publish on"), "Five open questions no Q1 paper has answered yet",
            "Source: steps 5–8; searches 7 Dec 2026 (absence of evidence, to be re-checked before submission)")
rows = [["#", "Research gap", "PrescribeX study"],
        ["1", "Does a doctor-side AI check of the whole prescription (complaint to medicine) cut errors in real care?",
         "Prospective pilot in Bangladesh clinics"],
        ["2", "Can a small local model match cloud models on medication safety with no data leaving the clinic?",
         "Local 12B vs cloud models on the same held-out set"],
        ["3", "How precise must alerts be before doctors stop overriding them?", "Alert acceptance vs precision, per alert type"],
        ["4", "Does a two-layer design (fast check + careful review) beat one model on speed and safety?",
         "Layer ablation, latency under load"],
        ["5", "What does AI prescription checking cost per prescription in a low-income setting?",
         "Measured cost: 0.11–0.17 Tk at 500–1,000 doctors"]]
d.table(s, 0.6, 1.65, 12.1, rows, col_w=[0.5, 7.4, 4.2], size=13, row_h=0.78)

# 13 ----------------------------------------------------------------------------------------------- patent and FDA
s = d.slide(step(12, "US patent and FDA"), "Patent the specific method, not the idea of AI checking prescriptions",
            "Source: USPTO AI eligibility update, 17 Jul 2024 (G); FDA CDS guidance, Jan 2026 (G); "
            "35 U.S.C. 102(b)(1). Not legal advice")
d.box(s, 0.6, 1.7, 5.95, 4.95, TINT)
d.text(s, 0.75, 1.8, 5.65, 0.4, "Patent", 17, True, ORANGE_TXT)
d.bullets(s, 0.75, 2.25, 5.65, 4.3, [
    "Prior art already covers 'AI flags prescription errors' (MedAware, MEDIC, Ong 2025)",
    "USPTO 2024: an AI claim must be tied to a specific technical improvement; abstract ideas fail",
    "Candidate claims: two-layer check on one GPU (adapter switch), section-by-section audit while writing with a "
    "4-second never-block reply, facts-first reasoning per section",
    "US allows 1 year after our own paper; most countries allow none: file a provisional before publishing"], 13)
d.box(s, 6.75, 1.7, 5.95, 4.95, TINT)
d.text(s, 6.9, 1.8, 5.65, 0.4, "FDA (for a US launch)", 17, True, ORANGE_TXT)
d.bullets(s, 6.9, 2.25, 5.65, 4.3, [
    "Clinical decision support is not a regulated device only if it meets all four FDA criteria",
    "Key criterion: the clinician can independently review the basis of each recommendation",
    "Our design fits: every alert shows its facts and reason, and the doctor decides",
    "Plan a regulatory review before US use; Bangladesh rules (DGDA) to be checked too"], 13)

# 14 ----------------------------------------------------------------------------------------------- 90-day plan
s = d.slide(step(13, "Next 90 days"), "Evidence, patent and partners, in that order",
            "Source: this deck; team plan (Team_Plan_v2.xlsx)")
plan = [("Dec", "Prior-art search with the university tech-transfer office; draft provisional claims"),
        ("Jan", "File the US provisional; register the pilot study protocol; ethics approval"),
        ("Feb", "Pilot starts in CMED clinics: alert acceptance, errors caught, time per prescription"),
        ("Mar", "First results; paper draft for a Q1 journal; hospital licence offer")]
for i, (m, t) in enumerate(plan):
    x = 0.6 + i * 3.08
    d.box(s, x, 1.9, 2.9, 0.7, ORANGE)
    d.text(s, x, 1.98, 2.9, 0.55, m, 20, True, WHITE, PP_ALIGN.CENTER)
    d.box(s, x, 2.6, 2.9, 2.4, TINT)
    d.text(s, x + 0.12, 2.72, 2.66, 2.2, t, 14)
    if i < 3:
        d.arrow(s, x + 2.9, 2.25, x + 3.08, 2.25)
d.bullets(s, 0.6, 5.35, 12.1, 1.4, [
    "Decision needed: who leads the patent filing (university or company), and budget for an attorney",
    "Risk: publishing or showing the method publicly before filing loses protection outside the US"], 14)

# 15 ----------------------------------------------------------------------------------------------- open points
s = d.slide(step(14, "What this study cannot tell us yet"), "Market numbers are estimates; our own evidence is the missing piece",
            "Source: this deck")
cols = [("Solid", ["Peer-reviewed effects (grade A)", "Where competitors run", "FDA and USPTO rules as written"]),
        ("Estimates", ["Funding, revenue, user counts (company or press)", "Bangladesh error rates (few studies)",
                       "Our cost per prescription (assumed prices)"]),
        ("To check next", ["Full patent search (Google Patents, CPC G16H 20/10, G16H 70)", "Bangladesh medical-device "
                           "rules for software", "Competitor plans for South Asia"])]
for i, (head, its) in enumerate(cols):
    x = 0.6 + i * 4.1
    d.box(s, x, 1.7, 3.9, 0.5, ORANGE)
    d.text(s, x + 0.1, 1.75, 3.7, 0.4, head, 15, True, WHITE)
    d.box(s, x, 2.2, 3.9, 4.3, TINT)
    d.bullets(s, x + 0.1, 2.35, 3.7, 4.1, its, 13)

# 16 ----------------------------------------------------------------------------------------------- references
s = d.slide(step(15, "References"), "Evidence used (A = Q1 / top venue, B = other peer-reviewed or large real-world, G = other)",
            "Links: docs/market/competitor_study.md")
refs = ["WHO. Medication Without Harm (G)", "Radley DC et al. CPOE and medication errors. JAMIA 2013 (A)",
        "Health Sci Rep 2024. Prescriptions in Dhaka hospitals (B)",
        "Schiff GD et al. Outlier detection for medication errors. JAMIA 2017 (A)",
        "Segal G et al. ML-based CDS, inpatient. JAMIA 2019 (A)", "Rozenblum R et al. ML system for prescribing errors. "
        "Jt Comm J Qual Patient Saf 2020 (B)", "Ong JCL et al. LLM CDS for medication safety, 16 specialties. "
        "Cell Rep Med 2025 (A)", "Pais C et al. MEDIC, LLMs prevent direction errors. Nature Medicine 2024 (A)",
        "Avery AJ et al. PINCER trial. Lancet 2012 (A)", "Penda Health / OpenAI. AI Consult, 39,849 visits, 2025 (B)",
        "JAMIA 2018. Inpatient medication alert overrides (A)", "Poly TN et al. Alert override review. JMIR Med Inform "
        "2020 (B)", "Singhal K et al. Med-PaLM 2. Nature Medicine 2025 (A)", "Tu T et al. AMIE. Nature 2025 (A)",
        "Asgari E et al. Hallucination and safety framework. npj Digit Med 2025 (A)",
        "Ambient AI scribes randomised trial. NEJM AI 2025 (A)", "JMIR Med Inform 2026. Local LLM prescription "
        "review, China (B)", "USPTO AI eligibility update 2024; FDA CDS guidance 2026 (G)",
        "Wolters Kluwer, OpenEvidence, Abridge, MedAware releases and funding reports (G)"]
half = (len(refs) + 1) // 2
for i, chunk in enumerate((refs[:half], refs[half:])):
    d.text(s, 0.6 + i * 6.15, 1.6, 5.95, 5.25, [[(f"{j + 1 + i * half}. ", {"bold": True, "color": ORANGE_TXT}),
                                                (t, {})] for j, t in enumerate(chunk)], 11)

d.save(OUT)
print("wrote", OUT, "slides:", d.n)
