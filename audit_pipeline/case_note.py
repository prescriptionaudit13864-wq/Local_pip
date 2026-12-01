"""The patient note every one-call section check reads first (cc_scenario.py, hx_scenario.py).

Written by code from what the doctor entered, rebuilt on every check so it follows the doctor's edits:
- age and sex;
- screening values with a label from age-aware reference ranges ("high temperature (101 F)"); a value no patient can
  have (999 F) is written "not a possible value, probably a typing error", never "high";
- examination findings as a doctor writes them ("no jaundice", "moderate anemia", "lung abnormal (wheeze)"); an item
  the doctor did not fill in is not in the note at all (the app drops rows with no value);
- results, antenatal notes and the sections written so far.
The model never writes or labels numbers.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Any

_ALIASES = {
    "temp": "temperature",
    "body temperature": "temperature",
    "pulse": "heart rate",
    "pulse rate": "heart rate",
    "hr": "heart rate",
    "sp02": "spo2",
    "spo₂": "spo2",
    "oxygen saturation": "spo2",
    "o2 saturation": "spo2",
    "bp": "blood pressure",
    "rr": "respiratory rate",
    "respiration rate": "respiratory rate",
    "rbs": "blood sugar",
    "random blood sugar": "blood sugar",
    "fbs": "fasting blood sugar",
    "haemoglobin": "hb",
    "hemoglobin": "hb",
}
_NAMES = {"spo2": "SpO2", "bmi": "BMI", "hb": "Hb"}


def _age_years(row: Mapping[str, Any]) -> float | None:
    text = str(row.get("Age", "") or "").strip().casefold()
    m = re.match(r"(\d+(?:\.\d+)?)\s*(y|yr|year|years)?\b", text)
    if not m:
        return None
    value = float(m[1])
    if re.search(r"month|mo\b", text):
        return value / 12
    if re.search(r"day|week", text):
        return 0.0
    return value


_IMPOSSIBLE = "not a possible value, probably a typing error"


def _band(value: float, low: float, high: float) -> str:
    return "low" if value < low else "high" if value > high else "normal"


def _heart_rate_range(age: float | None) -> tuple[float, float]:
    # Paediatric resting ranges (approximate, as used in clinic triage): infants run faster than adults.
    if age is None or age >= 13:
        return 60, 100
    if age < 1:
        return 100, 160
    if age < 3:
        return 90, 150
    if age < 6:
        return 80, 140
    return 70, 120


def _respiratory_range(age: float | None) -> tuple[float, float]:
    if age is None or age >= 13:
        return 12, 20
    if age < 1:
        return 30, 60
    if age < 6:
        return 24, 40
    return 18, 30


def _label(term: str, value: str, age: float | None, sex: str) -> str | None:
    """'high' / 'low' / 'normal' (or a stronger word) for a known measurement, None when it cannot be judged."""
    name = _ALIASES.get(term.strip().casefold(), term.strip().casefold())
    text = value.strip().casefold().replace("°", " ")
    if name == "blood pressure":
        m = re.search(r"(\d{2,4})\s*/\s*(\d{2,4})", text)
        if not m:
            return None
        sys_, dia = int(m[1]), int(m[2])
        if sys_ > 300 or dia > 200 or sys_ <= dia:
            return _IMPOSSIBLE
        if age is None or age < 18:
            return None
        if sys_ >= 180 or dia >= 120:
            return "very high"
        if sys_ >= 140 or dia >= 90:
            return "high"
        return "low" if sys_ < 90 else "normal"
    m = re.search(r"(\d+(?:\.\d+)?)", text)
    if not m:
        return None
    number = float(m[1])
    # A value no living patient can have is a typing error (999 F for 99.9 F), never "high".
    if name == "temperature":
        fahrenheit = number if number > 45 else number * 9 / 5 + 32
        if not 86 <= fahrenheit <= 113:
            return _IMPOSSIBLE
        if fahrenheit >= 100.4:
            return "high"
        if fahrenheit >= 99.5:
            return "slightly raised"
        return "low" if fahrenheit < 95 else "normal"
    if name == "heart rate":
        return _IMPOSSIBLE if not 20 <= number <= 300 else _band(number, *_heart_rate_range(age))
    if name == "respiratory rate":
        return _IMPOSSIBLE if not 4 <= number <= 120 else _band(number, *_respiratory_range(age))
    if name == "spo2":
        if not 40 <= number <= 100:
            return _IMPOSSIBLE
        return "very low" if number < 90 else "low" if number < 95 else "normal"
    if name == "bmi":
        if age is None or age < 18:
            return None  # children need BMI-for-age charts
        # WHO cut-offs for Asian populations (Bangladesh): overweight from 23, obese from 27.5.
        if number < 18.5:
            return "low"
        return "normal" if number < 23 else "overweight" if number < 27.5 else "obese"
    if name in {"blood sugar", "fasting blood sugar"}:
        mmol = number if number < 35 else number / 18
        high = 7.0 if name == "fasting blood sugar" else 11.1
        return "high" if mmol >= high else "low" if mmol < 3.9 else "normal"
    if name == "hb" and number < 25:
        low = 11 if (age is not None and age < 12) else 12 if sex == "female" else 13
        return "low" if number < low else "normal"
    return None


def _readings(text: str, age: float | None, sex: str) -> list[tuple[str, str | None, str]]:
    """'Temperature: 101 F, Pulse Rate: 70' -> [('temperature', 'high', 'high temperature (101 F)'), ...]."""
    out = []
    for part in re.split(r",\s*(?=[^,:]+:)", text):
        if ":" not in part:
            if part.strip():
                out.append(("", None, part.strip()))
            continue
        term, value = (s.strip() for s in part.split(":", 1))
        if not term or not value:
            continue
        name = _ALIASES.get(term.casefold(), term.casefold())
        shown = _NAMES.get(name, name if name in _ALIASES.values() else term)
        label = _label(term, value, age, sex)
        if label == _IMPOSSIBLE:
            out.append((name, label, f"{shown} ({value}; {label})"))
        else:
            out.append((name, label, f"{label} {shown} ({value})" if label else f"{shown} ({value})"))
    return out


def _measurements(text: str, age: float | None, sex: str) -> list[str]:
    return [shown for _name, _label_, shown in _readings(text, age, sex)]


# Readings a complaint should explain when they are clearly abnormal (BMI, sugar and Hb are not complaint matters).
_FINDING_LABELS = {
    "temperature": {"high"},
    "spo2": {"low", "very low"},
    "blood pressure": {"very high", "low"},
    "heart rate": {"high", "low"},
    "respiratory rate": {"high", "low"},
}


def abnormal_findings(row: Mapping[str, Any]) -> list[str]:
    """The clearly abnormal screening readings, worded as in the note ('high temperature (102 F)')."""
    age = _age_years(row)
    sex = {"M": "male", "F": "female"}.get(str(row.get("Gender", "")), "")
    return [shown for name, label, shown in _readings(str(row.get("Health_Screening", "") or ""), age, sex)
            if label in _FINDING_LABELS.get(name, ())]


def impossible_readings(row: Mapping[str, Any]) -> list[str]:
    """Screening values no living patient can have ('Temperature 999 F'): asked to the model as possible typing errors."""
    age = _age_years(row)
    sex = {"M": "male", "F": "female"}.get(str(row.get("Gender", "")), "")
    out = []
    for part in re.split(r",\s*(?=[^,:]+:)", str(row.get("Health_Screening", "") or "")):
        term, _, value = (s.strip() for s in part.partition(":"))
        if term and value and _label(term, value, age, sex) == _IMPOSSIBLE:
            out.append(f"{term} {value}")
    return out


def _join(items: list[str]) -> str:
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


def _exam_text(value: str) -> str:
    """'Anemia (Absent), Jaundice (Present), Lung (Abnormal: wheeze)' -> 'no anemia, jaundice present, lung
    abnormal (wheeze)': the examination read as a doctor writes it."""
    out = []
    for part in re.split(r",\s*(?![^()]*\))", value):
        m = re.fullmatch(r"\s*([^()]+?)\s*\((.*)\)\s*", part)
        if not m:
            if part.strip():
                out.append(part.strip())
            continue
        name, finding = m[1].strip().casefold(), m[2].strip()
        lowered = finding.casefold()
        # A graded finding is written as words: anemia "++ Moderate" (the app's + buttons) -> "moderate anemia".
        grade = re.fullmatch(r"(\+{1,3})?\s*(mild|moderate|severe)?\s*(pallor)?", lowered)
        if grade and (grade[1] or grade[2]):
            word = grade[2] or {1: "mild", 2: "moderate", 3: "severe"}[len(grade[1])]
            out.append(f"{word} {name}")
            continue
        if lowered in {"absent", "no", "nil", "negative", "-ve"}:
            out.append(f"no {name}")
        elif lowered in {"present", "yes", "positive", "+ve"}:
            out.append(f"{name} present")
        elif lowered in {"nad", "normal"}:
            out.append(f"{name} normal")
        elif lowered.startswith("abnormal"):
            detail = finding.split(":", 1)[1].strip() if ":" in finding else ""
            out.append(f"{name} abnormal ({detail})" if detail else f"{name} abnormal")
        else:
            out.append(f"{name} {finding}")
    return ", ".join(out)


def patient_note(row: Mapping[str, Any], *, include_cc: bool = True, exclude: tuple[str, ...] = ()) -> str:
    """A short case note from the record so far, rebuilt on every check (it follows the doctor's edits). `exclude`
    leaves out the fields the check lists separately as the entries to judge (Past_History for the history check)."""
    age = _age_years(row)
    sex = {"M": "male", "F": "female"}.get(str(row.get("Gender", "")), "")
    age_text = str(row.get("Age", "") or "").strip()
    if age is not None and re.fullmatch(r"\d+(\.\d+)?", age_text):
        age_text = f"{age_text}-year-old"
    opening = " ".join(p for p in ("A", age_text, sex or "patient") if p)
    sentences = [opening.replace("A 8", "An 8").replace("A 11", "An 11").replace("A 18", "An 18") + "."]
    if include_cc and str(row.get("Chief_Complaint", "") or "").strip():
        complaints = "; ".join(s.strip() for s in str(row["Chief_Complaint"]).split("\n") if s.strip())
        sentences.append(f"Complaints: {complaints}.")
    screening = _measurements(str(row.get("Health_Screening", "") or ""), age, sex)
    if screening:
        text = _join(screening)
        sentences.append(text[0].upper() + text[1:] + ".")
    for field, lead in (
        ("On_Examination", "On examination"),
        ("Systemic_Examination", "Systemic examination"),
        ("Investigation_Results", "Results"),
        ("ANC_Notes", "Antenatal notes"),
        ("Past_History", "Past history"),
        ("Investigation", "Tests ordered"),
        ("Diagnosis", "Diagnosis"),
        ("Medication", "Medicines"),
        ("Advice", "Advice"),
    ):
        value = str(row.get(field, "") or "").strip().replace("\n", "; ")
        if not value or field in exclude:
            continue
        if field == "Investigation_Results":
            value = _join(_measurements(value, age, sex)) or value
        elif field in {"On_Examination", "Systemic_Examination"}:
            value = _exam_text(value) or value
        sentences.append(f"{lead}: {value}.")
    return " ".join(sentences)


def prior_visits(patient: Mapping[str, Any], history: list[Mapping[str, Any]], before: Any, days: int = 90) -> str:
    """Earlier visits of this patient within `days` before `before`, newest first, one line each: complaints,
    diagnosis, tests ordered and their results ("" when none). Only what was written at those visits."""
    from .app_adapter import _to_datetime, visit_to_row

    lines: list[tuple[Any, str]] = []
    seen: set[str] = set()
    for visit in history:
        when = _to_datetime(visit.get("id")) or _to_datetime(visit.get("_savedAt")) or _to_datetime(visit.get("dateISO"))
        key = str(visit.get("id") or when)
        if not when or not before or when >= before or (before - when).days > days or key in seen:
            continue
        seen.add(key)
        row = visit_to_row(patient, visit, when)
        parts = [f"{when:%d %b %Y} ({(before - when).days} days ago)"]
        for field, lead in (("Chief_Complaint", "complaints"), ("Diagnosis", "diagnosis"),
                            ("Investigation", "tests ordered"), ("Investigation_Results", "results")):
            value = str(row.get(field, "") or "").strip().replace("\n", "; ")
            if value:
                parts.append(f"{lead}: {value}")
        lines.append((when, "- " + "; ".join(parts) + "."))
    return "\n".join(text for _when, text in sorted(lines, reverse=True))
