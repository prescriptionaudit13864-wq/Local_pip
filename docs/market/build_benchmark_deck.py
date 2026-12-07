"""Technical comparison deck: PrescribeX speed, accuracy and cost against systems in real use.

    python docs/market/build_benchmark_deck.py
Our numbers: docs/evaluation_note_for_supervisor.md, docs/scalability/scalability_and_tests.md,
population_study.md, hospital_docker_report.md. Others: docs/market/competitor_study.md.
"""

from __future__ import annotations

import sys
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE.parent / "scalability"))
from deck_kit import BLUE, GREEN, GREY, INK, ORANGE, ORANGE_TXT, RED, TINT, WHITE, Deck, PP_ALIGN  # noqa: E402

OUT = HERE / "PrescribeX_Technical_Benchmark_Dec2026.pptx"
N = 12
d = Deck("PrescribeX · technical benchmark", HERE.parent / "scalability" / "prescribex_logo.png", N)


def step(k, label):
    return f"Step {k} of {N}: {label}"


# 1 ------------------------------------------------------------------------------------------------ title
d.title_slide("PrescribeX", "How fast, how accurate, how cheap: PrescribeX against systems in use",
              "Our measured speed, accuracy and cost, side by side with published results of deployed systems",
              "Technical progress 24 Nov – 7 Dec 2026 · one RTX 5090 · Gemma 4 12B + v5 adapter on vLLM",
              "Presenter: Tanim   ·   December 2026")

# 2 ------------------------------------------------------------------------------------------------ answer first
s = d.slide(step(1, "The answer first"),
            "PrescribeX catches more errors than published AI checkers, answers in seconds, costs under 0.2 Tk",
            "Source: steps 3–10. Test sets differ between studies; read the comparison as a guide, not a head-to-head trial")
cards = [("79–92%", "of errors caught by our fast check alone (real physician-labelled Rx; unseen drugs). "
          "Published LLM alone: 51%; pharmacist + AI: 61%"),
         ("0.6 s", "per model check (was 2.1 s). First reply to the doctor within 4.5 s in 100% of 5,647 checks"),
         ("20", "doctors writing nonstop on one GPU: 97–98% of sections under 10 s, 0 failures"),
         ("0.11–0.17 Tk", "per prescription at 500–1,000 doctors, all on local GPUs, no data leaves")]
for i, (big, small) in enumerate(cards):
    d.card(s, 0.6 + i * 3.08, 1.75, 2.9, 2.4, big, small, big_size=28)
d.bullets(s, 0.6, 4.5, 12.1, 2.3, [
    "Ahead: errors caught, false alerts, speed at the doctor's desk, cost, privacy (local model)",
    "Behind: no real-patient trial yet, several error types still at 0% on real prescriptions, one GPU tops out "
    "near 17 prescriptions a minute",
    "Two weeks of engineering: 3× faster per section, 51% less energy, 0 failures, full system packaged in Docker"], 14)

# 3 ------------------------------------------------------------------------------------------------ how to read
s = d.slide(step(2, "How to read the comparison"), "Same questions for every system: errors caught, false alerts, speed, cost",
            "Source: evaluation note 21 Nov; scalability reports 2–7 Dec; competitor_study.md")
rows = [["Measure", "Meaning", "Our test", "Their test"],
        ["Errors caught (recall)", "Share of real errors that get an alert", "Physician-labelled real Rx; unseen-drug set; planted-error rehearsals", "Expert case stories (Ong); chart review (MedAware)"],
        ["Alerts correct (precision)", "Share of alerts that are real errors", "False alerts per Rx; clean Rx with no alert", "Chart review of a sample of alerts"],
        ["Speed", "Time from typing to alert", "Every check timed, 10–50 doctors at once", "Rarely published"],
        ["Cost", "Money per prescription", "GPU energy measured; PC price assumed", "Mostly not published"]]
d.table(s, 0.6, 1.65, 12.1, rows, col_w=[2.4, 3.0, 3.6, 3.1], size=12, row_h=0.8)
d.text(s, 0.6, 5.9, 12.1, 0.9, "Caution: no two studies use the same test set. Our strongest number (97%) comes from "
       "errors we planted ourselves; the fairest one is 79% on real prescriptions labelled by physicians.",
       13, True, ORANGE_TXT)

# 4 ------------------------------------------------------------------------------------------------ accuracy chart
s = d.slide(step(3, "Errors caught"), "PrescribeX catches a larger share of errors than published AI checkers (on different test sets)",
            "Source: Ong et al., Cell Rep Med 2025 (A); PrescribeX evaluation note 21 Nov and rehearsal 28 Nov 2026")
cats = ["Pharmacist\nalone", "LLM alone\n(RAG)", "Pharmacist\n+ LLM", "PrescribeX\nreal Rx", "PrescribeX\nunseen drugs",
        "PrescribeX\nrehearsal"]
ch = d.bar_chart(s, 0.6, 1.6, 7.6, 5.0, cats, [("Errors caught (%)", [46, 51, 61, 79, 92, 97])],
                 y_title="% of errors that got an alert", legend=False, y_max=100)
for i, pt in enumerate(ch.series[0].points):
    pt.format.fill.solid()
    pt.format.fill.fore_color.rgb = GREY if i < 3 else ORANGE
d.bullets(s, 8.5, 1.7, 4.2, 5.0, [
    "Grey: Ong 2025, 91 errors in written cases, 16 specialties",
    "Orange: ours. Real Rx = 332 errors labelled by physicians, 95% CI 74–83%",
    "Unseen drugs = 86 errors with medicines never in training (84–96%)",
    "Rehearsal = 126 of 130 planted errors, whole app, 30 doctors",
    "Different test sets: a guide, not a trial"], 13)

# 5 ------------------------------------------------------------------------------------------------ accuracy table
s = d.slide(step(4, "Errors caught and false alerts"), "Few false alerts so far, but our precision is not yet measured the way MedAware's was",
            "Source: Schiff JAMIA 2017 (A); Rozenblum JCJQPS 2020 (B); Ong Cell Rep Med 2025 (A); Pais Nat Med 2024 (A); "
            "JAMIA 2018 (A); PrescribeX tests")
rows = [["System", "Errors caught", "Alerts correct / false alerts", "Test"],
        ["PrescribeX fast check", "79% (74–83)", "93% of correct sections get no alert", "518 real Rx sections, physician labels"],
        ["PrescribeX fast check", "92% (84–96)", "87% of correct rows get no alert", "90 Rx, drugs never seen in training"],
        ["PrescribeX full app (2 layers)", "97% (126 / 130)", "19 false alerts in 150 Rx; 35 of 38 clean Rx silent", "30-doctor rehearsal, planted errors"],
        ["LLM alone, RAG (Ong)", "51%", "Lower precision than co-pilot", "91 errors in written cases"],
        ["Pharmacist + LLM (Ong)", "61%", "Precision 0.57", "Same"],
        ["MedAware (outlier ML)", "Not measurable", "75–80% of alerts valid", "Chart review, real records"],
        ["MEDIC (Amazon)", "Not reported", "Near misses −33%; other LLMs 50–400% more errors", "Production pharmacy"],
        ["Drug-rule alerts", "High for its narrow rules", "73% of alerts overridden", "Inpatient records"]]
d.table(s, 0.6, 1.6, 12.1, rows, col_w=[3.0, 2.0, 4.0, 3.1], size=12, row_h=0.56)

# 6 ------------------------------------------------------------------------------------------------ weak spots
s = d.slide(step(5, "Where accuracy is still weak"), "Medicine safety is strong; reasoning across sections is not yet",
            "Source: evaluation note 21 Nov 2026 (validation file, physician labels); rehearsal 28 Nov")
rows = [["Error type (real Rx)", "Caught", "Plan"],
        ["Medicine timing", "40 / 46 (87%)", "Keep"],
        ["Medicine without a matching condition", "11 / 21 (52%)", "Drug facts v6/v7 + reasons"],
        ["Referral advice", "6 / 12 (50%)", "More examples"],
        ["Investigation not matching findings", "1 / 6", "Rule text vs labels: data request"],
        ["Investigation not matching diagnosis", "0 / 5", "Same"],
        ["Required medicine missing", "0 / 7", "Waiting on Dr. Israt's decision"],
        ["Drug interactions", "0 / 3", "Drug facts in the prompt"]]
d.table(s, 0.6, 1.65, 7.6, rows, col_w=[3.8, 1.6, 2.2], size=12, row_h=0.6)
d.box(s, 8.5, 1.65, 4.2, 4.85, TINT)
d.text(s, 8.65, 1.75, 3.9, 0.4, "What this means", 16, True, ORANGE_TXT)
d.bullets(s, 8.65, 2.2, 3.9, 4.2, [
    "These are the cross-section checks competitors do not attempt at all",
    "Small counts (3–21 examples): wide intervals; no claims until 20+ each",
    "Layer 2 (reviewer) catches some in the app; layer 1 must learn them",
    "Fix is data, not code rules: the model still decides every alert"], 13)

# 7 ------------------------------------------------------------------------------------------------ speed vs others
s = d.slide(step(6, "Speed at the doctor's desk"), "Others check after the prescription is written; we check while it is written",
            "Source: Bates et al., JAMIA 2003 (A, 'speed is everything'); competitor papers; PrescribeX tests 28 Nov – 7 Dec")
rows = [["System", "When it checks", "Time to alert"],
        ["Drug-rule alerts", "At order entry", "Instant (fixed rules, no context)"],
        ["MedAware", "At order entry or later", "Not published"],
        ["Pharmacist + LLM", "After prescribing, at the pharmacy", "Not published (pharmacist workflow)"],
        ["MEDIC", "Pharmacy processing", "Not published"],
        ["PrescribeX", "Each section, while writing", "0.6 s per check; section 2–3 s typical; first reply ≤ 4.5 s always"]]
d.table(s, 0.6, 1.65, 12.1, rows, col_w=[2.8, 3.8, 5.5], size=13, row_h=0.62, highlight=[5])
d.bullets(s, 0.6, 5.6, 12.1, 1.2, [
    "Never blocks the doctor: a slow check answers 'pending' within 4 s and delivers the result later",
    "Speed is the first rule of usable decision support (Bates 2003); slow alerts are ignored"], 14)

# 8 ------------------------------------------------------------------------------------------------ speed progress
s = d.slide(step(7, "Speed: what we improved"), "Tuning made every section 3× faster with the same alerts",
            "Source: scalability_and_tests.md (30 doctors, 735 checks each run, 28 Nov); vllm_equivalence_report.md")
d.bar_chart(s, 0.6, 1.6, 7.4, 4.9, ["Typical section", "95% of sections", "Final check (median)"],
            [("Before (bf16, 25 Nov)", [12.2, 24.5, 44.3]), ("After (FP8, 28 Nov)", [4.1, 9.8, 29.9])],
            y_title="seconds, 30 doctors at once", colors=[GREY, ORANGE], number_format='0.0')
rows = [["Change", "Before", "After"],
        ["One model check", "2.09 s", "0.61 s"],
        ["Slowest check", "125.7 s", "17.4 s"],
        ["Checks over 10 s", "71%", "5%"],
        ["Energy, 150 Rx", "46.3 Wh", "22.8 Wh"],
        ["Errors caught", "127 / 130", "126 / 130"]]
d.table(s, 8.3, 1.7, 4.4, rows, col_w=[2.0, 1.2, 1.2], size=12, row_h=0.5)
d.text(s, 8.3, 4.9, 4.4, 1.6, "How: vLLM batching, FP8 weights (6.4× more room for requests), prefix cache. "
       "FP8 KV cache was rejected: faster but lost 3 correct alerts.", 12, False, GREY)

# 9 ------------------------------------------------------------------------------------------------ capacity curve
s = d.slide(step(8, "How much one GPU can take"), "One GPU stays fast up to about 17 prescriptions a minute",
            "Source: population_study.md §2.1, open-loop test 7 Dec 2026, 5-minute windows, 95% CIs by bootstrap")
rates = ["4.3", "7.4", "10.7", "17.1", "19.6", "20.9", "31.2"]
d.line_chart(s, 0.6, 1.6, 7.6, 5.0, rates, [("Sections answered within 10 s (%)", [100, 100, 100, 97, 93, 91, 45])],
             y_title="% of sections within 10 s", number_format='0', labels=True, legend=False, y_max=100)
d.bullets(s, 8.5, 1.7, 4.2, 5.0, [
    "x-axis: new prescriptions per minute",
    "Up to 17/min: 97–100% of sections within 10 s, typical 2–3 s",
    "At 31/min the queue builds: only 45% within 10 s",
    "0 failed checks at any rate",
    "Simulator built from these runs predicts held-out rates within 0.2 s (median)"], 13)

# 10 ----------------------------------------------------------------------------------------------- hospital
s = d.slide(step(9, "A 1,000-doctor hospital, everything in Docker"), "10 or 20 doctors writing at once fit one GPU; 50 need a second",
            "Source: hospital_docker_report.md, 7 Dec 2026, 2 repetitions each, 5,647 checks")
rows = [["Writing at once", "Rx / min", "Typical section", "95% of sections", "Under 10 s", "Failed"],
        ["10 doctors", "8.2", "2.0–2.1 s", "6.1 s", "100%", "0"],
        ["20 doctors", "15.0", "2.5–2.6 s", "8.1 s", "97–98%", "0"],
        ["50 doctors", "28.5", "6.6–6.7 s", "14.4–14.7 s", "67–70%", "0"]]
d.table(s, 0.6, 1.65, 7.8, rows, col_w=[1.7, 1.1, 1.3, 1.4, 1.2, 1.1], size=12, row_h=0.6)
d.text(s, 0.6, 4.3, 7.8, 2.3, ["Docker adds no delay (2.1 vs 2.3 s typical) but leaves 8% less GPU memory for requests.",
                               "A 1,000-doctor hospital needs 5–14 GPUs depending on prescriptions per day (30–90), "
                               "with requests sent to the least busy GPU."], 13)
d.box(s, 8.7, 1.65, 4.0, 4.85, TINT)
d.text(s, 8.85, 1.75, 3.7, 0.4, "Compared with", 16, True, ORANGE_TXT)
d.bullets(s, 8.85, 2.2, 3.7, 4.2, [
    "Bonn university hospital: 8 datacenter GPUs (A100) for >10,000 staff, a chat tool used now and then (preprint, G)",
    "PrescribeX: one consumer GPU (RTX 5090, 400 W cap) checks every section of every prescription for 20 nonstop writers"], 13)

# 11 ----------------------------------------------------------------------------------------------- cost
s = d.slide(step(10, "Cost and efficiency"), "Under 0.2 Tk per prescription at hospital scale, with all data kept local",
            "Source: population_study.md §2.6; scalability_and_tests.md §6; assumed PC price 600,000 Tk over 3 years, 12 Tk/kWh")
d.bar_chart(s, 0.6, 1.6, 7.4, 4.9, ["25 doctors", "50 doctors", "500 · 30/day", "1,000 · 30/day", "1,000 · 60/day"],
            [("Tk per prescription", [0.96, 0.48, 0.17, 0.14, 0.11])], y_title="Tk per prescription", legend=False,
            number_format='0.00')
d.bullets(s, 8.3, 1.7, 4.4, 5.0, [
    "GPU energy: 0.15 Wh per prescription after tuning (was 0.31)",
    "Hardware is 89% of the cost: more doctors per GPU = cheaper",
    "Competitors publish prices per licence, not per check; cloud LLM checkers also pay per token and send data out",
    "Target from CMED: under 10 Tk; we are 60× below at scale"], 13)

# 12 ----------------------------------------------------------------------------------------------- progress
s = d.slide(step(11, "Engineering progress, 24 Nov – 7 Dec"), "From a 10-doctor rehearsal to a 1,000-doctor hospital test in two weeks",
            "Source: team plan T01–T04; reports in docs/ and docs/scalability/")
steps_ = [("24 Nov", "10 and 20 doctor rehearsals over the pilot link"),
          ("25 Nov", "Medicine-list checks: 56 → 87 of 88 errors caught"),
          ("28 Nov", "vLLM + FP8: 3× faster; 30 doctors, 0 failures; false alerts 50 → 19"),
          ("2–5 Dec", "Open-loop load test, simulator, least-busy routing, failover, monitoring"),
          ("7 Dec", "Full stack in Docker; 1,000-doctor hospital test on one GPU")]
for i, (when, what) in enumerate(steps_):
    x = 0.6 + i * 2.46
    d.box(s, x, 1.9, 2.3, 0.65, ORANGE)
    d.text(s, x, 1.98, 2.3, 0.5, when, 17, True, WHITE, PP_ALIGN.CENTER)
    d.box(s, x, 2.55, 2.3, 2.3, TINT)
    d.text(s, x + 0.1, 2.65, 2.1, 2.1, what, 13)
    if i < 4:
        d.arrow(s, x + 2.3, 2.22, x + 2.46, 2.22)
d.bullets(s, 0.6, 5.2, 12.1, 1.5, [
    "Every speed change was re-checked for missed alerts before it was kept",
    "No hand-written alert rules added: the model decides every alert"], 14)

# 13 ----------------------------------------------------------------------------------------------- next
s = d.slide(step(12, "Next technical steps"), "Close the accuracy gaps, then raise capacity per GPU",
            "Source: this deck; evaluation note; population_study.md")
cols = [("Accuracy", ["Train on the weak cross-section types (drug facts v7)", "New real-Rx test set from clinics and "
                      "months not in training", "Measure precision per alert type, like MedAware's chart review"]),
        ("Speed and capacity", ["Tune chunked prefill for our long prompts", "Second GPU with least-busy routing "
                                "(built, needs hardware)", "Layer 1 first when busy (priority)"]),
        ("Evidence", ["Same test set for us and a cloud LLM baseline", "Live pilot numbers: alert acceptance, time per Rx",
                      "Write up methods and results for a Q1 journal"])]
for i, (head, its) in enumerate(cols):
    x = 0.6 + i * 4.1
    d.box(s, x, 1.7, 3.9, 0.5, ORANGE)
    d.text(s, x + 0.1, 1.75, 3.7, 0.4, head, 15, True, WHITE)
    d.box(s, x, 2.2, 3.9, 4.3, TINT)
    d.bullets(s, x + 0.1, 2.35, 3.7, 4.1, its, 13)

d.save(OUT)
print("wrote", OUT, "slides:", d.n)
