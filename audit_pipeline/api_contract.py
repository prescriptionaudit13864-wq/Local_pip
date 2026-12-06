"""API contract v1 (plan T03.1; spec in docs/api/openapi_v1.yaml).

Every check answer carries `alerts`: one list in one shape, whichever layer raised them, so a client (the PrescribeX
app, CMED's system) reads alerts without knowing the pipeline's internal fields. The internal fields (`findings`,
`problems`, `errors_by_section`) stay in the answer as before, so the app keeps working unchanged.

An alert:
  id             stable for the same problem on the same entry (a client can tell "same alert again" from "new alert")
  type           layer 1: the rule id (e.g. Rx.freq.missing); layer 2: the reviewer's type label (e.g. interaction)
  severity       critical | review | documentation
  message        short title shown to the doctor
  reason         why it is a problem, in the model's words
  evidence       the entry or text the alert is about
  suggestion     what to change (may be empty)
  section        the prescription section
  layer          fast_check (fine-tuned model) | clinical_review (base model)
  model_version  the model release from docs/model_register.md (PRESCRIBEX_MODEL_VERSION)

Nothing here raises an alert: it only reshapes what the model decided.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
from collections.abc import Mapping
from pathlib import Path
from typing import Any

API_VERSION = "1"
DEFAULT_MODEL_VERSION = "model-v5.0"

# Layer-1 concern levels -> the contract's three severities (the reviewer already uses these three).
_SEVERITY = {"critical": "critical", "major": "critical", "moderate": "review", "minor": "documentation"}


def model_version() -> str:
    return (os.getenv("PRESCRIBEX_MODEL_VERSION") or DEFAULT_MODEL_VERSION).strip()


def _id(*parts: Any) -> str:
    key = "|".join(re.sub(r"\s+", " ", str(p or "")).strip().casefold() for p in parts)
    return hashlib.sha1(key.encode("utf-8")).hexdigest()[:12]


# Plain titles per rule id: the same list as AUDIT_FINDING_LABELS in prescribex-app/src/App.jsx (checked by
# benchmark/api_contract_check.py).
_TITLES: dict[str, str] = json.loads(
    (Path(__file__).parent / "configs" / "alert_titles.json").read_text(encoding="utf-8")
)


def _title(rule_name: Any, rule_id: Any) -> str:
    if str(rule_id or "") in _TITLES:
        return _TITLES[str(rule_id)]
    raw = re.sub(r"_candidate$", "", str(rule_name or rule_id or "Clinical issue"), flags=re.I)
    raw = re.sub(r"\s+", " ", re.sub(r"[._-]+", " ", raw)).strip()
    return raw[:1].upper() + raw[1:] if raw else "Clinical issue"


def alert_from_finding(finding: Mapping[str, Any], section: str = "") -> dict[str, Any]:
    """A layer-1 (fast check) finding as a v1 alert."""
    sec = str(finding.get("section") or section or "")
    rule = str(finding.get("rule_id") or finding.get("rule_name") or "other")
    evidence = str(finding.get("evidence") or "")
    return {
        "id": _id("fast_check", sec, rule, evidence),
        "type": rule,
        "severity": _SEVERITY.get(str(finding.get("concern_level") or "").casefold(), "review"),
        "message": _title(finding.get("rule_name"), finding.get("rule_id")),
        "reason": str(finding.get("why") or ""),
        "evidence": evidence,
        "suggestion": str(finding.get("correction") or ""),
        "section": sec,
        "layer": "fast_check",
        "model_version": model_version(),
    }


def alert_from_problem(problem: Mapping[str, Any], section: str = "") -> dict[str, Any]:
    """A layer-2 (clinical reviewer) problem as a v1 alert."""
    kind = str(problem.get("type") or "other")
    entry = str(problem.get("entry") or "")
    text = str(problem.get("problem") or "")
    severity = str(problem.get("severity") or "review").casefold()
    return {
        "id": _id("clinical_review", section, kind, entry),
        "type": kind,
        "severity": severity if severity in {"critical", "review", "documentation"} else "review",
        "message": text.split(". ")[0][:120] if text else "Clinical issue",
        "reason": text,
        "evidence": entry,
        "suggestion": "",
        "section": section,
        "layer": "clinical_review",
        "model_version": model_version(),
    }


def add_alerts(path: str, result: Any) -> Any:
    """Adds `api_version` and `alerts` to a check answer (section check, clinical review or final check)."""
    if not isinstance(result, dict):
        return result
    result.setdefault("api_version", API_VERSION)
    if isinstance(result.get("live_audit"), Mapping):  # section check
        live = result["live_audit"]
        section = str(live.get("section") or "")
        result["alerts"] = [alert_from_finding(f, section) for f in live.get("findings") or [] if isinstance(f, Mapping)]
    elif isinstance(result.get("review"), Mapping):  # clinical review
        section = str(result.get("section") or "")
        result["alerts"] = [
            alert_from_problem(p, section) for p in result["review"].get("problems") or [] if isinstance(p, Mapping)
        ]
    elif isinstance(result.get("report"), Mapping):  # final check
        grouped = result["report"].get("errors_by_section") or {}
        result["alerts"] = [
            alert_from_finding(f, str(sec))
            for sec, items in (grouped.items() if isinstance(grouped, Mapping) else [])
            for f in items or []
            if isinstance(f, Mapping)
        ]
    return result


__all__ = ["API_VERSION", "add_alerts", "alert_from_finding", "alert_from_problem", "model_version"]
