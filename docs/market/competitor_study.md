# PrescribeX: competitors, research gaps and market strategy (7 Dec 2026)

Companion to `PrescribeX_Competitors_Research_Gaps_Dec2026.pptx` (built by `build_competitor_deck.py`).

**Grades:** A = peer-reviewed, Q1 journal or top venue. B = other peer-reviewed or a large real-world report.
G = company, regulator or market data (facts, not effect sizes).

**Rule for inclusion:** a system is in real use (hospital, clinic or pharmacy), its effect is measured, and it was
still running in 2024–2026. Preprints, benchmarks and demos are left out of the comparison.

## 1. Problem size
| Fact | Source | Grade |
|---|---|---|
| Medication errors cost about US$ 42 bn a year; medication harm is about 50% of preventable harm | WHO, Medication Without Harm | G |
| Electronic ordering with checks: −48% chance of error per order | Radley et al., JAMIA 2013, https://academic.oup.com/jamia/article/20/3/470/2909193 | A |
| Dhaka private hospitals: antibiotics in 34–52%, polypharmacy in about 50–71% of prescriptions | Health Science Reports 2024 | B |

## 2. Deployed competitors and their evidence
| System | Evidence | Result | Grade |
|---|---|---|---|
| MedAware (outlier learning) | Schiff et al., JAMIA 2017 (747,985 outpatients) | 75% of reviewed alerts valid; 75% of those clinically useful | A |
| MedAware, inpatient | Segal et al., JAMIA 2019 (Sheba) | Alerts on 0.4% of orders; high acceptance | A |
| MedAware, US | Rozenblum et al., Jt Comm J Qual Patient Saf 2020 | 92% accurate, 79.7% valid, 68.2% missed by existing CDS; ≈ US$ 1.3 M modelled savings (BD-funded) | B |
| Pharmacist + LLM co-pilot | Ong et al., Cell Reports Medicine 2025 (91 scenarios, 16 specialties) | 61% errors found vs 46% pharmacist alone and 51% LLM alone; serious-harm errors 1.5× | A |
| MEDIC (Amazon Pharmacy) | Pais et al., Nature Medicine 2024 | Near-miss direction errors −33% (95% CI 26–40%) in production | A |
| PINCER | Avery et al., Lancet 2012, https://pubmed.gov/22357106/ | Fewer hazardous prescriptions in 72 practices; ≈ £75 per error avoided; NICE-backed | A |
| Penda Health AI Consult (OpenAI) | 39,849 visits, 15 clinics, https://openai.com/index/ai-clinical-copilot-penda-health/ | −16% diagnostic, −13% treatment errors; not randomised; peer review unconfirmed | B |
| Drug-rule alerts (FDB, Medi-Span, Micromedex) | JAMIA 2018; Poly et al., JMIR Med Inform 2020, https://medinform.jmir.org/2020/7/e15653/PDF | 73% overridden (JAMIA); 46.2–96.2% across studies | A / B |

Context (not compared head-to-head): Med-PaLM 2 (Nature Medicine 2025), AMIE (Nature 2025), Asgari et al.
npj Digit Med 2025 (hallucination 1.47%, omission 3.45%), ambient scribe RCT NEJM AI 2025
(https://ai.nejm.org/doi/abs/10.1056/AIoa2501000), local LLM prescription review in China (JMIR Med Inform 2026,
https://medinform.jmir.org/2026/1/e97520). NHS LLM medication review (arXiv 2512.21127) is a preprint: excluded.

## 3. Market strategies (grade G; figures from company or press sources, treat as estimates)
- **First Databank, Wolters Kluwer (Medi-Span, Lexidrug, UpToDate):** licences to record-system vendors and hospitals.
  UpToDate Expert AI launched Sept 2025 on ≈ 2,500 US hospitals' existing subscriptions.
- **OpenEvidence:** free for verified clinicians, paid by advertisers and CME; ≈ US$ 100 M revenue 2025, ≈ US$ 12 bn
  valuation Jan 2026 (https://medcitynews.com/2026/02/openevidence-healthcare-valuation/).
- **Abridge:** health-system contracts, built into Epic; US$ 5.3 bn valuation June 2025; 150–300+ systems.
- **MedAware:** health-system subscription, record-system marketplaces (athenahealth); ≈ US$ 12–21 M raised; current
  ownership not verified.
- **Penda + OpenAI:** research partnership inside the clinic's own software.

**Pattern:** free or bundled for the doctor, paid by the institution or a sponsor; distributed inside software the
doctor already opens.

## 4. Research gaps (absence of evidence as of 7 Dec 2026; re-check before submission)
1. Doctor-side AI check of the whole prescription (complaint → diagnosis → tests → medicines) in real care.
2. Small local model vs cloud models for medication safety with no data leaving the clinic.
3. Alert precision needed before doctors stop overriding.
4. Two-layer (fast check + careful review) vs one model on speed and safety.
5. Cost per prescription in a low-income setting (ours: 0.11–0.17 Tk, see `docs/CMED_technical_proposal.md`).

## 5. Patent and regulation (not legal advice)
- USPTO AI subject-matter eligibility update, 17 Jul 2024 (Examples 47–49):
  https://prod-web-alb-tg.uspto.gov/sites/default/files/documents/ai-sme-update-2024.pdf. Claims tied to a specific
  technical improvement or a specific treatment pass; abstract "AI analyses data" claims fail.
- US grace period: 1 year after the inventor's own disclosure (35 U.S.C. 102(b)(1)); most other countries have none,
  so file a provisional before publishing or presenting publicly.
- No US patent publication found for LLM-based whole-prescription checking (quick search only). Full search: CPC
  G16H 20/10, G16H 70; Google Patents; with an attorney.
- FDA clinical decision support: four non-device criteria (2022 guidance, https://fda.gov/media/162880/download,
  updated by the Jan 2026 final). Key: the clinician can independently review the basis of each recommendation.

## 6. Caveats
- Market figures are secondary sources. Penda's peer-review status and MedAware's current ownership are unverified.
- Ong 2025 used written case stories, not live prescriptions.
- PrescribeX's own figures (126 of 130 planted errors caught with 30 doctors) are internal rehearsals, not
  peer-reviewed.
