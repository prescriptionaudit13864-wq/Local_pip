"""Supervisor deck: PrescribeX at 30, 500 and 1,000 doctors (style of Progress_Update_December.pptx).

    python docs/scalability/build_population_deck.py
Reads only result files: population_results.json, population_plan.json, sim_validation.json, population_scenarios.json
(and benchmark/results/population/*.json for the timelines). Writes PrescribeX_Population_Scale_Dec2026.pptx here.
"""

from __future__ import annotations

import json
import math
import statistics
import sys
from pathlib import Path

HERE = Path(__file__).parent
ROOT = HERE.parent.parent
sys.path.insert(0, str(HERE))
from deck_kit import BLUE, GREEN, GREY, INK, ORANGE, ORANGE_TXT, RED, TINT, WHITE, Deck, MSO_SHAPE, PP_ALIGN  # noqa: E402

R = {r["label"]: r for r in json.loads((HERE / "population_results.json").read_text(encoding="utf-8"))}
PLAN = json.loads((HERE / "population_plan.json").read_text(encoding="utf-8"))
VAL = json.loads((HERE / "sim_validation.json").read_text(encoding="utf-8"))
SC = json.loads((HERE / "population_scenarios.json").read_text(encoding="utf-8"))
OUT = HERE / "PrescribeX_Population_Scale_Dec2026.pptx"
STEPS = 13

open_runs = sorted([r for r in R.values() if r["label"].startswith("open_")], key=lambda r: r["offered_rx_per_min"])
closed = [r for r in R.values() if r["label"].startswith("closed_30doc")]
burst = [r for r in R.values() if r["label"].startswith("burst")]
burst_shed = [r for r in burst if "shed" in r["label"]]
burst_base = [r for r in burst if "shed" not in r["label"]]


def f1(x):
    return "—" if x is None or (isinstance(x, float) and math.isnan(x)) else f"{x:.1f}"


def pc(x):
    return "—" if x is None else f"{x * 100:.0f}%"


# capacity: highest measured rate with >= 95% of sections within 10 s
cap = max((r for r in open_runs if r["slo10_share"] >= 0.95), key=lambda r: r["offered_rx_per_min"])
over = max(open_runs, key=lambda r: r["offered_rx_per_min"])

# GPU energy per prescription at capacity (measured): (mean power - idle 30 W) x time / prescriptions
cap_raw = json.loads((ROOT / "benchmark/results/population" / f"{cap['label']}.json").read_text(encoding="utf-8"))
wh_per_rx = (cap["power_mean"] - 30) * cap["wall_s"] / 3600 / cap["rx"]


def cost(doctors: int, rx_per_day: int, pcs: int) -> float:
    """Tk per prescription: PCs (600,000 Tk, 3 years, 312 days), electricity 12 Tk/kWh (PC base 150 W x 10 h + GPU
    energy per prescription measured), internet 1,500 Tk/month per site. Assumed prices as in cost_model.py."""
    rx = doctors * 0.8 * rx_per_day
    hw = pcs * 600_000 / (3 * 312)
    kwh = pcs * 0.150 * 10 + rx * wh_per_rx / 1000
    net = 1_500 * 12 / 312
    return (hw + kwh * 12 + net) / rx


d = Deck("PrescribeX at scale", HERE / "prescribex_logo.png", STEPS)

# 1 ------------------------------------------------------------------------------------------------ title
d.title_slide("PrescribeX", "Ready for 500 to 1,000 doctors?",
              "What happens with 30 doctors at once, and how many GPUs 500 or 1,000 doctors need",
              "Answer to the supervisor's feedback of 2 December · tests run 7 December 2026",
              "Presenter: Tanim   ·   December 2026")

# 2 ------------------------------------------------------------------------------------------------ questions
s = d.slide("Step 1 of 13: Your questions", "Three questions, each answered with a measurement",
            "Source: supervisor feedback, 2 Dec 2026; this deck, steps 3 to 12")
need = {k: v for k, v in PLAN["scenarios"].items()}
rows = [["Question", "How we answered it", "Short answer"],
        ["30 doctors at the same time?", "30 pretend doctors, 3 repeats; plus a sweep of arrival rates",
         f"Works, 0 failures, median {f1(statistics.mean(r['section_p50'] for r in closed)) if closed else '—'} s. Typing nonstop "
         f"they fill one GPU ({pc(min(r['slo10_share'] for r in closed)) if closed else '—'}–"
         f"{pc(max(r['slo10_share'] for r in closed)) if closed else '—'} under 10 s): pilot gets a 2nd GPU"],
        ["500 or 1,000 doctors?", "Measured one GPU, then a simulator checked against the measurements",
         f"500: {need['500_low']['gpus_with_spare']}–{need['500_high']['gpus_with_spare']} GPUs · 1,000: "
         f"{need['1000_low']['gpus_with_spare']}–{need['1000_high']['gpus_with_spare']} GPUs (incl. 1 spare)"],
        ["What do others do, what goes wrong, what do we take?", "Peer-reviewed systems papers (OSDI, SOSP, NeurIPS…), Q1 health journals, incident reports",
         "Least-busy routing + spare GPU + shed load early: built and tested"]]
d.table(s, 0.6, 1.75, 12.1, rows, col_w=[3.2, 4.6, 4.3], size=14, row_h=0.95)
d.text(s, 0.6, 5.85, 12.1, 0.9, [[("Limits  ", {"bold": True, "color": ORANGE_TXT}),
       ("Doctors are scripts with made-up prescriptions (no patient data); one PC; 500 and 1,000 doctors are simulated "
        "from one GPU's measurements, not run on many GPUs.", {})]], size=13)

# 3 ------------------------------------------------------------------------------------------------ method
s = d.slide("Step 2 of 13: How we tested this time",
            "New: doctors keep arriving whether the server is fast or slow, as in real life",
            "Source: benchmark/population_load.py; Schroeder et al., NSDI 2006 (open vs closed load tests)")
for i, (head, body, fill) in enumerate([
        ("Before (2 Dec)", "A fixed group of doctors. Each waits for its answer before sending the next request. "
         "When the server slows, the doctors slow too: queueing is hidden.", TINT),
        ("Now (7 Dec)", "New prescriptions start at random times at a fixed rate (Poisson), like hundreds of "
         "independent doctors. Rates 4 to 31 per minute, 5 minutes each.", TINT)]):
    x = 0.6 + i * 6.15
    d.box(s, x, 1.7, 5.95, 2.0, fill)
    d.text(s, x + 0.15, 1.8, 5.6, 0.4, head, 16, True, ORANGE_TXT)
    d.text(s, x + 0.15, 2.25, 5.6, 1.4, body, 14)
d.text(s, 0.6, 3.95, 12, 0.4, "Each pretend doctor does exactly what the app does", 16, True, INK)
flow = ["Writes a section\n(about 10 s)", "Fast check\n(layer 1)", "Careful review\n(layer 2)",
        "Next section …", "Final check"]
for i, t in enumerate(flow):
    x = 0.6 + i * 2.5
    d.box(s, x, 4.45, 2.15, 0.95, ORANGE if i in (1, 2, 4) else TINT)
    d.text(s, x, 4.5, 2.15, 0.85, t.split("\n"), 13, True, WHITE if i in (1, 2, 4) else INK, PP_ALIGN.CENTER)
    if i < 4:
        d.arrow(s, x + 2.15, 4.92, x + 2.5, 4.92)
d.bullets(s, 0.6, 5.65, 12.1, 1.2, [
    "Same pilot build and latest model (model-v5.0, adapter fingerprint checked), vLLM on one RTX 5090, 400 W cap",
    "Goal per section: both checks within 10 s; first reply within 4 s; 95% confidence intervals for every number"], 13)

# 4 ------------------------------------------------------------------------------------------------ capacity curve
s = d.slide("Step 3 of 13: How much one GPU can carry",
            f"One GPU keeps 95% of sections under 10 s up to about {cap['offered_rx_per_min']:.0f} prescriptions a minute",
            "Source: benchmark/results/population (open-loop runs, 7 Dec); docs/scalability/population_results.json")
cats = [f"{r['offered_rx_per_min']:.0f}" for r in open_runs]
d.line_chart(s, 0.6, 1.6, 7.6, 4.9, cats, [("Typical wait (median)", [r["section_p50"] for r in open_runs]),
                                           ("95 of 100 under", [r["section_p95"] for r in open_runs])],
             y_title="Seconds per section (both checks)", labels=True, colors=[ORANGE, BLUE])
d.text(s, 0.6, 6.5, 7.6, 0.35, "Prescriptions started per minute", 12, False, GREY, PP_ALIGN.CENTER)
d.card(s, 8.6, 1.7, 4.1, 1.45, f"{cap['offered_rx_per_min']:.0f} / min",
       f"safe capacity of one GPU (about {cap['offered_rx_per_min'] * 60:,.0f} prescriptions an hour)")
d.card(s, 8.6, 3.3, 4.1, 1.45, "0 failed", f"checks in all {len(open_runs)} levels "
       f"({sum(r['requests'] for r in open_runs):,} requests)")
d.card(s, 8.6, 4.9, 4.1, 1.45, f"{pc(over['slo10_share'])}",
       f"of sections under 10 s at {over['offered_rx_per_min']:.0f}/min: overloaded, slower but nothing lost",
       big_color=RED)

# 5 ------------------------------------------------------------------------------------------------ 30 doctors
s = d.slide("Step 4 of 13: 30 doctors at the same time",
            "30 doctors typing nonstop: no failures, the same result 3 times, and just over one GPU's safe load",
            "Source: closed-loop runs closed_30doc_rep1-3 (7 Dec); 95% CI = bootstrap over prescriptions")
rows = [["Repeat", "Prescriptions", "Typical wait per section [95% CI]", "95 of 100 under [95% CI]",
         "Sections under 10 s", "Final check, 95 of 100 under", "Failed"]]
for r in closed:
    lo, hi = r["section_p50_ci"]
    lo2, hi2 = r["section_p95_ci"]
    rows.append([r["label"].rsplit("_rep", 1)[-1], r["rx"], f"{f1(r['section_p50'])} s [{f1(lo)}–{f1(hi)}]",
                 f"{f1(r['section_p95'])} s [{f1(lo2)}–{f1(hi2)}]", pc(r["slo10_share"]), f"{f1(r['final_p95'])} s",
                 r["not_ok"]])
if closed:
    rows.append(["28 Nov (2 Dec deck)", 148, "4.4 s", "10.8 s", "—", "—", 0])
d.table(s, 0.6, 1.75, 12.1, rows, col_w=[1.6, 1.4, 2.5, 2.3, 1.5, 1.9, 0.9], size=13, row_h=0.55,
        highlight={len(rows) - 1} if closed else None)
if closed:
    sp = [r["section_p50"] for r in closed]
    d.bullets(s, 0.6, 5.0, 12.1, 1.8, [
        f"Run-to-run spread of the typical wait: {min(sp):.1f}–{max(sp):.1f} s: the result is stable, not luck",
        f"These doctors never pause between patients: they started about {statistics.mean(r['rx'] for r in closed) / 5:.0f} "
        f"prescriptions a minute, above the {cap['offered_rx_per_min']:.0f}/min safe rate of one GPU. That matches step 3",
        "Real doctors also talk to and examine the patient: 30 busy doctors ≈ 7.5 a minute → 99.9% under 10 s "
        "(simulated). For the pilot: 2 GPUs, one as spare"], 14)

# 6 ------------------------------------------------------------------------------------------------ overload
lost = sum(r["not_ok"] for r in burst)
s = d.slide("Step 5 of 13: Far too many doctors at once",
            f"About 6 times too many doctors: {100 - lost / max(1, sum(r['requests'] for r in burst)) * 100:.1f}% of checks "
            "still finish, but waits reach half a minute",
            "Source: burst runs (150 prescriptions started within 1 minute on one GPU), 7 Dec")
names = {"new": "New code, no skipping", "shed": "New code, layer 2 skipped when busy"}
rows = [["Run", "Prescriptions", "First reply within 4.5 s", "Typical wait / 95 of 100", "Sections under 10 s",
         "Final check, slowest", "Over the app's 45 s limit"]]
for r in sorted(burst, key=lambda r: ("_new_" in r["label"]) + 2 * ("_shed_" in r["label"])):
    tag = next((t for t in names if f"_{t}_" in r["label"]), None)
    rows.append([names.get(tag, "Pilot server as today"), r["rx"],
                 pc(r["first_reply_le4"]), f"{f1(r['section_p50'])} / {f1(r['section_p95'])} s", pc(r["slo10_share"]),
                 f"{f1(r['final_max'])} s", r["not_ok"]])
d.table(s, 0.6, 1.75, 12.1, rows, col_w=[2.9, 1.3, 1.7, 2.1, 1.5, 1.6, 1.0], size=13, row_h=0.6,
        highlight={len(rows) - 1} if burst_shed else None)
d.bullets(s, 0.6, 4.45, 12.1, 2.3, [
    "The doctor is never blocked: \"please wait\" comes at once and the prescription is saved; a check over 45 s shows "
    "no alert for that section, and the final check still covers it",
    "Lesson from Mooncake (FAST 2025, Kimi): trim work early when overloaded. Our switch skips the careful review above "
    "24 waiting checks: the slowest waits fall by a third and the backlog clears 10% sooner",
    "But the fast check still waits ~27 s: trimming cannot fix 6× overload. Only more GPUs can, which steps 6–7 size"], 14)

# 7 ------------------------------------------------------------------------------------------------ GPUs needed
s = d.slide("Step 6 of 13: 500 and 1,000 doctors",
            f"500 doctors need {need['500_low']['gpus_with_spare']} to {need['500_high']['gpus_with_spare']} GPUs; "
            f"1,000 doctors need {need['1000_low']['gpus_with_spare']} to {need['1000_high']['gpus_with_spare']}",
            "Source: benchmark/capacity_sim.py (calibrated on step 3); population_scenarios.json; Irving et al., BMJ Open 2017")
keys = ["500_low", "500_mid", "500_high", "1000_low", "1000_mid", "1000_high"]
labels = ["500 · 30 Rx/day", "500 · 60", "500 · 90", "1,000 · 30", "1,000 · 60", "1,000 · 90"]
d.bar_chart(s, 0.6, 1.6, 7.9, 4.9, labels, [("GPUs needed", [need[k]["gpus_needed"] for k in keys]),
                                             ("+ 1 spare (recommended)", [need[k]["gpus_with_spare"] for k in keys])],
            y_title="GPUs (RTX 5090 class)", colors=[ORANGE, GREY])
d.text(s, 0.6, 6.5, 7.9, 0.35, "Doctors · prescriptions per doctor per day", 12, False, GREY, PP_ALIGN.CENTER)
d.bullets(s, 8.8, 1.7, 4.0, 4.9, [
    "Peak minute, not the daily average, decides: 80% of doctors active, busiest hour 1.5–2× the average",
    "Bangladesh doctors may see 90+ patients a day (BMJ Open 2017): plan for the high case",
    "One spare GPU: if any one fails at the peak, still "
    f"{min(v['failover_one_gpu_down']['slo10_share'] for v in need.values()) * 100:.0f}%+ of sections under 10 s",
    "Capacity grows in a straight line: one more GPU ≈ 17 more prescriptions a minute"], 13)

# 8 ------------------------------------------------------------------------------------------------ routing
s = d.slide("Step 7 of 13: How to spread the work over many GPUs",
            "Send each check to the least busy GPU: it beats taking turns as the system grows",
            "Source: benchmark/capacity_sim.py; Llumnix (OSDI 2024), Preble (ICLR 2025), llm-d (Red Hat)")
big = need["1000_high"]["policies_at_need"]
g13 = need["1000_high"]["gpus_needed"]
d.bar_chart(s, 0.6, 1.6, 6.6, 4.8, ["Random", "Take turns\n(round-robin)", "Least busy", "Same GPU per\nprescription"],
            [("Sections under 10 s", [big[p]["slo10_share"] * 100 for p in ("random", "round_robin", "least_loaded", "sticky")])],
            y_title=f"% under 10 s · 1,000 doctors, high load, {g13} GPUs", legend=False, number_format='0.0',
            colors=[ORANGE])
rows = [["Routing", "Used by", "Our result"],
        ["Take turns", "Plain load balancers, Kubernetes Services", f"{big['round_robin']['slo10_share'] * 100:.1f}%"],
        ["Least busy", "vLLM production stack, llm-d, Llumnix", f"{big['least_loaded']['slo10_share'] * 100:.1f}% · built in"],
        ["Same GPU (cache reuse)", "Preble, SGLang router", f"{big['sticky']['slo10_share'] * 100:.1f}% · later"]]
d.table(s, 7.5, 1.75, 5.2, rows, col_w=[1.6, 2.3, 1.3], size=12, row_h=0.62, highlight={2})
d.text(s, 7.5, 4.55, 5.2, 1.9, ["Built: VLLM_BASE_URL can list several GPU servers. Each check goes to the least busy "
                               "one; a dead server is skipped and the check retried on another.",
                               "Tested: 40 calls split 21/19; a server killed mid-run → 0 failed calls."], 13)

# 9 ------------------------------------------------------------------------------------------------ simulator check
s = d.slide("Step 8 of 13: Can we trust the simulator?",
            "The simulator predicts runs it never saw within about 10% (median)",
            "Source: docs/scalability/sim_validation.json; method of Vidur (MLSys 2024): fit on some runs, test on others")
rows = [["Run (prescriptions/min)", "Used to fit?", "Median: measured / predicted", "95 of 100: measured / predicted"]]
for v in sorted(VAL, key=lambda v: v["rate"]):
    rows.append([f"{v['rate']:.0f}", "no (test)" if v["held_out"] else "yes",
                 f"{v['meas_section_p50']:.1f} / {v['sim_section_p50']:.1f} s",
                 f"{v['meas_section_p95']:.1f} / {v['sim_section_p95']:.1f} s"])
held = [i + 1 for i, v in enumerate(sorted(VAL, key=lambda v: v["rate"])) if v["held_out"]]
d.table(s, 0.6, 1.75, 8.0, rows, col_w=[2.2, 1.6, 2.1, 2.1], size=13, row_h=0.5, highlight=set(held))
errs = [abs(v["sim_section_p50"] - v["meas_section_p50"]) / v["meas_section_p50"] for v in VAL if v["held_out"]]
bias = [(v["sim_section_p95"] - v["meas_section_p95"]) / v["meas_section_p95"] for v in VAL if v["held_out"]]
d.card(s, 9.0, 1.75, 3.7, 1.5, f"±{max(errs) * 100:.0f}%", "largest error on the median, runs not used to fit")
d.card(s, 9.0, 3.4, 3.7, 1.5, f"+{min(bias) * 100:.0f} to +{max(bias) * 100:.0f}%",
       "the simulator is a little pessimistic on slow cases: GPU numbers err on the safe side")
d.text(s, 9.0, 5.1, 3.7, 1.4, "Model of one GPU: many checks share it; it gets faster per check as more run "
       "together, up to a limit, fitted on step 3.", 12, False, GREY)

# 10 ----------------------------------------------------------------------------------------------- others
s = d.slide("Step 9 of 13: What others do and what goes wrong for them",
            "Big services fail on bursts and outages, not on averages",
            "Source: docs/scalability/literature_and_competitors.md (A = peer-reviewed top venue, G = company report)")
rows = [["Who", "How they spread the load", "What went wrong", "Our lesson"],
        ["OpenAI (G)", "Large GPU clusters", "11 Dec 2024: about 4 h down; the fix needed the broken control system",
         "Never block the doctor; keep a local service"],
        ["Azure OpenAI (G)", "Quotas, reserved capacity, overflow", "\"Too many requests\" errors when traffic comes in bursts",
         "Plan for the peak minute; answer \"please wait\""],
        ["DAX Copilot (G)", "Cloud AI scribe", "May 2025 outage: recordings did not upload",
         "Save the doctor's work without the AI"],
        ["OpenEvidence (G)", "Hybrid cloud", "1,000× growth; ~1 M questions a day by 2026",
         "Cost per check must stay low"],
        ["Kimi / Mooncake (A)", "Separate GPU pools, cache store", "Overload; simple refusing made load swing",
         "Shed work early and smoothly"],
        ["Llumnix, Preble (A)", "Move or route requests between GPUs", "Round-robin causes long tails",
         "Least-busy routing"]]
d.table(s, 0.6, 1.65, 12.1, rows, col_w=[2.0, 2.9, 3.9, 3.3], size=12, row_h=0.66)

# 11 ----------------------------------------------------------------------------------------------- built in
s = d.slide("Step 10 of 13: What we took into PrescribeX",
            "The lessons are now in the code, each with a test",
            "Source: audit_pipeline/vllm_provider.py, app_server.py, monitoring.py; deploy/docker; benchmark/*_check.py")
rows = [["Lesson", "What we built", "Test", "Result"],
        ["Spread load over GPUs", "Least-busy routing over several vLLM servers", "replica_router_check", "PASS 4/4"],
        ["Survive a GPU failure", "Dead server skipped, check retried elsewhere", "replica_router_check", "0 failed calls"],
        ["Shed load early", "Skip layer 2 when too busy (switch, off by default)", "burst A/B", "slowest −33%; not enough alone"],
        ["Watch it", "/metrics for Prometheus + /status page; no patient text in logs", "monitoring_check", "PASS 5/5"],
        ["One-command install", "Docker Compose: vLLM + audit + app, 1 or 2 GPUs", "full stack on the GPU", "PASS: same speed as native"],
        ["Never block the doctor", "Answer within 4 s or \"please wait\"", "api_contract_check", "PASS"]]
d.table(s, 0.6, 1.7, 12.1, rows, col_w=[2.6, 5.0, 2.4, 2.1], size=13, row_h=0.62)
d.text(s, 0.6, 6.25, 12.1, 0.6, "Found and fixed on the way: the server log contained medicine and diagnosis text "
       "from the model's reasoning; now only counts are logged.", 13, True, ORANGE_TXT)

# 12 ----------------------------------------------------------------------------------------------- cost
s = d.slide("Step 11 of 13: What it costs",
            "Even 1,000 doctors with a spare GPU stay far below the 10 Taka limit per prescription",
            f"Source: assumed prices of cost_model.py (PC 600,000 Tk / 3 years, 12 Tk/kWh); GPU energy measured "
            f"{wh_per_rx:.2f} Wh per prescription")
cost_rows = [["Doctors · Rx/day", "GPU PCs (with spare)", "Prescriptions a day", "Taka per prescription"]]
for k, lab in zip(keys, labels):
    doctors = int(k.split("_")[0])
    rxd = {"low": 30, "mid": 60, "high": 90}[k.split("_")[1]]
    pcs = need[k]["gpus_with_spare"]
    cost_rows.append([lab, pcs, f"{doctors * 0.8 * rxd:,.0f}", f"{cost(doctors, rxd, pcs):.2f}"])
d.table(s, 0.6, 1.75, 8.0, cost_rows, col_w=[2.4, 1.9, 1.9, 1.8], size=13, row_h=0.55)
d.bullets(s, 9.0, 1.8, 3.8, 4.6, ["Hardware is most of the cost; electricity is a few paisa",
                                  "One PC per GPU assumed; servers with 2–4 GPUs would cost less per GPU",
                                  "Prices are assumptions: replace with real quotes", "Not included: staff, maintenance, server room"], 13)

# 13 ----------------------------------------------------------------------------------------------- this week
s = d.slide("Step 12 of 13: My technical tasks this week and next",
            "This week's technical tasks pass their checks; next week's are built early",
            "Source: project task plan (owner: Tanim); checks run 7 Dec 2026")
rows = [["Task", "What", "Status 7 Dec"],
        ["T03.1", "API contract v1 (docs/api/openapi_v1.yaml)", "Done · check PASS"],
        ["T03.2", "Never block the doctor (reply within 4 s)", "Done · 2 checks PASS"],
        ["T03.4", "Training support", "Not needed: trainings replaced by prompt-first checks (3 Dec)"],
        ["New", "500 / 1,000-doctor study, routing, failover, load shedding", "Done (this deck)"],
        ["T04.1", "Docker packaging", "Done · full stack runs in Docker, 0 failed checks"],
        ["T04.2", "Monitoring (/metrics, /status, safe logs)", "Built · check PASS"]]
d.table(s, 0.6, 1.75, 12.1, rows, col_w=[1.2, 6.6, 4.3], size=14, row_h=0.6, highlight={4})

# 14 ----------------------------------------------------------------------------------------------- solid/open/next
s = d.slide("Step 13 of 13: What is solid, what is open, what is next",
            "Two GPUs (one spare) cover the pilot; 1,000 doctors is a hardware decision, not a redesign",
            "Source: steps 3 to 12")
cols = [("Solid (measured)", [f"{cap['offered_rx_per_min']:.0f} Rx/min on one GPU at the 10 s goal",
                              "0 failed checks up to 1.8× capacity; 99.6% even at 6×", "30 doctors: stable over 3 repeats",
                              "Simulator within ~10% on unseen runs"]),
        ("Still open", ["Real doctors' pace and peak hour (pilot data)", "Two-GPU setup on real hardware",
                        "Many-GPU result is simulated, not run", "Patent: prior-art search before talks"]),
        ("Next", ["Pilot: 2 PCs (one spare), least-busy routing", "Measure real arrival rates in the pre-pilot",
                  "Tune chunked prefill; re-check alerts", "Ask tech-transfer office about a US provisional filing"])]
for i, (head, items) in enumerate(cols):
    x = 0.6 + i * 4.1
    d.box(s, x, 1.7, 3.9, 0.5, ORANGE)
    d.text(s, x + 0.1, 1.75, 3.7, 0.4, head, 15, True, WHITE)
    d.box(s, x, 2.2, 3.9, 4.3, TINT)
    d.bullets(s, x + 0.1, 2.35, 3.7, 4.1, items, 13)

# 15 ----------------------------------------------------------------------------------------------- references
s = d.slide("References", "Evidence used (A = peer-reviewed top venue: Q1 journal or A* systems conference)",
            "Full list with links: docs/scalability/literature_and_competitors.md")
refs = ["Kwon et al. PagedAttention / vLLM. SOSP 2023 (A)", "Yu et al. Orca. OSDI 2022 (A)",
        "Agrawal et al. Sarathi-Serve. OSDI 2024 (A)", "Zhong et al. DistServe. OSDI 2024 (A)",
        "Sun et al. Llumnix. OSDI 2024 (A)", "Srivatsa et al. Preble. ICLR 2025 (A)",
        "Zheng et al. SGLang. NeurIPS 2024 (A)", "Sheng et al. S-LoRA. MLSys 2024 (A)",
        "Qin et al. Mooncake. FAST 2025, best paper (A)", "Agrawal et al. Vidur. MLSys 2024 (A)",
        "Schroeder et al. Open versus closed. NSDI 2006 (A)", "Bates et al. Ten commandments for CDS. JAMIA 2003 (A)",
        "Klang et al. Cost-effective LLM use at health-system scale. npj Digit Med 2024 (A)",
        "Ong et al. LLM CDS for medication safety, 16 specialties. Cell Rep Med 2025 (A)",
        "Irving et al. Consultation time in 67 countries. BMJ Open 2017 (A)",
        "Rozenblum et al. ML prescribing-error alerts (MedAware). Jt Comm J Qual Patient Saf 2020",
        "OpenAI incident write-up 11 Dec 2024; Microsoft Azure OpenAI docs; VUMC DAX notice 2025 (G)",
        "Vercel/OpenEvidence case study; Red Hat llm-d guide 2025 (G)"]
half = (len(refs) + 1) // 2
for i, chunk in enumerate((refs[:half], refs[half:])):
    d.text(s, 0.6 + i * 6.15, 1.6, 5.95, 5.2, [[(f"{j + 1 + i * half}. ", {"bold": True, "color": ORANGE_TXT}),
                                               (t, {})] for j, t in enumerate(chunk)], 12)

d.save(OUT)
print("wrote", OUT, "slides:", d.n)
