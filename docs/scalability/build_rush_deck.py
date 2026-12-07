"""Deck: morning rush in a 2,000-doctor hospital on one GPU (8 Dec 2026). Numbers come from the run summaries.

    python docs/scalability/build_rush_deck.py
Report: hospital_rush_report.md. Runs: benchmark/results/bd_rush/ and bd_rush_c48/.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

HERE = Path(__file__).parent
ROOT = HERE.parent.parent
sys.path.insert(0, str(HERE))
from deck_kit import BLUE, GREEN, GREY, INK, ORANGE, ORANGE_TXT, RED, TINT, WHITE, Deck, PP_ALIGN  # noqa: E402

OUT = HERE / "PrescribeX_Hospital_Rush_Dec2026.pptx"
A = {r["doctors"]: r for r in json.loads((ROOT / "benchmark/results/bd_rush/summary.json").read_text())}
B = {r["doctors"]: r for r in json.loads((ROOT / "benchmark/results/bd_rush_c48/summary.json").read_text())}
LEVELS = sorted(A)
N = 13
d = Deck("PrescribeX · hospital morning rush", HERE / "prescribex_logo.png", N)
checks_a = sum(r["requests"] for r in A.values())
checks_b = sum(r["requests"] for r in B.values())
caught = sum(r["caught_any"] for r in A.values())
errors = sum(r["errors"] for r in A.values())


def step(k, label):
    return f"Step {k} of {N}: {label}"


# 1 ------------------------------------------------------------------------------------------------ title
d.title_slide("PrescribeX", "Morning rush: 2,000 doctors, one GPU. Where does it break?",
              "10 to 100 doctors writing at once for 5 minutes each, with new critical Bangladeshi prescriptions",
              "Speed, failures and accuracy under load, next to systems running in real care with Q1 evidence",
              "Presenter: Tanim   ·   8 December 2026")

# 2 ------------------------------------------------------------------------------------------------ answer first
s = d.slide(step(1, "The answer first"), "One GPU serves 30 doctors writing at once; a 2,000-doctor hospital with "
            "100 at once needs 5 GPUs", "Source: steps 4–10; hospital_rush_report.md")
cards = [("30", "doctors writing at the same time per GPU: 96% of sections answered within 10 s (pass mark 95%)"),
         ("0", f"failed checks out of {checks_a + checks_b:,}, even with 100 doctors on one GPU"),
         (f"{round(100 * caught / errors)}%", "of planted critical errors caught (81–91% at each load from 10 to 100 doctors): "
          "accuracy does not fall when busy"),
         ("5 GPUs", "for 100 writing at once in a 2,000-doctor hospital: 4 for the load + 1 spare")]
for i, (big, small) in enumerate(cards):
    d.card(s, 0.6 + i * 3.08, 1.75, 2.9, 2.4, big, small, big_size=30)
d.bullets(s, 0.6, 4.5, 12.1, 2.3, [
    "Past 30 nothing breaks, the doctor waits longer: 100 doctors on one GPU = typical section 22 s instead of 3 s",
    "The queue forms in our audit server (16 checks at once), not on the GPU: GPU memory was at most 47% used",
    "Overnight audit found and fixed 5 issues; 2 made alerts better: critical contraindications now shown, "
    "no false alert on pregnancy history"], 14)

# 3 ------------------------------------------------------------------------------------------------ set-up
s = d.slide(step(2, "How we tested"), "The OPD opens: every doctor starts writing within 30 seconds",
            "Source: benchmark/bd_critical_load.py; pilot server as it runs (vLLM 0.34, Gemma 4 12B FP8, v5 adapter)")
rows = [["Item", "Setting"],
        ["Hardware", "One RTX 5090, 400 W cap; vLLM, layer 1 = v5 adapter, layer 2 = base model"],
        ["Doctors writing at once", "10, 20, 30, 40, 50, 60, 80, 100; 5 minutes each"],
        ["How a doctor writes", "Section by section like the app: fast check, clinical review, ~10 s typing, final check"],
        ["Patients", "One after another, no pause: worst case"],
        ["Prescriptions", "27 new Bangladeshi cases: 21 with one critical error, 6 correct"],
        ["Pass mark", "95% of sections answered (both layers) within 10 s, no failed check"]]
d.table(s, 0.6, 1.65, 12.1, rows, col_w=[3.2, 8.9], size=13, row_h=0.62)
d.text(s, 0.6, 6.15, 12.1, 0.6, "Why 10 s: speed is the first rule of usable decision support (Bates et al., JAMIA 2003); "
       "a Bangladeshi primary-care visit lasts about 48 s (Irving et al., BMJ Open 2017).", 12, False, GREY)

# 4 ------------------------------------------------------------------------------------------------ cases
s = d.slide(step(3, "New critical Bangladeshi prescriptions"), "Errors that harm patients in Bangladeshi clinics, "
            "written with local brands", "Source: CASES in benchmark/bd_critical_load.py (synthetic, no patient data)")
groups = [("Dengue season", "Ibuprofen (Profen) or aspirin (Ecosprin) in dengue"),
          ("Pregnancy", "Doxycycline, losartan (Angilock), warfarin (Warin); severe pre-eclampsia sent home"),
          ("Children", "Aspirin at 6 y, doxycycline at 7 y, promethazine (Phenergan) at 1 y"),
          ("Chronic disease", "Metformin in CKD 4, propranolol in asthma, warfarin + naproxen, two sulfonylureas"),
          ("Dosing and choice", "Methotrexate daily, diazepam for a 78-year-old who fell, ceftriaxone for a cold"),
          ("Allergy, duplicates, gaps", "Amoxicillin with penicillin allergy, two paracetamols, no duration, "
                                         "snake bite sent home, sex mismatches")]
for i, (head, body) in enumerate(groups):
    x, y = 0.6 + (i % 3) * 4.1, 1.7 + (i // 3) * 2.45
    d.box(s, x, y, 3.9, 2.25, TINT)
    d.text(s, x + 0.12, y + 0.1, 3.66, 0.45, head, 16, True, ORANGE_TXT)
    d.text(s, x + 0.12, y + 0.62, 3.66, 1.55, body, 13)

# 5 ------------------------------------------------------------------------------------------------ curve
s = d.slide(step(4, "Speed as doctors are added"), "Up to 30 doctors the doctor does not feel the load; from 40 the "
            "slowest sections pass 10 s", f"Source: benchmark/results/bd_rush/ ({checks_a:,} checks, pilot settings)")
d.line_chart(s, 0.6, 1.6, 7.8, 5.0, [str(n) for n in LEVELS],
             [("Sections within 10 s (%)", [A[n]["within_10s"] for n in LEVELS])],
             y_title="% of sections within 10 s", number_format='0', labels=True, legend=False, y_max=100)
d.bullets(s, 8.7, 1.7, 4.0, 5.0, [
    "x-axis: doctors writing at the same time",
    "Pass mark 95%: met up to 30 doctors (96.2%)",
    "40: 89.6%, 60: 45%, 100: 15%",
    "Typical section: 2.5 s at 10 doctors, 3.5 s at 30, 22.5 s at 100",
    "0 failures at every level"], 13)

# 6 ------------------------------------------------------------------------------------------------ table
s = d.slide(step(5, "All levels"), "Nothing failed at any load; the cost of overload is waiting time",
            "Source: hospital_rush_report.md; first reply = the app's answer within 4.5 s (result or 'pending')")
rows = [["Doctors", "Rx", "Typical / 95% section", "Within 10 s", "First reply ≤ 4.5 s", "Final check 95%", "Failed",
         "Errors caught"]]
for n in LEVELS:
    r = A[n]
    rows.append([str(n), str(r["rx"]), f"{r['section_p50']} / {r['section_p95']} s", f"{r['within_10s']}%",
                 f"{r['first_reply_le_4_5']}%", f"{r['final_p95']} s", str(r["failed"]),
                 f"{r['caught_any']} / {r['errors']}"])
d.table(s, 0.6, 1.6, 12.1, rows, col_w=[1.1, 0.9, 2.3, 1.5, 1.9, 1.7, 1.0, 1.7], size=12, row_h=0.53,
        highlight=[3])

# 7 ------------------------------------------------------------------------------------------------ bottleneck
s = d.slide(step(6, "Why it breaks"), "The queue is in our audit server, not on the GPU",
            f"Source: vLLM metrics sampled every 2 s; bd_rush (16 slots) vs bd_rush_c48 (48 slots, {checks_b:,} checks)")
rows = [["Doctors", "Within 10 s: 16 / 48 slots", "Typical section", "GPU requests at once", "GPU memory for requests",
         "First reply ≤ 4.5 s"]]
for n in (30, 40, 60, 100):
    a, b = A[n], B[n]
    rows.append([str(n), f"{a['within_10s']}% / {b['within_10s']}%", f"{a['section_p50']} / {b['section_p50']} s",
                 f"{a['running_max']:.0f} / {b['running_max']:.0f}", f"{a['kv_max']}% / {b['kv_max']}%",
                 f"{a['first_reply_le_4_5']}% / {b['first_reply_le_4_5']}%"])
d.table(s, 0.6, 1.6, 12.1, rows, col_w=[1.2, 2.5, 2.0, 2.1, 2.3, 2.0], size=12, row_h=0.6)
d.bullets(s, 0.6, 4.85, 12.1, 2.0, [
    "With 16 slots the GPU never held more than 33 requests and used under half its request memory",
    "48 slots: the threshold stays at 30, but overload is gentler (60 doctors: 69% instead of 45% within 10 s)",
    "Price: memory full and slower first replies at 100. Pilot keeps 16; hospital server: 32–48 slots with a 2nd GPU"], 13)

# 8 ------------------------------------------------------------------------------------------------ accuracy
s = d.slide(step(7, "Accuracy under load"), "The model catches the same errors when the GPU is busy",
            "Source: bd_rush; caught = an alert on the planted error's entry, in its section")
d.bar_chart(s, 0.6, 1.6, 7.6, 5.0, [str(n) for n in LEVELS],
            [("Errors caught (%)", [round(100 * A[n]["caught_any"] / A[n]["errors"]) for n in LEVELS])],
            y_title="% of planted errors caught", legend=False, y_max=100)
d.bullets(s, 8.5, 1.7, 4.2, 5.0, [
    f"Pooled: {caught} of {errors} = {round(100 * caught / errors)}%",
    "No downward trend from 10 to 100 doctors",
    "17 of 21 error types caught every time",
    "Contrast: packing many tasks into one call to save GPU cost made accuracy fall (Klang et al., npj Digit Med "
    "2024); we keep one task per call"], 13)

# 9 ------------------------------------------------------------------------------------------------ per case
s = d.slide(step(8, "What is still missed"), "Four error types need training data, not code",
            "Source: bd_rush, all levels; single-case probes of each case")
rows = [["Error", "Caught", "What happened", "Next"],
        ["Two sulfonylureas (Secrin + Diamicron MR)", "8 / 34", "Alone: flagged as duplicate; under load the alert often misses one", "Training examples (T04.3)"],
        ["Diazepam, 78-year-old who fell", "6 / 42", "Layer 2 sees the risk but as 'other' (hidden)", "Elderly-risk examples (Beers)"],
        ["Snake bite sent home", "0 / 42", "Flagged as 'needs anti-venom' in medicines, not as referral", "Referral examples"],
        ["Ibuprofen in dengue", "35 / 36", "Alert on the line, layer-1 reason wrong; layer 2 right", "Fixed for display (step 9)"]]
d.table(s, 0.6, 1.65, 12.1, rows, col_w=[3.3, 1.2, 4.6, 3.0], size=12, row_h=0.75)
d.text(s, 0.6, 5.7, 12.1, 0.9, "Rule of the project: no hand-written alert rules; the model decides every alert. "
       "These gaps go into the next training round.", 13, True, ORANGE_TXT)

# 10 ----------------------------------------------------------------------------------------------- fixes
s = d.slide(step(9, "Overnight pipeline audit"), "Five issues found and fixed; live suite unchanged",
            "Source: hospital_rush_report.md §Issues; checks re-run 8 Dec 2026")
rows = [["Issue", "Fix", "Evidence"],
        ["Layer 2 found critical contraindications but they were always hidden", "Show an interaction when the reviewer rates it critical",
         "None on 42 correct Rx + 125 probe checks"],
        ["'Pregnancy of 14 weeks' in history flagged as impossible", "History prompt: 'of N weeks' lasts up to today",
         "False alerts 25 → 0; Hx tests 39/39"],
        ["Test tools sent future visit dates", "Real time in the load tools", "Probes re-run"],
        ["Provider self-test outdated (2 fails)", "Uses the two-layer path it tests", "9 / 9 pass"],
        ["Section time measured as the slower layer", "Sum of both layers", "Numbers in this deck"]]
d.table(s, 0.6, 1.65, 12.1, rows, col_w=[4.3, 4.4, 3.4], size=12, row_h=0.72)
d.text(s, 0.6, 6.1, 12.1, 0.7, "Also passed: never-block, API contract, monitoring (no prescription words), two-GPU "
       "routing and failover, frontend build. Correct Rx with no alert at 30 doctors: 63% → 89%.", 12, False, GREY)

# 11 ----------------------------------------------------------------------------------------------- hospital
s = d.slide(step(10, "A 2,000-doctor hospital"), "5 GPUs keep 100 doctors writing at once under 10 s, with one spare",
            "Source: threshold from step 4; routing and failover tested with benchmark/replica_router_check.py")
plan = [("100", "doctors writing at once at peak (2,000 on the roster)"), ("÷ 30", "per GPU within the pass mark"),
        ("= 4", "GPUs for the load"), ("+ 1", "spare, so one can fail at peak"), ("5", "GPUs, least-busy routing")]
for i, (big, small) in enumerate(plan):
    x = 0.6 + i * 2.46
    d.card(s, x, 1.8, 2.3, 2.3, big, small, big_size=30)
d.bullets(s, 0.6, 4.5, 12.1, 2.2, [
    "One GPU handles about 20 prescriptions a minute (1,200 an hour) at 30 doctors",
    "Without enough GPUs nothing fails: waits grow (100 doctors on one GPU: 22 s typical)",
    "Not yet measured on several GPUs: the multi-GPU number is a calculation from one-GPU runs"], 14)

# 12 ----------------------------------------------------------------------------------------------- real-life systems
s = d.slide(step(11, "Systems running in real care"), "Deployed systems with Q1 evidence: fast, at the point of care, "
            "human decides", "Source: references 1–8 (grade A = Q1 journal or top venue, B = other peer-reviewed)")
rows = [["System (where it runs)", "Scale and speed in real use", "Evidence", "PrescribeX result"],
        ["MedAware (Sheba, US systems)", "Real time at order entry; alerts on 0.4% of orders", "JAMIA 2017, 2019 (A)", "Real time while writing, 2.5–3.5 s typical"],
        ["MEDIC (Amazon Pharmacy)", "Every prescription in production; near misses −33%", "Nature Medicine 2024 (A)", "Local GPU, 0 failures in 18,000 checks"],
        ["Penda AI Consult (Nairobi)", "39,849 visits, 15 clinics, inside the clinic software", "Real-world study 2025 (B)", "Built for Bangladeshi OPD load"],
        ["Health-system LLM (Mount Sinai)", "Cost cut by packing tasks; accuracy fell", "npj Digit Med 2024 (A)", "Accuracy flat from 10 to 100 doctors"],
        ["Pharmacist + LLM (Singapore)", "Error detection 61% vs 46% alone", "Cell Rep Med 2025 (A)", "87% of planted errors caught"]]
d.table(s, 0.6, 1.6, 12.1, rows, col_w=[2.9, 3.6, 2.4, 3.2], size=12, row_h=0.72)
d.text(s, 0.6, 6.05, 12.1, 0.7, "Test sets differ: a guide, not a head-to-head trial.", 12, False, GREY)

# 13 ----------------------------------------------------------------------------------------------- serving research
s = d.slide(step(12, "What large AI services do under load"), "Production serving research points to our next steps",
            "Source: references 9–13 (systems research publishes in top conferences, grade A)")
rows = [["Technique (in production at)", "Evidence", "PrescribeX"],
        ["Paged GPU memory + continuous batching (vLLM, Orca)", "SOSP 2023, OSDI 2022", "Used"],
        ["Shed load early and smoothly (Mooncake, Kimi)", "FAST 2025: +75% requests on real traffic", "Layer-2 skip when busy: built, off"],
        ["Priorities and migration across GPUs (Llumnix, Alibaba)", "OSDI 2024: tail latency about 10× lower", "Next: layer 1 first when busy"],
        ["Chunked prefill for long prompts (Sarathi-Serve)", "OSDI 2024: up to 2.6× capacity", "Next: tune for our long prompts"],
        ["Route to least-busy GPU with failover", "llm-d, vLLM production stack", "Built and tested"]]
d.table(s, 0.6, 1.65, 12.1, rows, col_w=[4.6, 4.3, 3.2], size=12, row_h=0.72)
d.text(s, 0.6, 6.1, 12.1, 0.6, "Our bottleneck today is simpler: the audit server's 16 slots. Raising them with a "
       "second GPU is the first step.", 13, True, ORANGE_TXT)

# 14 ----------------------------------------------------------------------------------------------- next and refs
s = d.slide(step(13, "Next steps and references"), "Two GPUs, more slots, and training data for the four gaps",
            "Not legal or clinical advice; synthetic cases only")
d.bullets(s, 0.6, 1.65, 5.6, 5.0, [
    "Test two GPUs with 32–48 slots: confirm 60 doctors per pair",
    "Training examples: duplicate sulfonylureas, elderly sedatives, snake-bite referral, NSAIDs in dengue (T04.3)",
    "Restart the pilot with tonight's fixes after review",
    "Re-run the other probes with real visit dates",
    "Tune chunked prefill; layer 1 first when busy"], 13)
refs = ["Schiff GD et al. JAMIA 2017 (A)", "Segal G et al. JAMIA 2019 (A)",
        "Pais C et al. Nature Medicine 2024;30:1574 (A)", "Penda Health / OpenAI, AI Consult, 2025 (B)",
        "Klang E et al. npj Digit Med 2024 (A)", "Ong JCL et al. Cell Rep Med 2025 (A)",
        "Bates DW et al. JAMIA 2003;10:523 (A)", "Irving G et al. BMJ Open 2017 (A)",
        "Kwon W et al. vLLM. SOSP 2023 (A)", "Yu G-I et al. Orca. OSDI 2022 (A)",
        "Qin R et al. Mooncake. FAST 2025 (A)", "Sun B et al. Llumnix. OSDI 2024 (A)",
        "Agrawal A et al. Sarathi-Serve. OSDI 2024 (A)"]
d.text(s, 6.5, 1.65, 6.2, 5.1, [[(f"{i + 1}. ", {"bold": True, "color": ORANGE_TXT}), (t, {})]
                                for i, t in enumerate(refs)], 11)

d.save(OUT)
print("wrote", OUT, "slides:", d.n)
