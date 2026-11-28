"""Charts and cost model for the T02.3 scalability report (docs/scalability/).

    python docs/scalability/cost_model.py

Reads measured.json (from benchmark/results) and writes cost.json; build_charts.js draws the charts from it. Cost inputs marked ASSUMPTION are
estimates to be replaced with the project's real figures; change them here and rerun.
"""

from __future__ import annotations

import json
from pathlib import Path

HERE = Path(__file__).parent
M = json.loads((HERE / "measured.json").read_text(encoding="utf-8"))


# ---------------------------------------------------------------- cost model
COST = {
    "tariff_tk_per_kwh": 12.0,          # ASSUMPTION: Bangladesh commercial low-voltage tariff, about 11-14 Tk/kWh
    "rest_of_pc_w": 120.0,              # ASSUMPTION: CPU, RAM, disks, fans and PSU loss (not measured at the wall)
    "gpu_idle_w": 30.0,                 # measured: 22-30 W with vLLM loaded and no requests
    "hours_on_per_day": 10.0,           # ASSUMPTION: clinic day plus margin
    "working_days_per_year": 312,       # ASSUMPTION: 6 days a week
    "pc_cost_tk": 600_000,              # ASSUMPTION: RTX 5090 workstation; replace with the real purchase price
    "pc_life_years": 3,                 # ASSUMPTION
    "internet_tk_per_month": 1_500,     # ASSUMPTION: broadband for the Cloudflare link
    "rx_per_doctor_per_day": 30,        # ASSUMPTION: pilot outpatient load
    # measured (tuned FP8, final code): GPU energy per prescription for section checks incl. re-checks, plus the
    # final check (30 at once: 241 W x 39.4 s / 30)
    "gpu_wh_per_rx": round(M["final30"]["wh_per_rx"] + 241.1 * 39.4 / 3600 / 30, 3),
}


def cost_per_rx(doctors: int, c: dict = COST) -> dict:
    rx = doctors * c["rx_per_doctor_per_day"]
    base_kwh = (c["gpu_idle_w"] + c["rest_of_pc_w"]) * c["hours_on_per_day"] / 1000
    compute_kwh = rx * c["gpu_wh_per_rx"] / 1000
    elec = (base_kwh + compute_kwh) * c["tariff_tk_per_kwh"]
    hw = c["pc_cost_tk"] / (c["pc_life_years"] * c["working_days_per_year"])
    net = c["internet_tk_per_month"] * 12 / c["working_days_per_year"]
    total = elec + hw + net
    return {"doctors": doctors, "rx_per_day": rx, "electricity_tk_day": round(elec, 1), "hardware_tk_day": round(hw, 1),
            "internet_tk_day": round(net, 1), "total_tk_day": round(total, 1), "tk_per_rx": round(total / rx, 2),
            "electricity_tk_per_rx": round(elec / rx, 3)}


SCEN = [cost_per_rx(d) for d in (10, 25, 50, 75)]
fixed_day = SCEN[0]["hardware_tk_day"] + SCEN[0]["internet_tk_day"] + (
    (COST["gpu_idle_w"] + COST["rest_of_pc_w"]) * COST["hours_on_per_day"] / 1000 * COST["tariff_tk_per_kwh"])
breakeven_rx = fixed_day / (10 - COST["gpu_wh_per_rx"] / 1000 * COST["tariff_tk_per_kwh"])
worst = dict(COST, pc_cost_tk=1_000_000, pc_life_years=2, tariff_tk_per_kwh=15.0, rx_per_doctor_per_day=20)
WORST = [cost_per_rx(d, worst) for d in (10, 25, 50)]

# Capacity: section-check equivalents one prescription needs, and what one doctor asks for per minute.
final_check_equiv = 3.0      # one final check re-runs the fast check on every section: about 3 section checks of work
per_rx_checks = M["final30"]["checks_per_rx"] + final_check_equiv
capacity_per_min = M["final30"]["per_min"]
CAP = []
for label, minutes in (("Busy OPD (1 prescription / 4 min)", 4), ("Normal OPD (1 prescription / 6 min)", 6)):
    demand = per_rx_checks / minutes
    CAP.append({"label": label, "checks_per_doctor_min": round(demand, 2), "doctors_at_4s": int(capacity_per_min / demand),
                "doctors_at_70pct": int(capacity_per_min * 0.7 / demand)})

(HERE / "cost.json").write_text(json.dumps({"assumptions": COST, "scenarios": SCEN, "worst_case": WORST,
                                            "breakeven_rx_per_day": round(breakeven_rx), "capacity": CAP,
                                            "per_rx_checks": round(per_rx_checks, 2)}, indent=1), encoding="utf-8")


print(json.dumps({"scenarios": SCEN, "worst": WORST, "breakeven": round(breakeven_rx), "capacity": CAP,
                  "gpu_wh_per_rx": COST["gpu_wh_per_rx"], "per_rx_checks": round(per_rx_checks, 2)}, indent=1))
