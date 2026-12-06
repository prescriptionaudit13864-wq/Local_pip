"""Local HTTP bridge between the PrescribeX front end and the audit pipeline.

Run from the folder that contains ``audit_pipeline/``::

    python -m audit_pipeline.app_server serve                      # HTTP API on http://127.0.0.1:8765
    python -m audit_pipeline.app_server audit path/to/file.json    # audit one saved JSON (file or visit folder)

The model provider is configured in ``.env`` (``AUDIT_PROVIDER=local`` runs the model in this process; see
docs/PrescribeX_Technical_Documentation.md). With the local provider nothing leaves this machine.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import secrets
import sqlite3
import sys
import tempfile
import threading
import time
from collections.abc import Mapping
from contextlib import nullcontext
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from time import perf_counter
from typing import Any
from urllib.parse import parse_qs, urlparse

from dotenv import load_dotenv

from .api_contract import API_VERSION, add_alerts, model_version
from .app_adapter import (
    PayloadError,
    build_history_db,
    history_from_disk,
    normalize_payload,
    visit_to_row,
)
from .icd11_terminology import ICD11Terminology
from .incremental_audit import (
    audit_domains_for,
    compare_live_with_final,
    scope_live_record,
    summarize_live_report,
)
from .monitoring import METRICS
from .investigation_catalog import investigation_categories, load_catalog, search_investigations
from .orchestrator import AuditOptions, PrescriptionAuditOrchestrator
from .provider import create_provider

DEFAULT_PORT = 8765
_PACKAGE = Path(__file__).resolve().parent


log = logging.getLogger(__name__)


def load_env() -> None:
    for path in (_PACKAGE / ".env", _PACKAGE.parent / ".env"):
        if path.is_file():
            load_dotenv(path, override=False)


# Sections checked in one model call as a case, and the .env switch that turns each back to the two-layer check.
_CASE_SWITCH = {
    "chiefComplaints": "CC_CHECK", "pastHistory": "HX_CHECK", "investigations": "INV_CHECK", "diagnosis": "DX_CHECK",
}


def _as_case(section: str) -> bool:
    switch = _CASE_SWITCH.get(section)
    return bool(switch) and os.getenv(switch, "case").strip().casefold() not in {"model", "old", "0", "off"}


class AuditService:
    """Holds the (expensive) orchestrator and provider; audits one visit per call."""

    def __init__(
        self,
        provider_name: str | None = None,
        data_dir: str | None = None,
        provider: Any = None,
        icd11: ICD11Terminology | None = None,
    ) -> None:
        self.provider_name = provider_name
        self.data_dir = data_dir or os.getenv("PRESCRIPTION_DATA_DIR") or ""
        self._provider = provider
        self._orchestrator: PrescriptionAuditOrchestrator | None = None
        self._lock = threading.Lock()
        # Keep live checks responsive when the doctor advances before the prior
        # section has returned, while bounding concurrent provider requests.
        # AUDIT_CONCURRENCY sets the bound; default 2 for the in-process model (one GPU lock), 16 for vLLM, which
        # batches requests from many doctors on the GPU.
        default_slots = 16 if os.getenv("AUDIT_PROVIDER", "").strip().lower() == "vllm" else 2
        self._audit_slots = threading.BoundedSemaphore(max(1, int(os.getenv("AUDIT_CONCURRENCY") or default_slots)))
        self.inflight = 0          # checks in progress or waiting for a slot (counted in _answer)
        self.shed_reviews = 0      # second-layer reviews skipped because of overload (AUDIT_SHED_REVIEW_ABOVE)
        self.inflight_lock = threading.Lock()
        self.icd11 = icd11 or ICD11Terminology()

    def search_icd11(self, query: str, limit: int = 12) -> dict[str, Any]:
        """Search the pinned local ICD-11 MMS terminology without patient data."""
        return {
            "success": True,
            "query": query,
            "results": self.icd11.search(query, limit),
            "terminology": self.icd11.status(),
        }

    def search_investigations(
        self,
        query: str,
        limit: int = 12,
        category: str | None = None,
    ) -> dict[str, Any]:
        """Search the pinned local Bangladesh investigation catalogue."""
        return {
            "success": True,
            "query": query,
            "results": search_investigations(query, limit, category=category),
            "categories": investigation_categories(),
            "catalogue_count": len(load_catalog()),
            "scope": "identity_and_local_availability_only",
        }

    def _ready(self) -> PrescriptionAuditOrchestrator:
        if self._orchestrator is None:
            if self._provider is None:
                self._provider = create_provider(self.provider_name)
            # The complete final audit uses the configured deployment in both
            # bounded model roles. Live section audits override the LLM1 router
            # and use deterministic retrieval seeds to reduce latency, while
            # retaining LLM2 for evidence-bounded candidate adjudication.
            self._orchestrator = PrescriptionAuditOrchestrator(
                AuditOptions(llm_rag_router=True),
                provider=self._provider,
            )
        return self._orchestrator

    def status(self) -> dict[str, Any]:
        try:
            self._ready()
            model = getattr(self._provider, "model", None) or getattr(self._provider, "deployment", None)
            return {
                "ok": True,
                "provider": type(self._provider).__name__,
                "model": model,
                "model_version": model_version(),
                "api_version": API_VERSION,
                "history_dir": self.data_dir or None,
                "checks_in_progress": self.inflight,
                "reviews_skipped_busy": self.shed_reviews,
                "replicas": getattr(self._provider, "replicas", None),
            }
        except Exception as exc:  # noqa: BLE001 - surfaced to the UI as a setup hint
            return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}

    def audit(self, payload: Mapping[str, Any] | str | Path) -> dict[str, Any]:
        # The PrescribeX final review reruns the same bounded writer-time checks
        # across the completed prescription. This keeps the final modal aligned
        # with clinically valid live flags while allowing later sections to
        # resolve provisional earlier warnings.
        result = self._audit(payload, writer_checks=True)
        live_audits = payload.get("live_audits") if isinstance(payload, Mapping) else None
        result["live_audit_comparison"] = compare_live_with_final(
            live_audits,
            result["report"],
        )
        return result

    def _section_as_case(self, payload: Mapping[str, Any], section: str) -> dict[str, Any] | None:
        """A section checked in one model call against a patient note: chief complaints (cc_scenario.py), past
        history (hx_scenario.py), investigations (inv_scenario.py) and diagnosis (dx_scenario.py). None when it is
        switched off (CC_CHECK, HX_CHECK, INV_CHECK or DX_CHECK=model) or the model gave no usable answer: the
        two-layer check then runs."""
        if not _as_case(section):
            return None
        if section == "chiefComplaints":
            from .cc_scenario import audit_complaints as check
        elif section == "pastHistory":
            from .hx_scenario import audit_history as check
        elif section == "diagnosis":
            from .dx_scenario import audit_diagnosis as check
        else:
            from .inv_scenario import audit_investigations as check
        domain = audit_domains_for(section)[0]

        started = perf_counter()
        item = normalize_payload(payload)
        record = scope_live_record(section, item["record"])
        row = visit_to_row(item["patient"], record, item["visit_dt"])
        if section in {"investigations", "diagnosis"}:
            # earlier tests and results: a test repeated while still valid; an earlier result the diagnosis leaves out
            from .case_note import prior_visits

            history = list(item["history"]) + history_from_disk(self.data_dir, item["patient"])
            row["Prior_Visits"] = prior_visits(item["patient"], history, item["visit_dt"])
        if section == "diagnosis":
            # one diagnosis per line (a comma can be part of a name) with the ICD-11 code the doctor picked for it
            written = [d for d in record.get("diagnosis") or [] if isinstance(d, Mapping) and str(d.get("text") or "").strip()]
            row["Diagnosis"] = "\n".join(str(d["text"]).strip() for d in written)
            row["Diagnosis_ICD"] = "\n".join(str(d.get("icd11Code") or "").strip() for d in written)
        with self._lock:
            self._ready()
        try:
            with self._audit_slots:
                result = check(self._provider, row)
        except Exception as exc:  # noqa: BLE001 - the two-layer check is the fallback
            log.warning("[%s-case] falling back to the two-layer check: %s: %s", domain, type(exc).__name__, exc)
            return None
        if result is None:
            log.warning("[%s-case] no usable answer twice; falling back to the two-layer check", domain)
            return None
        report = {
            "status": "needs_review" if result["findings"] else "ok",
            "errors_by_section": {domain: result["findings"]},
            "metadata": {"warnings": []},
        }
        live = summarize_live_report(section, report, revision=payload.get("revision"))
        live.update(
            patient_note=result["patient_note"],
            check="case",  # one layer: the review step skips this section
            duration_ms=round((perf_counter() - started) * 1000, 3),
        )
        return {
            "success": True,
            "patient_id": row["Patient_ID"],
            "visit_id": item["visit_id"],
            "prior_visits_used": 0,
            "pipeline_input": row,
            "live_audit": live,
        }

    def audit_section(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        section = str(payload.get("section", "") or "").strip()
        if section in _CASE_SWITCH:
            case = self._section_as_case(payload, section)
            if case is not None:
                return case
        try:
            domains = audit_domains_for(section)
        except ValueError as exc:
            raise PayloadError(str(exc)) from exc
        result = self._audit(
            payload,
            target_sections=domains,
            live_section=section,
            writer_checks=True,
        )
        live_audit = summarize_live_report(
            section,
            result["report"],
            revision=payload.get("revision"),
        )
        live_audit["duration_ms"] = result["duration_ms"]
        # The patient note follows the record: rebuilt from what is written so far on every section check.
        from .case_note import patient_note

        live_audit["patient_note"] = patient_note(result["pipeline_input"])
        return {
            "success": True,
            "patient_id": result["patient_id"],
            "visit_id": result["visit_id"],
            "prior_visits_used": result["prior_visits_used"],
            "pipeline_input": result["pipeline_input"],
            "live_audit": live_audit,
        }

    def review_section(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        """Second layer (audit_pipeline/clinical_reviewer.py): the base model reviews the section just written, in the
        context of the prescription so far, after the fast fine-tuned check. The payload is the section-audit payload
        plus "layer1": the first check's findings (their text), so the reviewer does not repeat them."""
        from .clinical_reviewer import (
            build_messages,
            build_verify_messages,
            concrete_hints,
            in_section,
            parse_keep,
            parse_problems,
            section_entries,
            side_once,
            split_shown,
        )
        from .finetune_prompt import _drug_facts, flatten_candidates, parse_section_task

        # AUDIT_REVIEWER=0 in .env switches layer 2 off (the app then shows only the fast check).
        if os.getenv("AUDIT_REVIEWER", "1").strip().lower() in {"0", "off", "false", "no"}:
            return {"review": {"status": "off", "problems": [], "hidden": []}}
        # Chief complaints and past history are checked in one call as a case (cc_scenario.py, hx_scenario.py): no
        # second layer for them.
        if _as_case(str(payload.get("section", "")).strip()):
            return {"success": True, "review": {"status": "done", "problems": [], "hidden": []}}
        # Graceful degradation under overload (docs/scalability/population_study.md): when more than
        # AUDIT_SHED_REVIEW_ABOVE checks are in progress or waiting, the second layer is skipped for this section so
        # the fast check keeps answering quickly. The app treats it as "reviewer off" (no "no concern" message); the
        # final check still reviews the whole prescription. Unset = never skip.
        shed_above = os.getenv("AUDIT_SHED_REVIEW_ABOVE", "").strip()
        if shed_above.isdigit() and self.inflight > int(shed_above):
            self.shed_reviews += 1
            return {"success": True, "review": {"status": "off", "reason": "busy", "problems": [], "hidden": []}}
        started = perf_counter()
        section = str(payload.get("section", "") or "").strip()
        try:
            domains = audit_domains_for(section)
        except ValueError as exc:
            raise PayloadError(str(exc)) from exc
        with self._lock:
            orchestrator = self._ready()
        provider = self._provider
        if not getattr(provider, "can_review", lambda: False)():
            return {
                "success": True,
                "section": section,
                "review": {
                    "status": "unavailable",
                    "problems": [],
                    "reason": "Load HF_MODEL as the base model with HF_ADAPTER to enable the clinical review.",
                },
            }
        item = normalize_payload(payload)
        record = scope_live_record(section, item["record"])
        record.setdefault("id", item["visit_id"])
        row = visit_to_row(item["patient"], record, item["visit_dt"])

        class _Recorder:  # stands in for the model: collects the rule engine's candidates, decides nothing
            def __init__(self) -> None:
                self.tasks: list[dict[str, Any]] = []

            def audit(self, *, system: str, prompt: str, max_tokens: int) -> dict:  # noqa: ARG002
                task = parse_section_task(prompt)
                self.tasks.append(task)
                return {"section": task.get("section", ""), "findings": []}

        recorder = _Recorder()
        try:
            orchestrator.audit_prescription(
                row,
                orchestrator.options_for_row(
                    prescription_id=item["visit_id"],
                    patient_id=row["Patient_ID"],
                    visit_date=row["Visit_Date"],
                    target_sections=domains,
                    live_section_audit=True,
                    llm_rag_router=False,
                    max_retries=0,
                    provider=recorder,
                ),
            )
        except Exception as exc:  # noqa: BLE001 - hints are optional context
            log.warning("[review] rule-engine hints unavailable: %s: %s", type(exc).__name__, exc)
        candidates = [
            c
            for t in recorder.tasks
            for c in flatten_candidates(t.get("candidates"))
            if str(c.get("section", "")) in domains
        ]
        facts = _drug_facts(row) if section == "rx" and str(row.get("Medication", "")).strip() else ""
        already = [str(x) for x in (payload.get("layer1") or []) if str(x).strip()][:12]
        messages = build_messages(row, section, drug_facts=facts, hints=concrete_hints(candidates, ""), already=already)
        with self._audit_slots:
            # Entry-by-entry answer: the JSON closes with "]}]}" (the last entry's problems, then the list).
            text = provider.review(messages, 600, prefix='{"entries": [', stop="]}]}")
            proposed = side_once(row, section, in_section(row, section, parse_problems(text, section_entries(row, section))))
            # Only the types the reviewer judges reliably are shown; the rest are returned as "hidden".
            candidates_shown, hidden = split_shown(proposed, section)
            problems = candidates_shown
            if candidates_shown:  # second look by the same model: only problems it confirms are shown
                keep = parse_keep(
                    provider.review(
                        build_verify_messages(row, section, candidates_shown, facts),
                        60 + 60 * len(candidates_shown),
                        prefix='{"decisions": [',
                        stop="]}",
                    ),
                    len(candidates_shown),
                )
                problems = [p for i, p in enumerate(candidates_shown, 1) if i in keep]
        log.info(
            "[review] section=%s proposed=%d hidden_types=%d shown=%d took=%.1fs",
            section,
            len(proposed),
            len(hidden),
            len(problems),
            perf_counter() - started,
        )
        result = {
            "success": True,
            "section": section,
            "review": {
                "status": "done",
                "problems": problems,
                "hidden": hidden,
                "revision": payload.get("revision"),
                "duration_ms": round((perf_counter() - started) * 1000, 3),
            },
        }
        if payload.get("debug"):  # for tests only: the model's raw first answer and what the second look dropped
            result["review"]["raw"] = text
            result["review"]["proposed"] = proposed
        return result

    def _audit(
        self,
        payload: Mapping[str, Any] | str | Path,
        *,
        target_sections: tuple[str, ...] | None = None,
        live_section: str | None = None,
        writer_checks: bool = False,
    ) -> dict[str, Any]:
        audit_started = perf_counter()
        item = normalize_payload(payload)
        patient, record, when = item["patient"], item["record"], item["visit_dt"]
        if live_section is not None:
            record = scope_live_record(live_section, record)
        record.setdefault("id", item["visit_id"])
        row = visit_to_row(patient, record, when)
        # These writing checks use the current prescription's Past_History field,
        # but do not need a temporary database of earlier visits.  Avoid disk
        # history discovery and SQLite construction on their interactive paths.
        # Investigation keeps history because its live check includes pending or
        # newly available results from earlier investigation orders.
        uses_history = live_section not in {
            "chiefComplaints",
            "pastHistory",
            "diagnosis",
        }
        history = list(item["history"]) + history_from_disk(self.data_dir, patient) if uses_history else []
        has_history = uses_history and bool(history)

        with self._lock:
            orchestrator = self._ready()
        history_workspace = (
            tempfile.TemporaryDirectory(prefix="prescribex_", ignore_cleanup_errors=True)
            if has_history
            else nullcontext(None)
        )
        with self._audit_slots, history_workspace as tmp:
            db_path = Path(tmp) / "history.sqlite" if tmp else None
            prior = (
                build_history_db(
                    db_path,
                    patient,
                    history,
                    before=when,
                    exclude_ids=[item["visit_id"]],
                )
                if has_history
                else 0
            )
            options = orchestrator.options_for_row(
                prescription_id=item["visit_id"],
                patient_id=row["Patient_ID"],
                visit_date=row["Visit_Date"],
                followup_db_path=(str(db_path) if db_path else None),
                target_sections=target_sections,
                live_section_audit=writer_checks,
                llm_rag_router=(False if live_section is not None else orchestrator.options.llm_rag_router),
                # Live feedback must remain interactive. A malformed response
                # fails fast and can be retried from the badge; the complete
                # final audit retains its format-repair attempts.
                max_retries=(1 if live_section is not None else orchestrator.options.max_retries),
                # Interactive sections return a small bounded set of findings;
                # do not reserve the larger final-report response budget.
                max_tokens=(650 if live_section is not None else orchestrator.options.max_tokens),
            )
            report = orchestrator.audit_prescription(row, options)
        duration_ms = round((perf_counter() - audit_started) * 1000, 3)
        return {
            "success": True,
            "patient_id": row["Patient_ID"],
            "visit_id": item["visit_id"],
            "prior_visits_used": prior,
            "pipeline_input": row,
            "report": report,
            "duration_ms": duration_ms,
        }


# --------------------------------------------------------------------------- HTTP
def _make_handler(service: AuditService):
    class Handler(BaseHTTPRequestHandler):
        server_version = "PrescribeXBridge/1.0"

        def _origin_ok(self) -> str | None:
            origin = self.headers.get("Origin", "")
            return origin if origin.startswith(("http://localhost", "http://127.0.0.1")) else None

        def _send(self, status: int, payload: Mapping[str, Any]) -> None:
            body = json.dumps(payload, ensure_ascii=False, default=str).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            origin = self._origin_ok()
            if origin:
                self.send_header("Access-Control-Allow-Origin", origin)
                self.send_header("Vary", "Origin")
            self.end_headers()
            self.wfile.write(body)

        def _send_text(self, status: int, text: str, content_type: str) -> None:
            body = text.encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def do_OPTIONS(self) -> None:  # noqa: N802
            self.send_response(204)
            origin = self._origin_ok()
            if origin:
                self.send_header("Access-Control-Allow-Origin", origin)
                self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
                self.send_header("Access-Control-Allow-Headers", "Content-Type")
            self.end_headers()

        def do_GET(self) -> None:  # noqa: N802
            parsed = urlparse(self.path)
            if parsed.path in ("/health", "/api/health"):
                return self._send(200, service.status())
            if parsed.path in ("/metrics", "/api/metrics"):        # plan T04.2: Prometheus text, counts only
                return self._send_text(200, METRICS.prometheus(service), "text/plain; version=0.0.4; charset=utf-8")
            if parsed.path in ("/status", "/api/status"):          # plan T04.2: one status page for the team
                return self._send_text(200, METRICS.status_page(service), "text/html; charset=utf-8")
            if parsed.path.startswith(("/audit/result/", "/api/audit/result/")):
                return self._send_job(parsed.path.rsplit("/", 1)[-1])
            if parsed.path in ("/icd11/search", "/api/icd11/search"):
                try:
                    params = parse_qs(parsed.query)
                    query = str((params.get("q") or [""])[0]).strip()
                    limit = int((params.get("limit") or ["12"])[0])
                    return self._send(200, service.search_icd11(query, limit))
                except (ValueError, OSError, sqlite3.Error) as exc:
                    return self._send(500, {"success": False, "error": f"ICD-11 search unavailable: {exc}"})
            if parsed.path in ("/investigations/search", "/api/investigations/search"):
                try:
                    params = parse_qs(parsed.query)
                    query = str((params.get("q") or [""])[0]).strip()
                    limit = int((params.get("limit") or ["12"])[0])
                    category = str((params.get("category") or [""])[0]).strip() or None
                    return self._send(200, service.search_investigations(query, limit, category))
                except (ValueError, OSError) as exc:
                    return self._send(500, {"success": False, "error": f"Investigation search unavailable: {exc}"})
            self._send(
                404,
                {
                    "success": False,
                    "error": "use GET /health, /icd11/search, or /investigations/search; or POST /audit",
                },
            )

        def do_POST(self) -> None:  # noqa: N802
            path = self.path.split("?")[0]
            if path not in (
                "/audit",
                "/api/audit",
                "/audit/section",
                "/api/audit/section",
                "/audit/review",
                "/api/audit/review",
            ):
                return self._send(404, {"success": False, "error": "use POST /audit, /audit/section or /audit/review"})
            try:
                length = int(self.headers.get("Content-Length", "0"))
                payload = json.loads(self.rfile.read(length).decode("utf-8") or "{}")
            except ValueError as exc:
                return self._send(400, {"success": False, "error": f"the request body is not JSON: {exc}"})
            wait = _wait_seconds(self.path)
            if wait is None:  # no ?wait=: answer when the check is done (benchmarks, scripts)
                return self._send(*_answer(service, path, payload))
            # Never block the doctor (plan T03.2): answer within `wait` seconds. A check that takes longer goes on in
            # the background and the app fetches its answer from GET /audit/result/<job> when it is ready.
            job_id, job = JOBS.start(lambda: _answer(service, path, payload))
            if job["done"].wait(wait):
                JOBS.drop(job_id)
                return self._send(*job["answer"])
            self._send(202, _pending(job_id))

        def _send_job(self, job_id: str) -> None:
            job = JOBS.get(job_id)
            if job is None:
                return self._send(404, {"success": False, "error": "unknown or expired check"})
            if not job["done"].is_set():
                return self._send(202, _pending(job_id))
            self._send(*job["answer"])

        def log_message(self, fmt: str, *args: Any) -> None:
            log.debug("[bridge] " + fmt, *args)

    return Handler


def _answer(service: AuditService, path: str, payload: Any) -> tuple[int, dict[str, Any]]:
    """Runs one check and returns (HTTP status, JSON body). Never raises."""
    with service.inflight_lock:
        service.inflight += 1
    started = perf_counter()
    status = 500
    try:
        status, body = _answer_counted(service, path, payload)
        return status, body
    finally:
        with service.inflight_lock:
            service.inflight -= 1
        section = str(payload.get("section", "")) if isinstance(payload, Mapping) else ""
        METRICS.record(path, section if not path.rstrip("/").endswith("/audit") else "all", status,
                       perf_counter() - started)


def _answer_counted(service: AuditService, path: str, payload: Any) -> tuple[int, dict[str, Any]]:
    try:
        result = (
            service.audit_section(payload)
            if path.endswith("/section")
            else service.review_section(payload)
            if path.endswith("/review")
            else service.audit(payload)
        )
        if _result_unavailable(result):
            # The pipeline caught the model failure and returned an error result: same short answer as below.
            log.warning("[audit unavailable] %s: model server down or too slow", path)
            return 503, _UNAVAILABLE
        return 200, add_alerts(path, result)
    except PayloadError as exc:
        return 400, {"success": False, "error": str(exc)}
    except Exception as exc:  # noqa: BLE001 - never leak a traceback to the browser
        if _model_unavailable(exc):
            # Plan T03.2: the model server is down or too slow. 503 + unavailable lets the app show a short
            # note while the doctor carries on; never an empty "no concern" result.
            log.warning("[audit unavailable] %s", exc)
            return 503, _UNAVAILABLE
        log.exception("[audit failed] %s: %s", type(exc).__name__, exc)
        return 500, {"success": False, "error": f"{type(exc).__name__}: {exc}"}


_UNAVAILABLE = {"success": False, "unavailable": True, "error": "model unavailable", "api_version": API_VERSION}


def _wait_seconds(raw_path: str) -> float | None:
    """?wait=<seconds> on a check request: the longest the client waits for this answer (capped at 30)."""
    values = parse_qs(urlparse(raw_path).query).get("wait")
    if not values:
        return None
    try:
        return min(max(float(values[0]), 0.0), 30.0)
    except ValueError:
        return None


def _pending(job_id: str) -> dict[str, Any]:
    return {
        "success": False,
        "pending": True,
        "job": job_id,
        "result_url": f"/audit/result/{job_id}",
        "retry_after_seconds": 2,
        "api_version": API_VERSION,
    }


class _Jobs:
    """Checks that took longer than the client's wait. Answers stay in memory only (never on disk), for KEEP_SECONDS
    after they finish; a job id is 128 random bits, so it cannot be guessed."""

    KEEP_SECONDS = 600

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._jobs: dict[str, dict[str, Any]] = {}

    def start(self, work) -> tuple[str, dict[str, Any]]:
        job_id = secrets.token_hex(16)
        job: dict[str, Any] = {"done": threading.Event(), "answer": None, "finished": None}

        def run() -> None:
            try:
                job["answer"] = work()
            except Exception as exc:  # noqa: BLE001 - _answer does not raise; this is a last guard
                job["answer"] = (500, {"success": False, "error": f"{type(exc).__name__}: {exc}"})
            finally:
                job["finished"] = time.monotonic()
                job["done"].set()

        with self._lock:
            self._prune()
            self._jobs[job_id] = job
        threading.Thread(target=run, name=f"check-{job_id[:6]}", daemon=True).start()
        return job_id, job

    def get(self, job_id: str) -> dict[str, Any] | None:
        with self._lock:
            self._prune()
            return self._jobs.get(job_id)

    def drop(self, job_id: str) -> None:
        with self._lock:
            self._jobs.pop(job_id, None)

    def _prune(self) -> None:
        now = time.monotonic()
        for key in [k for k, j in self._jobs.items() if j["finished"] and now - j["finished"] > self.KEEP_SECONDS]:
            del self._jobs[key]


JOBS = _Jobs()


def _model_unavailable(exc: BaseException) -> bool:
    """The model server could not be reached or timed out, anywhere in the exception chain."""
    seen = set()
    while exc is not None and id(exc) not in seen:
        seen.add(id(exc))
        if type(exc).__name__ == "ModelUnavailable" or "not reachable" in str(exc):
            return True
        exc = exc.__cause__ or exc.__context__
    return False


def _result_unavailable(result: Any) -> bool:
    """A section check or final check whose model calls failed because the model server was unavailable. The pipeline
    turns those failures into warnings ("section CC provider failed ...: ModelUnavailable: ..."); answering that as a
    normal result showed the doctor a technical note. A result with any finding is still returned as it is."""
    if not isinstance(result, Mapping):
        return False
    live = result.get("live_audit") if isinstance(result.get("live_audit"), Mapping) else None
    report = result.get("report") if isinstance(result.get("report"), Mapping) else {}
    if live is not None:
        failed, warnings, found = live.get("status") == "error", live.get("warnings") or [], live.get("findings")
    else:
        meta = report.get("metadata") if isinstance(report.get("metadata"), Mapping) else {}
        grouped = report.get("errors_by_section") if isinstance(report.get("errors_by_section"), Mapping) else {}
        failed = report.get("status") == "partial_failed"
        warnings, found = meta.get("warnings") or [], any(grouped.values())
    text = " ".join(str(w) for w in warnings)
    return failed and not found and ("ModelUnavailable" in text or "not reachable" in text)


class _Server(ThreadingHTTPServer):
    # The default listen queue holds 5 waiting connections. In pilot rehearsal 3 (30 doctors at once) Windows reset the
    # connections beyond it, and 3 checks failed with "502 Bad Gateway" through the pilot link.
    request_queue_size = 128
    daemon_threads = True


def serve(service: AuditService, host: str, port: int) -> None:
    httpd = _Server((host, port), _make_handler(service))
    print(f"PrescribeX audit bridge listening on http://{host}:{port}")
    status = service.status()
    if status["ok"]:
        print(f"LLM provider ready: {status['provider']} ({status.get('model')})")
    else:
        print(
            f"WARNING - LLM provider NOT ready: {status['error']}\n"
            "         Fix your .env (see README.md); the server keeps running and retries on each request."
        )
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nstopped")


def main(argv: list[str] | None = None) -> int:
    # Libraries (httpx, huggingface_hub, ...) log at WARNING only; the pipeline's own lines use AUDIT_LOG_LEVEL.
    logging.basicConfig(level=logging.WARNING, format="%(message)s", stream=sys.stdout, force=True)
    logging.getLogger("audit_pipeline").setLevel(os.getenv("AUDIT_LOG_LEVEL", "INFO").upper())
    parser = argparse.ArgumentParser(prog="python -m audit_pipeline.app_server")
    parser.add_argument("--provider", help="azure, groq or gemma (default: AUDIT_PROVIDER from .env)")
    parser.add_argument(
        "--data-dir", help="front end backend/data folder, to use earlier saved visits as follow-up history"
    )
    sub = parser.add_subparsers(dest="command", required=True)
    s = sub.add_parser("serve")
    s.add_argument("--host", default="127.0.0.1")
    s.add_argument("--port", type=int, default=int(os.getenv("AUDIT_PORT", DEFAULT_PORT)))
    a = sub.add_parser("audit", help="audit one JSON file or visit folder and print/save the report")
    a.add_argument("input")
    a.add_argument("--output", help="write the full JSON result here (default: <input>.audit.json)")
    args = parser.parse_args(argv)

    load_env()
    service = AuditService(args.provider, args.data_dir)
    if args.command == "serve":
        serve(service, args.host, args.port)
        return 0

    try:
        result = service.audit(args.input)
    except (PayloadError, FileNotFoundError) as exc:
        print(f"Input error: {exc}", file=sys.stderr)
        return 2
    src = Path(args.input)
    out = (
        Path(args.output) if args.output else (src / "aiAudit.json" if src.is_dir() else src.with_suffix(".audit.json"))
    )
    out.write_text(json.dumps(result, indent=2, ensure_ascii=False, default=str), encoding="utf-8")
    print(f"Audit written to {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
