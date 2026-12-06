"""Report deck: one GPU, a 1,000-doctor hospital, 10/20/50 doctors at once, all in Docker (style of the December deck).

    python docs/scalability/build_hospital_deck.py
Reads hospital_docker_results.json (python -m benchmark.population_report benchmark/results/hospital_docker
docs/scalability/hospital_docker_results.json), population_results.json and population_plan.json.
"""

from __future__ import annotations

import json
import statistics
import sys
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE))
from deck_kit import BLUE, GREEN, GREY, INK, ORANGE, ORANGE_TXT, RED, TINT, WHITE, Deck, PP_ALIGN  # noqa: E402

H = json.loads((HERE / "hospital_docker_results.json").read_text(encoding="utf-8"))
NATIVE = {r["label"]: r for r in json.loads((HERE / "population_results.json").read_text(encoding="utf-8"))}
PLAN = json.loads((HERE / "population_plan.json").read_text(encoding="utf-8"))["scenarios"]
OUT = HERE / "PrescribeX_Hospital_OneGPU_Docker_Dec2026.pptx"
STEPS = 8
CAP = 17.1          # one GPU's safe rate (population_study.md §2.1): 95% of sections within 10 s
DOCKER_11 = {"rate": 11.1, "p50": 2.1, "p95": 6.1, "slo": 1.0, "rx": 27, "req": 289}   # full-stack run, 7 Dec 03:13


def f1(x):
    return "—" if x is None else f"{x:.1f}"


def pc(x):
    return "—" if x is None else f"{x * 100:.0f}%"


levels = sorted({r["closed_doctors"] for r in H})
by = {n: [r for r in H if r["closed_doctors"] == n] for n in levels}


def mean(n, key):
    v = [r[key] for r in by[n] if r.get(key) is not None]
    return statistics.mean(v) if v else None


def started_per_min(n):        # prescriptions started per minute in the 5-minute window
    return statistics.mean(r["rx"] for r in by[n]) / 5


worst = max(levels)
ok_levels = [n for n in levels if min(r["slo10_share"] for r in by[n]) >= 0.95]
best_ok = max(ok_levels) if ok_levels else None
failed = sum(r["not_ok"] for r in H)
requests = sum(r["requests"] for r in H)


def doctors_per_gpu(rx_day, peak):
    return CAP / (0.8 * rx_day / 600 * peak)


d = Deck("PrescribeX · one GPU, in Docker", HERE / "prescribex_logo.png", STEPS)

# 1 title
d.title_slide("PrescribeX", "A 1,000-doctor hospital on one GPU?",
              "10, 20 and 50 doctors writing prescriptions at the same time, the whole system running in Docker",
              "Consolidated test, 7 December 2026 · RTX 5090 · model-v5.0 on vLLM 0.34",
              "Presenter: Tanim   ·   December 2026")

# 2 answers
s = d.slide("Step 1 of 8: The questions", "One GPU carries a hospital's quiet hours, not a 1,000-doctor peak",
            "Source: this deck, steps 3 to 7; docs/scalability/hospital_docker_report.md")
rows = [["Question", "Answer", "Evidence"]]
for n in levels:
    rows.append([f"{n} doctors writing at once?",
                 f"{'Fine' if min(r['slo10_share'] for r in by[n]) >= 0.95 else 'Slower than the 10 s goal'}: "
                 f"typical wait {f1(mean(n, 'section_p50'))} s, {pc(mean(n, 'slo10_share'))} of sections under 10 s",
                 f"2 runs, {sum(r['requests'] for r in by[n]):,} checks, {sum(r['not_ok'] for r in by[n])} failed"])
rows.append(["1,000 doctors on one GPU?",
             f"No at the busy hour: one GPU covers about {doctors_per_gpu(90, 2):.0f}–{doctors_per_gpu(30, 1.5):.0f} "
             f"doctors; 1,000 need {PLAN['1000_low']['gpus_with_spare']}–{PLAN['1000_high']['gpus_with_spare']} GPUs",
             "Safe rate 17 prescriptions/min (7 Dec sweep) + simulator"])
rows.append(["Does Docker cost speed?", "No: same waits as without Docker; 8% less memory for waiting work",
             f"{DOCKER_11['req']} checks at 11/min, side by side"])
d.table(s, 0.6, 1.7, 12.1, rows, col_w=[3.0, 5.9, 3.2], size=13, row_h=0.72)

# 3 set-up
s = d.slide("Step 2 of 8: What we ran", "The whole PrescribeX system ran in three Docker containers on one GPU",
            "Source: deploy/docker/compose.yaml; benchmark/population_load.py (closed loop); docs/INSTALL_DOCKER.md")
d.box(s, 5.5, 1.6, 7.3, 1.3, WHITE, line=ORANGE)   # Docker frame, drawn first so the boxes sit on top
boxes = [("Doctors\n(browser)", TINT, INK), ("Cloudflare\nTunnel (HTTPS)", TINT, INK), ("app\ncontainer", ORANGE, WHITE),
         ("audit\ncontainer", ORANGE, WHITE), ("vLLM container\n+ RTX 5090", ORANGE, WHITE)]
for i, (t, fill, col) in enumerate(boxes):
    x = 0.6 + i * 2.5
    d.box(s, x, 1.75, 2.1, 1.0, fill)
    d.text(s, x, 1.82, 2.1, 0.9, t.split("\n"), 14, True, col, PP_ALIGN.CENTER)
    if i < 4:
        d.arrow(s, x + 2.1, 2.25, x + 2.5, 2.25)
d.text(s, 5.6, 2.9, 7.1, 0.35, "inside Docker (one command: docker compose up)", 12, True, ORANGE_TXT, PP_ALIGN.CENTER)
d.bullets(s, 0.6, 3.5, 12.1, 3.3, [
    "Each pretend doctor writes a made-up prescription section by section, as the app does: fast check (layer 1), "
    "careful review (layer 2), next section, final check",
    "Doctors type nonstop: about 10 s per section and no pause between patients, so this is a worst case",
    f"{', '.join(str(n) for n in levels)} doctors at the same time, 5 minutes each, repeated twice; GPU capped at 400 W",
    "A 1,000-doctor hospital: only some doctors write at any one moment, the rest talk to or examine patients. "
    "Its busy hour (30 patients a day each) starts about 60 prescriptions a minute, twice what 50 nonstop writers start",
    "Cloudflare Tunnel (doctors' access) was not part of the timing: it adds the internet's own delay"], 14)

# 4 results table
s = d.slide("Step 3 of 8: Results", f"{best_ok or '—'} doctors at once stay within the goal; {worst} wait several times longer",
            "Source: benchmark/results/hospital_docker; 95% CI = bootstrap over prescriptions; goal: both checks within 10 s")
rows = [["Doctors at once", "Run", "Prescriptions", "Typical wait [95% CI]", "95 of 100 under [95% CI]",
         "Sections under 10 s", "Final check, 95 of 100", "Failed"]]
for n in levels:
    for r in by[n]:
        lo, hi = r["section_p50_ci"]
        lo2, hi2 = r["section_p95_ci"]
        rows.append([n, r["label"].rsplit("rep", 1)[-1], r["rx"], f"{f1(r['section_p50'])} s [{f1(lo)}–{f1(hi)}]",
                     f"{f1(r['section_p95'])} s [{f1(lo2)}–{f1(hi2)}]", pc(r["slo10_share"]),
                     f"{f1(r['final_p95'])} s", r["not_ok"]])
d.table(s, 0.6, 1.7, 12.1, rows, col_w=[1.5, 0.8, 1.5, 2.3, 2.4, 1.4, 1.5, 0.7], size=13, row_h=0.5)
d.text(s, 0.6, 5.5 if len(rows) <= 7 else 5.8, 12.1, 1.0,
       f"{failed} of {requests:,} checks failed or passed the app's time limit. "
       "Run-to-run differences are small: the two repeats agree.", 14, True, ORANGE_TXT)

# 5 chart
s = d.slide("Step 4 of 8: How the wait grows", "Waits stay flat until the GPU is full, then grow quickly",
            "Source: benchmark/results/hospital_docker (mean of 2 runs per level)")
cats = [str(n) for n in levels]
d.line_chart(s, 0.6, 1.6, 7.4, 4.9, cats, [("Typical wait (median)", [mean(n, "section_p50") for n in levels]),
                                           ("95 of 100 under", [mean(n, "section_p95") for n in levels])],
             y_title="Seconds per section (both checks)", labels=True, colors=[ORANGE, BLUE])
d.text(s, 0.6, 6.5, 7.4, 0.35, "Doctors writing at the same time", 12, False, GREY, PP_ALIGN.CENTER)
for i, n in enumerate(levels):
    d.card(s, 8.4, 1.7 + i * 1.6, 4.3, 1.45, pc(mean(n, "slo10_share")),
           f"{n} doctors: sections under 10 s · they start ≈ {started_per_min(n):.0f} prescriptions/min "
           f"({started_per_min(n) / CAP * 100:.0f}% of one GPU's safe rate)",
           big_color=GREEN if mean(n, "slo10_share") >= 0.95 else (ORANGE_TXT if mean(n, "slo10_share") >= 0.8 else RED))

# 6 1,000 doctors
s = d.slide("Step 5 of 8: What this means for a 1,000-doctor hospital",
            f"One GPU serves about {doctors_per_gpu(90, 2):.0f} to {doctors_per_gpu(30, 1.5):.0f} doctors at the busy hour",
            "Source: safe rate 17 Rx/min (population_study.md §2.1); 80% of doctors active, 10-hour day; "
            "population_plan.json (simulator, checked on held-out runs)")
rows = [["Patients per doctor a day", "Busy hour vs average", "Doctors one GPU serves", "GPUs for 1,000 doctors (+1 spare)"]]
for rxd, peak, key in ((30, 1.5, "1000_low"), (60, 1.5, "1000_mid"), (90, 2.0, "1000_high")):
    rows.append([rxd, f"{peak:g}×", f"≈ {doctors_per_gpu(rxd, peak):.0f}",
                 f"{PLAN[key]['gpus_needed']} (+1) = {PLAN[key]['gpus_with_spare']}"])
d.table(s, 0.6, 1.75, 7.6, rows, col_w=[2.0, 1.7, 1.9, 2.0], size=14, row_h=0.6)
d.bullets(s, 8.6, 1.75, 4.2, 4.8, [
    "On one GPU, a 1,000-doctor hospital is fine at night and in quiet hours, but at the busy hour checks would "
    "queue: 50 nonstop writers already wait 3 times longer (step 3), and at twice that load waits reach half a minute (overload test, scale deck)",
    "Doctors are never blocked: the prescription is saved and the check arrives late or as \"please wait\"",
    "Fix = more GPUs, with checks sent to the least busy one (built and tested)"], 13)

# 7 Docker vs native and Docker vs Cloudflare
s = d.slide("Step 6 of 8: Is Docker a good decision?",
            "Docker and Cloudflare do different jobs: use both, Docker for hospital servers",
            "Source: side-by-side runs 7 Dec (native 10.7 Rx/min vs Docker 11.1 Rx/min); docs/INSTALL_DOCKER.md")
nat = NATIVE.get("open_12pm_rep1", {})
rows = [["Same load, one GPU", "Typical wait", "95 of 100 under", "Under 10 s", "Memory for waiting work"],
        ["Without Docker (WSL)", f"{f1(nat.get('section_p50'))} s", f"{f1(nat.get('section_p95'))} s",
         pc(nat.get("slo10_share")), "63,286 tokens"],
        ["In Docker", f"{DOCKER_11['p50']} s", f"{DOCKER_11['p95']} s", pc(DOCKER_11["slo"]), "58,487 tokens (−8%)"]]
d.table(s, 0.6, 1.7, 12.1, rows, col_w=[3.1, 2.0, 2.2, 1.8, 3.0], size=13, row_h=0.5)
rows = [["", "What it does", "PrescribeX"],
        ["Cloudflare Tunnel", "Safe road from doctors' browsers to the app (HTTPS, no open ports)", "Keep, in every setting"],
        ["Docker", "Packs and runs vLLM + audit + app the same way on any server", "Hospital / CMED servers"],
        ["Plain scripts (today)", "Runs the same parts by hand on this PC", "Keep for the pilot PC"]]
d.table(s, 0.6, 3.6, 12.1, rows, col_w=[2.6, 6.2, 3.3], size=13, row_h=0.55, highlight={2})
d.text(s, 0.6, 5.95, 12.1, 0.9, "Docker Desktop (this PC) is free for education and small companies; hospital servers "
       "use Docker Engine on Linux, which is free and open source.", 13, False, GREY)

# 8 Docker explained
s = d.slide("Step 7 of 8: What Docker does, in one picture",
            "An image is a sealed box with the program and everything it needs; a container is that box running",
            "Source: deploy/docker (Dockerfile.audit, Dockerfile.app, compose.yaml)")
items = [("Image", "Frozen package: system files + Python/Node + libraries + our code. Built from a recipe "
          "(Dockerfile). Ours: audit 730 MB, app 876 MB, vLLM 36 GB"),
         ("Container", "A running copy of an image, walled off from the rest of the computer; starts in seconds; "
          "shares the computer's core, so it is light"),
         ("Volume", "Storage plugged in from outside: model files and saved prescriptions live here, never inside an "
          "image"),
         ("Compose", "One file that starts all containers in order (vLLM → audit → app), checks their health every "
          "15 s and restarts them if they fail")]
for i, (head, body) in enumerate(items):
    x, y = 0.6 + (i % 2) * 6.15, 1.7 + (i // 2) * 2.45
    d.box(s, x, y, 5.95, 2.2, TINT)
    d.text(s, x + 0.15, y + 0.1, 5.6, 0.45, head, 18, True, ORANGE_TXT)
    d.text(s, x + 0.15, y + 0.6, 5.6, 1.5, body, 14)

# 9 limits and next
s = d.slide("Step 8 of 8: Limits and next steps", "Measured on one GPU with scripted doctors: next, real doctors' pace",
            "Source: this deck")
cols = [("Solid", [f"{requests:,} checks in Docker on one GPU", "Repeats agree", "Docker as fast as without it",
                   "No secrets or patient data in the images"]),
        ("Limits", ["Scripted doctors, made-up prescriptions", "Nonstop typing: a worst case",
                    "Internet delay (Cloudflare) not timed", "Many-GPU numbers are simulated"]),
        ("Next", ["Measure real pace in the pre-pilot", "Pilot: 2 GPUs (one spare), Cloudflare",
                  "CMED / hospital: Docker on Linux, GPUs sized from step 5", "Two-GPU Docker test on real hardware"])]
for i, (head, its) in enumerate(cols):
    x = 0.6 + i * 4.1
    d.box(s, x, 1.7, 3.9, 0.5, ORANGE)
    d.text(s, x + 0.1, 1.75, 3.7, 0.4, head, 15, True, WHITE)
    d.box(s, x, 2.2, 3.9, 4.3, TINT)
    d.bullets(s, x + 0.1, 2.35, 3.7, 4.1, its, 13)

d.save(OUT)
print("wrote", OUT, "slides:", d.n)
