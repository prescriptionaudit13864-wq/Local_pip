"""Which diagnoses need a test result before they can be written as certain, by the knowledge base's guideline facts.

The clinic's decision (Dr. Israt, Dec 2026): a diagnosis written as certain without the test its guideline requires is
flagged, also when the test is ordered but its result is not entered yet, but only for diseases she has approved. This
builds the candidate list for her review: for each ICD-11 condition with diagnostic facts, the local model reads the
facts (Bangladesh guidelines first) and answers whether they make the diagnosis depend on a test, which test, and
which facts say so. Only guideline text goes to the model, no patient data.

    python -m audit_pipeline.dx_test_needed build      # needs vLLM; writes data/rag/dx_test_needed_candidates.json
"""

from __future__ import annotations

import json
import os
import sys
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.request import Request, urlopen

from . import dx_knowledge as k

OUT = Path(__file__).parent / "data" / "rag" / "dx_test_needed_candidates.json"
APPROVED = Path(__file__).parent / "data" / "rag" / "dx_test_needed_approved.json"
TYPES = {"diagnostic_criteria", "clinical_diagnosis", "diagnostic_test", "evidence_based_diagnosis", "symptom_criteria",
         "classification", "diagnostic_algorithm", "recommended_investigation", "screening_criteria"}

PROMPT = """CONDITION: {title} (ICD-11 {code})
FACTS from guidelines and textbooks about diagnosing it:
{facts}

Question for a clinic in Bangladesh: can a doctor write this diagnosis as certain from symptoms and examination
alone, or do these facts make it depend on a test result?
First write the facts, then decide:
"defined_by_test": the facts' words that tie the diagnosis to a test result (a threshold that defines it, "confirmed
by", "requires", a positive test), quoted short, or "" when none do.
"test_needed": "yes" only when those words say the diagnosis needs that result; "no" when the facts allow it on
symptoms and examination, when a test only helps, rules out other causes or grades severity, or when no fact says.
"tests": the test or tests that confirm it (short names, as a clinic orders them), [] when "no".
"facts_used": the fact numbers that say so, [] when "no".
Answer with JSON only:
{{"defined_by_test": "", "test_needed": "yes|no", "tests": [], "facts_used": [], "end": true}}"""


def _vllm(prompt: str) -> str:
    base = os.environ.get("VLLM_BASE_URL", "http://127.0.0.1:8000/v1").rstrip("/")
    model = os.environ.get("HF_MODEL") or json.load(urlopen(base + "/models"))["data"][0]["id"]
    body = {"model": model, "messages": [{"role": "user", "content": prompt}], "temperature": 0, "max_tokens": 400}
    req = Request(base + "/chat/completions", json.dumps(body).encode(), {"Content-Type": "application/json"})
    return json.load(urlopen(req, timeout=300))["choices"][0]["message"]["content"]


def _json(text: str) -> dict | None:
    start, end = text.find("{"), text.rfind("}")
    try:
        return json.loads(text[start:end + 1]) if start >= 0 else None
    except ValueError:
        return None


def _groups() -> dict[str, list[dict]]:
    groups: dict[str, list[dict]] = defaultdict(list)
    for line in k.FACTS_FILE.read_text(encoding="utf-8").splitlines():
        r = json.loads(line)
        code = r.get("condition_code") or r.get("condition_group")
        if code and r["fact_type"] in TYPES:
            groups[code].append(r)
    for facts in groups.values():
        facts.sort(key=lambda r: (r["rank"], k._TYPE_ORDER.get(r["fact_type"], 99)))
    return groups


def _title(code: str, facts: list[dict]) -> str:
    if not code.startswith("http"):
        from .dx_scenario import icd_title

        found = icd_title(code)
        if found:
            return found
    return str(facts[0].get("condition") or code)


def judge(code: str, facts: list[dict]) -> dict:
    shown = facts[:12]
    text = "\n".join(f"[{i}] ({'Bangladesh guideline' if r['rank'] == 0 else 'textbook or WHO'}) {r['fact_text']}"
                     for i, r in enumerate(shown, 1))
    title = _title(code, facts)
    answer = None
    for _ in range(2):
        answer = _json(_vllm(PROMPT.format(title=title, code=code, facts=text)))
        if answer and str(answer.get("test_needed", "")).strip().lower() in {"yes", "no"}:
            break
    answer = answer or {}
    used = []
    for n in answer.get("facts_used") or []:
        try:
            used.append(shown[int(str(n).strip("[] ")) - 1])
        except (ValueError, IndexError):
            pass
    return {
        "code": code, "title": title,
        "test_needed": str(answer.get("test_needed", "")).strip().lower() == "yes",
        "tests": [str(t) for t in answer.get("tests") or []],
        "why": str(answer.get("defined_by_test") or ""),
        "facts": [{"source": r["source_id"], "bangladesh": r["rank"] == 0, "text": r["fact_text"]} for r in used],
        "bangladesh_source": any(r["rank"] == 0 for r in facts),
        "fact_count": len(facts),
    }


def build() -> None:
    groups = _groups()
    done = 0
    results = []
    with ThreadPoolExecutor(8) as pool:
        for r in pool.map(lambda item: judge(*item), groups.items()):
            results.append(r)
            done += 1
            if done % 100 == 0:
                print(f"  {done}/{len(groups)} conditions", flush=True)
    needed = [r for r in results if r["test_needed"] and r["tests"] and r["facts"]]
    needed.sort(key=lambda r: (not r["bangladesh_source"], -r["fact_count"], r["title"]))
    OUT.write_text(json.dumps(needed, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"wrote {OUT.name}: {len(needed)} of {len(results)} conditions need a test by their facts")


def approved_codes() -> set[str]:
    """ICD-11 codes (or group uris) the clinic approved; empty until the review is done."""
    if not APPROVED.exists():
        return set()
    return {str(r["code"]) for r in json.loads(APPROVED.read_text(encoding="utf-8")) if r.get("approved")}


if __name__ == "__main__":
    if sys.argv[1:] == ["build"]:
        from .app_server import load_env

        load_env()
        build()
    else:
        print(__doc__)
