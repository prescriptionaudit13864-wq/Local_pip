"""Plan T04.2 check: /metrics and /status work, count what happened, and never contain prescription text.

Starts the contract check's fake model server (port 8799) and a separate audit server on port 8767 (the real vLLM and
pilot are not touched), sends section, review and final checks with a recognisable synthetic prescription, then:
  1. /metrics is valid Prometheus text with the right counts per kind and the replica state
  2. /status is an HTML page that says UP
  3. neither page, nor the audit server's own log, contains any word of the prescription
  4. with the model server stopped, /metrics counts "unavailable" and shows the replica down

    python -m benchmark.monitoring_check
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

_args, sys.argv[1:] = sys.argv[1:], []
from benchmark import api_contract_check as ac  # noqa: E402

sys.argv[1:] = _args
PORT = 8767
SECRET_WORDS = ["Zorbatex", "Quillophine", "left knee swelling", "Merovia"]   # made-up words, easy to find


def get(path: str) -> tuple[int, str]:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{PORT}{path}", timeout=30) as r:
            return r.status, r.read().decode("utf-8")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8")


def main() -> None:
    env = dict(os.environ)
    for line in Path(".env").read_text(encoding="utf-8").splitlines():
        if "=" in line and not line.lstrip().startswith("#"):
            k, v = line.split("=", 1)
            env.setdefault(k.strip(), v.split("  #")[0].strip())
    log_dir = Path(tempfile.mkdtemp(prefix="pxmon_"))
    env.update({"AUDIT_PROVIDER": "vllm", "VLLM_BASE_URL": f"http://127.0.0.1:{ac.FAKE_PORT}/v1", "VLLM_TIMEOUT": "5",
                "PYTHONIOENCODING": "utf-8", "PRESCRIPTION_DATA_DIR": str(log_dir / "data")})
    env.pop("AUDIT_LOG_CONTENT", None)
    os.environ["HF_MODEL"] = env["HF_MODEL"]
    fake = ThreadingHTTPServer(("127.0.0.1", ac.FAKE_PORT), ac.Fake)
    threading.Thread(target=fake.serve_forever, daemon=True).start()
    out = open(log_dir / "server.log", "w", encoding="utf-8")
    server = subprocess.Popen([sys.executable, "-m", "audit_pipeline.app_server", "serve", "--port", str(PORT)],
                              env=env, stdout=out, stderr=subprocess.STDOUT)
    results = []
    try:
        for _ in range(180):
            try:
                if get("/health")[0] == 200:
                    break
            except Exception:  # noqa: BLE001
                pass
            time.sleep(1)
        ac.AUDIT_PORT = PORT
        patient = {"id": 1, "serial": "MON1", "name": "Merovia Test", "gender": "Female", "dob": "1980-01-01",
                   "ageValue": 46, "ageUnit": "years"}
        visit = {"id": 1, "chiefComplaints": [{"id": 1, "text": "left knee swelling for 3 days"}],
                 "rxList": [{"id": 1, "brand": "Zorbatex", "generic": "Quillophine", "strength": "50 mg",
                             "dose": "1+0+1", "duration": "5 days", "instruction": "after meal"}]}
        for _ in range(3):
            ac.call("POST", "/audit/section", {"patient": patient, "visit": visit, "section": "chiefComplaints",
                                               "revision": 1})
            ac.call("POST", "/audit/review", {"patient": patient, "visit": visit, "section": "rx", "revision": 1,
                                              "layer1": []})
        ac.call("POST", "/audit", {"patient": patient, "visit": visit, "history": [], "live_audits": {}})
        code, metrics = get("/metrics")
        n = lambda kind: sum(int(float(m.group(1))) for m in re.finditer(  # noqa: E731
            rf'^prescribex_checks_total{{kind="{kind}",[^}}]*}} (\S+)$', metrics, re.M))
        results.append(("1 /metrics counts 3 section, 3 review, 1 final", code == 200 and n("section") == 3
                         and n("review") == 3 and n("final") == 1, f"{n('section')}/{n('review')}/{n('final')}"))
        results.append(("1 /metrics has latency histogram and replica up",
                        "prescribex_check_seconds_bucket" in metrics and re.search(r"prescribex_replica_up\{.*\} 1", metrics)
                        is not None, ""))
        code, page = get("/status")
        results.append(("2 /status page says UP", code == 200 and ">UP<" in page, f"HTTP {code}"))
        log_text = (log_dir / "server.log").read_text(encoding="utf-8", errors="replace")
        leaks = [w for w in SECRET_WORDS if w.lower() in (metrics + page + log_text).lower()]
        results.append(("3 no prescription words in /metrics, /status or the log", not leaks, f"found {leaks}"))
        fake.shutdown()
        fake.server_close()
        ac.call("POST", "/audit/section", {"patient": patient, "visit": visit, "section": "chiefComplaints",
                                           "revision": 1})
        time.sleep(3.5)       # replica state is cached for 3 s
        _c, metrics = get("/metrics")
        unavailable = re.search(r'prescribex_checks_total\{kind="section",section="chiefComplaints",outcome="unavailable"\} 1',
                                metrics)
        down = re.search(r"prescribex_replica_up\{.*\} 0", metrics)
        results.append(("4 model down: counted as unavailable, replica shown down", bool(unavailable and down), ""))
    finally:
        server.terminate()
        out.close()
    for name, ok, detail in results:
        print(f"{'ok  ' if ok else 'FAIL'} {name} {detail}")
    print("RESULT:", "PASS" if all(r[1] for r in results) else "FAIL")


if __name__ == "__main__":
    import urllib.error  # noqa: F401
    main()
