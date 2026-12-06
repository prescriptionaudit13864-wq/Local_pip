# Install PrescribeX with Docker (plan T04.1)

One command starts the whole service: vLLM (both model layers on the GPU), the audit API and the app.
Files: `deploy/docker/` (compose.yaml, Dockerfile.audit, Dockerfile.app, .env.docker.example, prometheus.yml).

## What you need
- Linux with an NVIDIA GPU of 24 GB+ (tested design: RTX 5090 32 GB), recent NVIDIA driver,
  Docker Engine 24+ with the Compose plugin, NVIDIA Container Toolkit.
  On Windows: Docker Desktop with the WSL2 backend (GPU support is built in).
- The model folders (not in git): the base model `gemma-4-12B-it-qat-q4_0-unquantized` and the adapter
  `prescribex_mapping_v5_adapter_gold` (adapter SHA-256 prefix `8d9d825dc44bfa4b`), in one folder.
- **Power cap first** on the RTX 5090 PC: 400 W and clock ≤ 2,100 MHz, or the PC shuts off under load.

## Steps
```bash
git clone https://github.com/prescriptionaudit13864-wq/Local_pip.git && cd Local_pip
git checkout claude/tanim-vllm-09eeff
cd deploy/docker
cp .env.docker.example .env          # set MODELS_DIR to the folder holding the two model folders
                                     # Docker Desktop on Windows: a WSL folder is written \\wsl$\Ubuntu-24.04\home\prescribex\models
docker compose build
docker compose up -d                 # first start: the vllm image (~10 GB) is downloaded, model load 2-4 min
docker compose ps                    # all three services "healthy"
```
Then: app at `http://127.0.0.1:4173` (doctor sign-in: add doctors with `pilot/add_doctor.ps1`), status page at
`http://127.0.0.1:8765/status`, Prometheus text at `http://127.0.0.1:8765/metrics`.

Two GPUs (no single point of failure): in `.env` set
`VLLM_BASE_URL=http://vllm:8000/v1,http://vllm-2:8000/v1`, then `docker compose --profile gpu2 up -d`.
Each check goes to the less busy GPU; if one GPU's server dies, checks continue on the other
(tested: `python -m benchmark.replica_router_check`).

Monitoring history: `docker compose --profile monitoring up -d` adds Prometheus on `http://127.0.0.1:9090`.

## Updating the model
Copy the new adapter folder into `MODELS_DIR`, set `ADAPTER_DIR` and `MODEL_VERSION` in `.env`, record it in
`docs/model_register.md`, then `docker compose up -d` (vLLM restarts with the new adapter).

## Data and secrets
- Nothing with patient data is inside an image (`.dockerignore`). Prescription records live in the `appdata`
  volume; pilot sign-in files stay in `pilot/` on the host. Back up the volume:
  `docker run --rm -v prescribex_appdata:/d -v $PWD:/b alpine tar czf /b/appdata.tgz -C /d .`
- Ports bind to 127.0.0.1 only. Put HTTPS in front (Cloudflare Tunnel as in the pilot, or a reverse proxy).
- Logs hold timings and counts, not prescription text (`AUDIT_LOG_CONTENT=1` only for synthetic debugging).

### Notes from the test on the GPU PC (7 Dec 2026)
- The vLLM image `vllm/vllm-openai:v0.34.0` is **36 GB** on disk; plan the download.
- Docker Desktop on Windows cannot bind-mount a folder that lives inside a WSL distro (`\\wsl.localhost\...`
  is refused). Either run `docker compose` from inside Ubuntu (Docker Desktop → Settings → Resources → WSL integration →
  turn on Ubuntu-24.04, then `MODELS_DIR=/home/prescribex/models`), or keep the models on a Linux server's disk.
  Model files read through a Windows folder are slow to load.
- vLLM and the container cannot share the GPU: stop the WSL vLLM (its "PrescribeX vLLM - keep open" window) first.

## What was tested and what is still open (7 Dec 2026)
| Check | Result |
|---|---|
| Audit API runs with only the image's packages (no torch), offline, tokenizer from the mounted model folder | PASS (clean venv from `requirements-audit.txt`; section, review and final check 200) |
| Multi-GPU routing and failover | PASS (`benchmark/replica_router_check.py`) |
| Monitoring pages, no prescription text in them or the log | PASS (`benchmark/monitoring_check.py`) |
| `compose.yaml` parses; services, profiles, health checks | PASS (YAML check) |
| Build both images (Docker Desktop 29.10 on the GPU PC) | PASS: `prescribex-audit` 730 MB, `prescribex-app` 876 MB; no `.env`, no patient records, no torch inside (checked) |
| Run audit + app containers against the vLLM on the host | PASS: health ok, both layers found; 12 prescriptions / 126 checks through app container → audit container → vLLM, 0 failed, fast check median 1.7 s; `/metrics` and `/status` 200; no prescription words in the container log |
| Full stack from `compose.yaml`: vLLM container + audit + app on the RTX 5090 | PASS: up and healthy in under 2 minutes (model load 70 s); v5 adapter loaded; KV cache 58,487 tokens (native WSL vLLM: 63,286). 27 prescriptions / 289 checks at 11 per minute, 0 failed, section median 2.1 s, 95% under 6.1 s, 100% under 10 s (native at 10.7/min: 2.3 s, 7.1 s, 99.6%) |
| `gpu2` profile (two vLLM containers) | Not run: needs a second GPU. The routing and failover it relies on are tested (`replica_router_check.py`) |
