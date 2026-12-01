# Running PrescribeX on another PC

Branch: `claude/tanim-vllm-09eeff` (the pilot version, served with vLLM).
Repository: https://github.com/prescriptionaudit13864-wq/Local_pip

## What you need

- Windows 11 with an NVIDIA GPU, 24 GB+ memory (the pilot runs on an RTX 5090), recent NVIDIA driver
- Git, Python 3.11, Node.js 20+
- About 40 GB free disk (base model ~24 GB, Python packages ~10 GB)
- From Tanim, sent separately (not in git):
  - the trained adapter folder `adapter_gold` (281 MB, fine-tune mapping_v5)
  - a `.env` file, or write your own from step 3

## 1. Get the code

```powershell
git clone https://github.com/prescriptionaudit13864-wq/Local_pip.git
cd Local_pip
git checkout claude/tanim-vllm-09eeff
```

## 2. Install the app and the audit server

```powershell
python -m venv .venv
.venv\Scripts\pip install torch==2.11.0 --index-url https://download.pytorch.org/whl/cu128
.venv\Scripts\pip install -r requirements.txt
cd prescribex-app; npm install; npm run build; cd ..
```

## 3. Create `.env` in the project root (never commit it)

```
AUDIT_PROVIDER=vllm
HF_MODEL=unsloth/gemma-4-12B-it-qat-q4_0-unquantized
HF_ADAPTER=C:/path/to/adapter_gold
HF_QUANT=4bit
```

`AUDIT_PROVIDER=local` runs the model inside the audit server instead of vLLM (no WSL needed, slower, one doctor at
a time). Turn the second layer (clinical reviewer) off with `AUDIT_REVIEWER=0`.

## 4. Install vLLM (once)

PowerShell:

```powershell
wsl --install -d Ubuntu-24.04
```

In the Ubuntu window:

```bash
nvidia-smi                                  # must show your GPU
curl -LsSf https://astral.sh/uv/install.sh | sh && source ~/.bashrc
```

Put the model and the adapter on the Linux disk first (much faster than reading from /mnt/c; the install script
below then skips its own copy step, which uses paths on Tanim's PC):

```bash
mkdir -p ~/models
uvx --from huggingface_hub hf download unsloth/gemma-4-12B-it-qat-q4_0-unquantized \
    --local-dir ~/models/gemma-4-12B-it-qat-q4_0-unquantized
cp -r "/mnt/c/<path to>/adapter_gold" ~/models/prescribex_mapping_v5_adapter_gold
```

Then install vLLM:

```bash
cd "/mnt/c/<path to>/Local_pip"
bash deploy/vllm/install_vllm.sh           # ends with "adapter sha256 prefix: 8d9d825dc44bfa4b"
```

## 5. Start

1. vLLM, in Ubuntu (keep the window open):

   ```bash
   cd "/mnt/c/<path to>/Local_pip" && bash deploy/vllm/start_vllm.sh
   ```

   Ready when `curl http://127.0.0.1:8000/v1/models` lists the base model and `prescribex`.
2. App and audit server, in PowerShell from the project folder:

   ```powershell
   .\run_local.ps1
   ```

   Opens the app; the audit server is on port 8765.

## 6. Check it works

```powershell
.venv\Scripts\python -m benchmark.live_suite
```

Expected on this branch: 18 caught, 3 missed, 0 wrong alerts (the 3 misses are known gaps).

## Doctor pilot (sign-in, share link)

See `pilot/README.md`: `pilot\add_doctor.ps1` makes a doctor's access code, `Start PrescribeX Pilot.bat` starts
everything and a Cloudflare link. Doctor codes, the link and the sign-in secret stay on that PC (not in git).

## Do not

- commit `.env`, `prescribex-app/backend/data/` (patient records) or the `pilot/` codes and secret;
- send prescriptions or patient data to an outside service.

More detail: `docs/PrescribeX_Technical_Documentation.md` (pipeline, two layers, settings) and
`docs/vllm_serving_plan.md` (vLLM).
