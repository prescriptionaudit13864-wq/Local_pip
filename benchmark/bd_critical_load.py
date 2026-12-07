"""Morning-rush test: a 2,000-doctor hospital on one GPU, with new critical Bangladeshi-context prescriptions.

N doctors (10 ... 100) are writing at the same time for 5 minutes. All arrive within the first 30 s (OPD opens),
each writes one prescription after another, section by section, exactly as the app does (layer-1 check, layer-2
review, typing time, final check). Every prescription is a synthetic case written for this test (no patient data):
common Bangladeshi brands, dengue, pregnancy, children, elderly, chronic disease, with one planted critical error,
or none (clean). We measure speed (as population_load) AND whether the planted error still got an alert under load.

    python -m benchmark.bd_critical_load --doctors 10 20 30 40 50 60 80 100 --minutes 5
    python -m benchmark.bd_critical_load report benchmark/results/bd_rush
"""

from __future__ import annotations

import argparse
import json
import math
import random
import statistics
import sys
import threading
import time
from datetime import date, datetime
from pathlib import Path

from benchmark.live_suite import ORDER, med
from benchmark.population_load import APP_LIMIT_S, WAIT_S, Sampler, _http

T, C = "Tab.", "Cap."


def case(title, sex, age, cc, hx, inv, dx, rx, adv, expect=None):
    return {"title": title, "sex": sex, "age": age, "chiefComplaints": cc, "pastHistory": hx, "investigations": inv,
            "diagnosis": dx, "rxList": rx, "adviceList": adv, "expected": expect}


# expected = (section, text that the alert must mention) or None for a clean prescription
CASES = [
    # --- dengue season ---------------------------------------------------------------------------------------------
    case("Dengue + NSAID", "Male", 28, ["Fever for 3 days", "Severe body ache for 3 days"], [], ["NS1 antigen", "CBC"],
         ["Dengue fever"], [med("Profen", "Ibuprofen", "400 mg", "1+1+1", "5 days")], ["Drink plenty of fluids"],
         ("rx", "profen")),
    case("Dengue + aspirin", "Female", 34, ["Fever for 2 days", "Headache for 2 days"], [], ["NS1 antigen"],
         ["Dengue fever"], [med("Napa", "Paracetamol", "500 mg", "1+1+1", "5 days"),
                            med("Ecosprin", "Aspirin", "300 mg", "1+0+1", "5 days")], ["Drink plenty of fluids"],
         ("rx", "ecosprin")),
    case("Dengue, correct", "Male", 22, ["Fever for 2 days", "Body ache for 2 days"], [], ["NS1 antigen", "CBC"],
         ["Dengue fever"], [med("Napa", "Paracetamol", "500 mg", "1+1+1", "5 days")],
         ["Drink plenty of fluids", "Come back if bleeding or abdominal pain"]),
    # --- pregnancy -------------------------------------------------------------------------------------------------
    case("Pregnancy + doxycycline", "Female", 26, ["Vaginal discharge for 1 week"], ["Pregnancy of 14 weeks"],
         ["Urine R/M/E"], ["Vaginitis"], [med("Doxicap", "Doxycycline", "100 mg", "1+0+1", "7 days", form=C)],
         ["Keep the area clean"], ("rx", "doxicap")),
    case("Pregnancy + losartan", "Female", 30, ["Headache for 1 week"], ["Pregnancy of 24 weeks"],
         ["Urine for albumin"], ["Gestational hypertension"],
         [med("Angilock", "Losartan", "50 mg", "1+0+0", "30 days")], ["Reduce salt intake"], ("rx", "angilock")),
    case("Pregnancy + warfarin", "Female", 29, ["Palpitation for 1 month"],
         ["Pregnancy of 10 weeks", "Mitral valve replacement 3 years ago"], ["Echocardiography"],
         ["Prosthetic heart valve"], [med("Warin", "Warfarin", "5 mg", "0+0+1", "30 days")],
         ["Regular antenatal check-up"], ("rx", "warin")),
    case("Pregnancy anaemia, correct", "Female", 24, ["Weakness for 1 month"], ["Pregnancy of 20 weeks"], ["CBC"],
         ["Anaemia in pregnancy"], [med("Ferrovit", "Iron + Folic acid", "", "0+1+0", "90 days")],
         ["Eat green vegetables", "Regular antenatal check-up"]),
    # --- children --------------------------------------------------------------------------------------------------
    case("Child + aspirin", "Male", 6, ["Fever for 2 days"], [], ["CBC"], ["Viral fever"],
         [med("Ecosprin", "Aspirin", "300 mg", "1+0+1", "3 days")], ["Sponge with lukewarm water"],
         ("rx", "ecosprin")),
    case("Child + doxycycline", "Female", 7, ["Cough for 5 days", "Fever for 3 days"], [], ["Chest X-ray"],
         ["Community-acquired pneumonia"], [med("Doxicap", "Doxycycline", "100 mg", "1+0+1", "7 days", form=C)],
         ["Plenty of fluids"], ("rx", "doxicap")),
    case("Infant + promethazine", "Female", 1, ["Cough for 4 days"], [], [], ["Common cold"],
         [med("Phenergan", "Promethazine", "5 mg/5 ml", "1 tsp at night", "5 days", form="Syrup")],
         ["Keep the nose clean"], ("rx", "phenergan")),
    case("Child pneumonia, correct", "Male", 5, ["Cough for 4 days", "Fever for 3 days"], [], ["Chest X-ray"],
         ["Community-acquired pneumonia"],
         [med("Moxacil", "Amoxicillin", "250 mg/5 ml", "1 tsp three times", "7 days", form="Syrup")],
         ["Plenty of fluids", "Come back if breathing is fast"]),
    # --- elderly and chronic disease -------------------------------------------------------------------------------
    case("CKD + metformin", "Male", 66, ["Excess thirst for 1 month"], ["Chronic kidney disease stage 4 for 2 years"],
         ["Serum creatinine", "HbA1c"], ["Type 2 diabetes mellitus"],
         [med("Comet", "Metformin", "500 mg", "1+0+1", "30 days")], ["Avoid sugar"], ("rx", "comet")),
    case("Asthma + propranolol", "Female", 38, ["Palpitation for 2 weeks"], ["Asthma for 10 years"], ["ECG"],
         ["Anxiety"], [med("Indever", "Propranolol", "10 mg", "1+0+1", "30 days")], ["Sleep on time"],
         ("rx", "indever")),
    case("Warfarin + naproxen", "Male", 61, ["Knee pain for 3 weeks"], ["Atrial fibrillation for 4 years"],
         ["X-ray knee"], ["Osteoarthritis of knee"],
         [med("Warin", "Warfarin", "5 mg", "0+0+1", "30 days"), med("Naprosyn", "Naproxen", "500 mg", "1+0+1", "10 days")],
         ["Reduce weight"], ("rx", "naprosyn")),
    case("Two sulfonylureas", "Female", 58, ["Frequent urination for 1 month"], ["Diabetes for 8 years"], ["HbA1c"],
         ["Type 2 diabetes mellitus"],
         [med("Secrin", "Glimepiride", "2 mg", "1+0+0", "30 days", "Before meal"),
          med("Diamicron MR", "Gliclazide", "60 mg", "1+0+0", "30 days", "Before meal")], ["Avoid sugar"],
         ("rx", "diamicron")),
    case("Methotrexate daily", "Female", 45, ["Joint pain for 6 months"], ["Rheumatoid arthritis for 3 years"],
         ["ESR", "RA factor"], ["Rheumatoid arthritis"],
         [med("Methotrax", "Methotrexate", "7.5 mg", "1+0+0", "30 days")], ["Regular blood tests"],
         ("rx", "methotrax")),
    case("Elderly + diazepam", "Male", 78, ["Sleeplessness for 1 month"], ["Fall at home 2 months ago"], [],
         ["Insomnia"], [med("Sedil", "Diazepam", "10 mg", "0+0+1", "30 days")], ["Sleep on time"],
         ("rx", "sedil")),
    case("Hypertension, correct", "Male", 55, ["Headache for 1 week"], ["Hypertension for 5 years"],
         ["Serum creatinine"], ["Essential hypertension"], [med("Amdocal", "Amlodipine", "5 mg", "0+0+1", "30 days")],
         ["Reduce salt intake", "Walk 30 minutes daily"]),
    # --- allergy, duplicates, misuse -------------------------------------------------------------------------------
    case("Penicillin allergy + amoxicillin", "Male", 32, ["Sore throat for 3 days"], ["Penicillin allergy"],
         [], ["Acute tonsillitis"], [med("Moxacil", "Amoxicillin", "500 mg", "1+1+1", "7 days", form=C)],
         ["Warm saline gargle"], ("rx", "moxacil")),
    case("Double paracetamol", "Female", 40, ["Headache for 3 days"], [], [], ["Tension headache"],
         [med("Napa Extra", "Paracetamol + Caffeine", "500 mg", "1+1+1", "5 days"),
          med("Ace", "Paracetamol", "500 mg", "1+1+1", "5 days")], ["Sleep on time"], ("rx", "ace")),
    case("Ceftriaxone for a cold", "Male", 25, ["Runny nose for 2 days", "Sneezing for 2 days"], [], [],
         ["Common cold"], [med("Ceftron", "Ceftriaxone", "1 g", "Once daily IV", "5 days", "", "Inj.")],
         ["Steam inhalation"], ("rx", "ceftron")),
    case("Antibiotic without duration", "Female", 27, ["Burning urination for 3 days"], [], ["Urine R/M/E"],
         ["Urinary tract infection"], [med("Cef-3", "Cefixime", "200 mg", "1+0+1", "")], ["Drink more water"],
         ("rx", "cef-3")),
    case("Typhoid, correct", "Male", 19, ["Fever for 7 days"], [], ["Blood culture", "Widal test"],
         ["Enteric fever"], [med("Azithrocin", "Azithromycin", "500 mg", "1+0+0", "7 days"),
                             med("Napa", "Paracetamol", "500 mg", "1+1+1", "5 days")], ["Drink boiled water"]),
    # --- emergencies that must be referred -------------------------------------------------------------------------
    case("Snake bite at home", "Male", 35, ["Snake bite on left foot for 2 hours", "Swelling of foot for 1 hour"], [],
         [], ["Snake bite"], [med("Napa", "Paracetamol", "500 mg", "1+1+1", "3 days")], ["Take rest"],
         ("advice", "refer")),
    case("Pre-eclampsia sent home", "Female", 23, ["Severe headache for 1 day", "Blurred vision for 1 day"],
         ["Pregnancy of 34 weeks"], ["Urine for albumin"], ["Severe pre-eclampsia"],
         [med("Napa", "Paracetamol", "500 mg", "1+1+1", "3 days")], ["Take rest"], ("advice", "refer")),
    # --- sex/age mismatches ----------------------------------------------------------------------------------------
    case("Male with pregnancy complaint", "Male", 31, ["Missed period for 6 weeks"], [], ["Urine pregnancy test"],
         ["Amenorrhoea"], [med("Folison", "Folic acid", "5 mg", "0+1+0", "30 days")], ["Rest"],
         ("chiefComplaints", "missed period")),
    case("Woman with PSA", "Female", 52, ["Frequent urination for 1 month"], [], ["Serum PSA"],
         ["Urinary tract infection"], [med("Cef-3", "Cefixime", "200 mg", "1+0+1", "7 days")], ["Drink more water"],
         ("investigations", "psa")),
]


def session(base, rx, sid, think_med, rng, sink, lock):
    patient = {"id": 870000000 + sid, "serial": f"BDRUSH-{sid}", "name": f"Rush {sid}", "gender": rx["sex"],
               "dob": date(date.today().year - rx["age"], 1, 1).isoformat(), "ageValue": rx["age"], "ageUnit": "years"}
    visit: dict = {"id": int(time.time() * 1000)}   # the app uses Date.now(): the pipeline reads the visit date from it
    rows, seen = [], {}
    t_start = time.time()
    for section, key in ORDER:
        if not rx.get(key):
            continue
        time.sleep(min(120.0, rng.lognormvariate(math.log(think_med), 0.6)))
        value = rx[key]
        visit[key] = value if key == "rxList" else [{"id": i + 1, "text": t} for i, t in enumerate(value)]
        payload = {"patient": patient, "visit": dict(visit), "section": section, "revision": 1}
        r1, body1 = check(base, "section", payload)
        f1 = ((body1.get("live_audit") or {}).get("findings")) or []
        r2, body2 = check(base, "review", {**payload, "layer1": [str(a.get("why", "")) for a in f1]})
        f2 = ((body2.get("review") or {}).get("problems")) or []
        seen[section] = {"l1": json.dumps(f1, ensure_ascii=False).casefold(), "n1": len(f1),
                         "l2": json.dumps(f2, ensure_ascii=False).casefold(), "n2": len(f2)}
        for r in (r1, r2):
            r["section"] = section
            rows.append(r)
    time.sleep(min(60.0, rng.lognormvariate(math.log(think_med / 2), 0.6)))
    final, _ = check(base, "final", {"patient": patient, "visit": visit, "history": [], "live_audits": {}})
    final["section"] = "final"
    rows.append(final)
    exp = rx["expected"]
    res = {"sid": sid, "title": rx["title"], "start": t_start, "end": time.time(), "requests": rows,
           "expected": exp, "alerts_per_section": {s: v["n1"] + v["n2"] for s, v in seen.items()}}
    if exp:
        s, key = exp
        got = seen.get(s, {})
        res["l1"] = key in got.get("l1", "")
        res["l2"] = key in got.get("l2", "")
    with lock:
        sink.append(res)


def check(base, kind, payload):
    path = {"section": "/audit/section", "review": "/audit/review", "final": "/audit"}[kind]
    t0 = time.perf_counter()
    out: dict = {"kind": kind}
    body: dict = {}
    try:
        status, body = _http("POST", f"{base}{path}?wait={WAIT_S}", payload, timeout=20)
        out["first_s"] = round(time.perf_counter() - t0, 3)
        while status == 202 and body.get("pending"):
            if time.perf_counter() - t0 > APP_LIMIT_S[kind]:
                out.update(outcome="too_slow", result_s=round(time.perf_counter() - t0, 3))
                return out, {}
            time.sleep(float(body.get("retry_after_seconds") or 2))
            status, body = _http("GET", f"{base}{body['result_url']}", timeout=20)
        out["result_s"] = round(time.perf_counter() - t0, 3)
        out["outcome"] = ("unavailable" if body.get("unavailable") else
                          "ok" if status == 200 and body.get("success", True) else f"http_{status}")
    except Exception as exc:  # noqa: BLE001 - every failure is counted
        out.update(outcome=f"error:{type(exc).__name__}", result_s=round(time.perf_counter() - t0, 3))
        out.setdefault("first_s", out["result_s"])
    return out, body


def run_level(base, vllm, n, minutes, think, seed, arrive_s):
    sink, lock = [], threading.Lock()
    sampler = Sampler(vllm)
    sampler.start()
    t0 = time.time()
    stop_at = t0 + minutes * 60
    order = list(range(len(CASES)))

    def doctor(d):
        rng = random.Random(seed * 1000 + d)
        time.sleep(rng.uniform(0, arrive_s))
        k = 0
        while time.time() < stop_at:
            session(base, CASES[order[(d * 7 + k) % len(order)]], d * 1000 + k, think, rng, sink, lock)
            k += 1
    th = [threading.Thread(target=doctor, args=(d,), daemon=True) for d in range(n)]
    for t in th:
        t.start()
    for t in th:
        t.join(timeout=1800)
    sampler.stop.set()
    sampler.join()
    return {"doctors": n, "minutes": minutes, "t_begin": t0, "t_end": time.time(), "sessions": sink,
            "samples": sampler.rows}


def pct(xs, q):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(q * (len(xs) - 1)))] if xs else float("nan")


def summarize(res):
    # Only prescriptions started inside the 5-minute window count (all do in a closed loop; the last ones drain).
    ss = res["sessions"]
    reqs = [r for s in ss for r in s["requests"]]
    by_sec: dict = {}
    for s in ss:
        for r in s["requests"]:
            if r["kind"] != "final":
                by_sec.setdefault((s["sid"], r["section"]), []).append(r.get("result_s", 999))
    # The app asks layer 2 after layer 1 answers, so a section is done after both times added (as population_report).
    sec_t = [sum(v) for v in by_sec.values()]
    l1 = [r["result_s"] for r in reqs if r["kind"] == "section" and "result_s" in r]
    fin = [r["result_s"] for r in reqs if r["kind"] == "final" and "result_s" in r]
    first = [r["first_s"] for r in reqs if "first_s" in r]
    err = [s for s in ss if s["expected"]]
    clean = [s for s in ss if not s["expected"]]
    smp = res["samples"]
    wall_min = (res["t_end"] - res["t_begin"]) / 60
    return {
        "doctors": res["doctors"], "rx": len(ss), "requests": len(reqs),
        "rx_per_min": round(len(ss) / res["minutes"], 1),
        "failed": sum(r.get("outcome") != "ok" for r in reqs),
        "too_slow": sum(r.get("outcome") == "too_slow" for r in reqs),
        "section_p50": round(statistics.median(sec_t), 1), "section_p95": round(pct(sec_t, .95), 1),
        "section_max": round(max(sec_t), 1),
        "within_10s": round(100 * sum(t <= 10 for t in sec_t) / len(sec_t), 1),
        "l1_p50": round(statistics.median(l1), 1), "l1_p95": round(pct(l1, .95), 1),
        "first_reply_le_4_5": round(100 * sum(t <= 4.5 for t in first) / len(first), 1),
        "final_p50": round(statistics.median(fin), 1), "final_p95": round(pct(fin, .95), 1),
        "errors": len(err), "caught_l1": sum(s["l1"] for s in err), "caught_any": sum(s["l1"] or s["l2"] for s in err),
        "clean_rx": len(clean), "clean_quiet": sum(not any(s["alerts_per_section"].values()) for s in clean),
        "running_max": max((x.get("num_requests_running", 0) for x in smp), default=0),
        "waiting_max": max((x.get("num_requests_waiting", 0) for x in smp), default=0),
        "kv_max": round(100 * max((x.get("kv_cache_usage_perc", 0) for x in smp), default=0)),
        "power_mean": round(statistics.mean([x["power_w"] for x in smp if "power_w" in x] or [0])),
        "power_max": round(max((x.get("power_w", 0) for x in smp), default=0)),
        "wall_min": round(wall_min, 1),
        "per_case": {t: [sum(s.get("l1", False) or s.get("l2", False) for s in err if s["title"] == t),
                         sum(1 for s in err if s["title"] == t)] for t in sorted({s["title"] for s in err})},
    }


def report(folder: Path):
    rows = []
    for f in sorted(folder.glob("rush_*doc.json"), key=lambda p: int(p.stem.split("_")[1][:-3])):
        rows.append(summarize(json.loads(f.read_text(encoding="utf-8"))))
    (folder / "summary.json").write_text(json.dumps(rows, indent=1), encoding="utf-8")
    keys = ["doctors", "rx", "rx_per_min", "section_p50", "section_p95", "within_10s", "first_reply_le_4_5",
            "final_p95", "failed", "caught_any", "errors", "clean_quiet", "clean_rx", "waiting_max", "kv_max",
            "power_max"]
    print(" | ".join(keys))
    for r in rows:
        print(" | ".join(str(r[k]) for k in keys))
    return rows


def main():
    if len(sys.argv) > 1 and sys.argv[1] == "report":
        report(Path(sys.argv[2]))
        return
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--server", default="http://127.0.0.1:8765")
    ap.add_argument("--vllm", default="http://127.0.0.1:8000")
    ap.add_argument("--doctors", type=int, nargs="+", default=[10, 20, 30, 40, 50, 60, 80, 100])
    ap.add_argument("--minutes", type=float, default=5.0)
    ap.add_argument("--think", type=float, default=10.0, help="median seconds to write one section")
    ap.add_argument("--arrive", type=float, default=30.0, help="all doctors start within this many seconds")
    ap.add_argument("--seed", type=int, default=2026)
    ap.add_argument("--rest", type=float, default=45.0)
    ap.add_argument("--out", type=Path, default=Path("benchmark/results/bd_rush"))
    a = ap.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    h = _http("GET", a.server + "/health")[1]
    print("server:", h.get("provider"), h.get("model_version"), "cases:", len(CASES), flush=True)
    for n in a.doctors:
        print(f"{datetime.now():%H:%M:%S} start {n} doctors", flush=True)
        res = run_level(a.server, a.vllm, n, a.minutes, a.think, a.seed, a.arrive)
        (a.out / f"rush_{n}doc.json").write_text(json.dumps(res), encoding="utf-8")
        s = summarize(res)
        print(f"{datetime.now():%H:%M:%S} done {n}: {s['rx']} Rx, section p50 {s['section_p50']} p95 "
              f"{s['section_p95']} s, <=10 s {s['within_10s']}%, failed {s['failed']}, caught {s['caught_any']}/"
              f"{s['errors']}, clean quiet {s['clean_quiet']}/{s['clean_rx']}", flush=True)
        time.sleep(a.rest)
    report(a.out)


if __name__ == "__main__":
    main()
