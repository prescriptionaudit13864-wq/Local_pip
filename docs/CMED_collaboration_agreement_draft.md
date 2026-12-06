# Collaboration agreement (MoU) and data-sharing agreement — DRAFT v0.1 (plan task T03.3)

> Draft for discussion, written 7 Dec 2026 by the PrescribeX team (owner: Tanim). **Not legal advice.** Anik reviews
> by Thu 10 Dec; send to CMED Fri 11 Dec; target signature Tue 15 Dec 2026 (T04.5). Items in [brackets] are to be
> filled in or confirmed. The signed NDA (`docs/CMED_NDA_draft.md`) stays in force alongside this agreement.

**Between**
1. **[Institution name]**, on behalf of the HEAT project PrescribeX team, [address] ("the Project"), and
2. **[CMED Health Ltd. — check exact legal name]**, [address] ("CMED"), each a "Party".

**Effective date:** [date of last signature]. **Ends:** 30 June 2027, unless extended in writing.

---

## Part A — Memorandum of understanding

### A1. Purpose
Connect the PrescribeX prescription-audit service to CMED's electronic prescription system and run a supervised pilot
with CMED doctors to measure whether live AI alerts help doctors write safer, more complete prescriptions.

### A2. Roles
| | The Project | CMED |
|---|---|---|
| Software | Runs and maintains the audit API (`docs/api/openapi_v1.yaml`), the models and the knowledge files | Calls the API from its prescription screen; keeps its own screens and workflow |
| Integration | Writes the mapper from CMED's prescription format to the API; gives a test server | Gives a staging/sandbox environment, its data format and drug master list, and a technical contact |
| Clinical | Clinical lead [Dr. Israt] signs off alert types shown in the pilot | Names a clinical contact; recruits 25–50 volunteer doctors |
| Research | Protocol, BMRC ethics application, analysis, reports | Helps with doctor consent, onboarding and feedback sessions |
| Support | Fixes faults; reply within 1 working day, critical faults (wrong or unsafe alerts) same day | Reports faults and doctor complaints to the Project |

### A3. Timeline
| When | What |
|---|---|
| 15 Dec 2026 | Agreement signed; sandbox access and technical contact |
| Jan–Feb 2027 | Integration in CMED staging; security review; doctor training material |
| [date] | BMRC ethics approval (the pilot does not start before it) |
| 14 Mar – 13 May 2027 | Pilot: soft launch with about a quarter of the doctors, then all |
| By 30 Jun 2027 | Final report to CMED; joint decision on continuation |

### A4. The doctor stays responsible
PrescribeX is decision support. It never changes, blocks or sends a prescription. The prescribing doctor decides and
stays clinically responsible. If the audit service is slow or down, CMED's system works normally and the doctor sees
no alerts (the API answers within 4 seconds or says "not available").

### A5. Intellectual property
- **Background IP stays with its owner.** The Project owns PrescribeX: software, models, adapters, prompts, rule
  lists, knowledge files, evaluation sets and their improvements. CMED owns its platform, data and brand.
- **Pilot licence.** The Project gives CMED a free, non-exclusive, non-transferable right to use the audit API for the
  pilot. Commercial use after the pilot needs a separate agreement.
- **Inventions.** An invention made only by the Project belongs to the Project, which may file patents on it. An
  invention made jointly is owned jointly; the Parties agree in writing who files and who pays before any filing.
  Neither Party publishes a possibly patentable result before the inventor Party has had [60] days to file.
- **No model training on CMED data without written approval.** Pilot data may train or tune PrescribeX models only
  if the data-sharing terms in Part B allow it and CMED agrees in writing for that use.

### A6. Publication
Either Party may publish results of the pilot. The other Party gets the draft [30] days before submission and may ask
to remove its confidential information or to delay up to [60] days for a patent filing. Publications show only
de-identified, aggregated results. Authorship follows ICMJE criteria; CMED staff who meet them are co-authors.

### A7. Costs
Each Party pays its own costs. The Project hosts the audit server for the pilot at no charge to CMED. [Confirm.]

### A8. Termination
Either Party may end the agreement with [30] days' written notice, or at once for a serious breach of Part B. On
ending, Part B's deletion duties apply and the Parties keep confidential what they received.

---

## Part B — Data-sharing agreement

### B1. What data flows
| Direction | Data | Why |
|---|---|---|
| CMED → Project (live) | The section the doctor just saved and the prescription written so far: complaints, history, investigations, diagnosis, medicines, advice; patient **age and sex** | To run the audit |
| Project → CMED (live) | Alerts: id, type, severity, message, reason, evidence, layer, model version | To show to the doctor |
| CMED → Project (pilot log) | Doctor's response to each alert (accepted, dismissed + reason, "missed error" reports), timestamps, pseudonymous doctor id | To measure the pilot |
| Not sent | Patient name, phone, address, national ID, exact date of birth, photos, payment data | — |

### B2. De-identification
- CMED removes direct identifiers before sending. Age is sent in years (months under 2 years); no date of birth.
- Doctors and patients are pseudonymous ids that only CMED can link back. The Project never receives the key.
- Free text can still contain names: the Project scans incoming text for names and phone numbers and drops them
  before storage. [Agree the method with CMED.]

### B3. Where data is processed and stored
- On the Project's own GPU server in Bangladesh [address/room], or on a server at CMED. **No prescription data is
  sent to any outside AI or cloud service.**
- Encrypted in transit (HTTPS) and at rest; access by named Project members only, with a log of who accessed what.
- Live audit requests are held in memory only for the check (at most 10 minutes); pilot logs are stored as above.

### B4. Retention and deletion
Pilot logs are kept until [12] months after the final report, then deleted, unless both Parties agree in writing to
keep a de-identified research copy. Aggregated statistics may be kept. Deletion is confirmed in writing.

### B5. Security incidents
A Party that finds a breach informs the other within **72 hours**, with what happened, which data, and the steps
taken. The Parties then agree on who informs doctors, patients or authorities as required by law.

### B6. Law and ethics
The pilot runs under BMRC ethics approval and Bangladesh law, including data-protection law in force at the time
[counsel to confirm the current status of Bangladesh's personal data protection legislation]. Doctors take part
voluntarily after informed consent and can stop at any time.

---

## Part C — Documentation each side provides
| The Project | CMED |
|---|---|
| API specification (`docs/api/openapi_v1.yaml`) and integration guide | Prescription data format and sample (synthetic or de-identified) |
| Technical proposal: data-flow diagram, hosting options, cost per prescription, security note (T03.5, annex) | Drug master list and update schedule |
| Clinical safety note: alert types shown, known limits, how to report a wrong alert (Dr. Israt) | Staging access, technical and clinical contacts |
| Model register entry for every model version used in the pilot (`docs/model_register.md`) | Release process for new features in CMED's system |
| Weekly pilot report during the pilot | Doctor list (pseudonymous) and consent records |

---

## Signatures
| For the Project | For CMED |
|---|---|
| [Name, title — project lead / supervisor], date | [Name, title], date |
| [Name, title — Anik], date | [Name, title], date |

### Open points to settle before sending
1. CMED's exact legal name and signatory.
2. Who hosts the pilot server (Project PC vs CMED) — see the technical proposal, section 4.
3. Whether pilot data may be used to improve the model (A5, last bullet).
4. Retention period (B4) and deletion method.
5. Patent filing: confirm with the institution's technology-transfer office who files and in which countries.
