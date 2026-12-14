<p align="center">
  <img src="assets/ember-wordmark.svg" alt="EMBER — A product by ASH" width="720">
</p>

<h1 align="center">ASH // EMBER</h1>
<p align="center"><strong>Hardware-aware local LLM benchmarking.</strong></p>
<p align="center">Models · Harnesses · Evaluation · Reproducibility</p>

> **Development release v0.3.0:** Direct HumanEval and MBPP evaluations are implemented for an already-served OpenAI-compatible model, with Docker-isolated grading, persisted progress and JSON export. Real model/Docker end-to-end validation is still required. GGUF discovery remains planning-only; SWE-bench, SWE-bench Pro and Terminal-Bench execution, automatic model serving and automatic GitHub result publishing are pending.

## Quick start

On Linux, with Git, Bash, Python 3.10+ and Python's venv module installed:

```bash
git clone https://github.com/VISSHAL-ANAND/benchmarking.git
cd benchmarking
bash start.sh
```

Open **http://127.0.0.1:8765** in your browser. The launcher creates an isolated Python environment, installs pinned top-level dependencies when required and starts the local service. No Node.js build is required. Planning works without Docker or a model server; actual evaluation requires both.

Stop with Ctrl+C. Start again with `bash start.sh` from the repository. Your saved plans persist across restarts.

## System requirements

| Component | Requirement |
|---|---|
| OS | Linux (initial target) |
| Python | 3.10 or newer with venv and pip |
| GPU | NVIDIA with working driver and nvidia-smi for GPU screening; dashboard also works without GPU |
| RAM / disk | Depends on selected weights; EMBER checks available resources |
| Internet | Initial Python dependencies and live Hugging Face discovery |
| Docker / model server | Required for actual evaluation, optional for planning |

On Ubuntu/Debian, if Git, Python or venv is missing:

```bash
sudo apt update
sudo apt install git python3 python3-venv
```

The launcher never installs GPU drivers, uses sudo, or modifies system Python.

## Using EMBER

1. **Overview:** inspect GPU, VRAM, available RAM, storage and real sampled utilization. No GPU chart appears until samples are available.
2. **Hardware:** inspect CPU, operating system, NVIDIA driver, CUDA toolkit and installed tools.
3. **Models:** search by model name or exact Hugging Face `owner/repository`. Select the GPU and inspect individual GGUF files. Blocked files are hidden by default; a candidate is only a preliminary fit, not cleared for execution.
4. **Harnesses:** inspect declared integration candidates.
5. **Benchmarks:** review the five supported planning families.
6. **Runs:** save candidate configurations and export reproducibility metadata as JSON. Plans are not running jobs.
7. **Results:** completed direct-generation runs with measured pass@1 and downloadable JSON. Subsets are explicitly labeled.
8. **Settings:** adjust local display preferences and automatic hardware refresh.

A plan records the exact model revision, weight file, available checksum, hardware snapshot, preliminary safety assessment, selected harness and benchmark families, plus an optional results repository. Server-side checks revalidate model revision and resource availability when saving.

## Run a real benchmark

1. Install Docker Engine using the official instructions for your Linux distribution. Verify that `docker info` works as your current user. Docker access is privileged on typical installations; prefer a dedicated machine or rootless Docker. Never expose the Docker socket to model-generated code.
2. Start an existing OpenAI-compatible model server. EMBER defaults to `http://127.0.0.1:8080/v1`; for an institute endpoint set `EMBER_MODEL_API` in the shell before starting EMBER. Non-loopback endpoints must use HTTPS. If required, set `EMBER_MODEL_KEY` securely in the environment (not in Git). The server must expose GET /v1/models and POST /v1/chat/completions. Verify its model loading and resource limits separately.
3. Open **Runs**, click **Refresh models**, select the served model and HumanEval or MBPP. Leave the task limit empty for the full split, or enter a small smoke-test limit.
4. Click **Run benchmark**. The worker fetches a pinned upstream dataset, resolves the local Python grader image (pulls python:3.11-slim if absent), generates one solution per task and tests it inside a fresh restricted container. No paid setup-agent calls are made.
5. See **Overview**, **Runs** and **Results** for actual progress, passed/failed counts, estimated remaining time and measured pass@1. Export JSON to obtain task-level completions, status, timings, dataset SHA-256 and grader image ID. One run at a time; cancellation is cooperative between operations, and service restarts mark interrupted runs rather than claiming completion. Results are stored under the existing workspace in evaluation.sqlite3.

Protocol: EMBER direct chat v1, temperature 0, max 2048 generated tokens, one generation per task. HumanEval uses all 164 original tasks and asks for full function source; MBPP uses original task IDs 11–510 and supplies public assertions as examples. Tests are executed by EMBER's Docker grader, not the official evaluator binaries. These scores are not asserted to be leaderboard-equivalent. Report protocol, full/subset flag, model identity (as reported by the endpoint), dataset revision and grader image with any published score. Endpoint model weights are not independently verified. No GitHub publishing or automatic model downloading is implied.

The grader has no host mounts or network, runs non-root with memory/CPU/PID limits, read-only root filesystem, timeouts and bounded output. Docker is not a security proof against adversarial code or kernel vulnerabilities; run on a dedicated system without sensitive data. The grader is not designed to resist deliberate score manipulation from an adversarial model. Model-server GPU limits remain the operator's responsibility.

## Model discovery and resource safety

The live Hugging Face registry provides public GGUF repository search. EMBER inspects exact file sizes and immutable revisions rather than estimating from parameter count alone. Gated models, split weights and multimodal projector files are not supported. Unknown sizes and unavailable GPUs are blocked.

The preliminary GPU budget is free VRAM minus the larger of 2 GiB or 20% of total VRAM. The screening estimate adds 25% to the weight file size; host RAM must have at least the larger of 4 GiB or weights plus 2 GiB available, and disk must have twice the weight size plus 10 GiB available. These conservative thresholds are not a complete inference memory model.

Architecture-specific KV cache, runtime overhead, context length, isolation, memory limits and thermal watchdogs must be verified before enabling real execution. There is no force-run override for locally discovered GGUF weights. The separate served-model evaluation path does not load or manage model weights. No model or quantization is silently changed.

## Integration catalog

HumanEval and MBPP have a direct-generation runner using original tests. The three agent-based families remain planning-only.

| Benchmark family | Intended evaluation protocol |
|---|---|
| [SWE-bench](https://github.com/SWE-bench/SWE-bench) | Official evaluator / Harbor |
| [SWE-bench Pro](https://github.com/scaleapi/SWE-bench_Pro-os) | Official evaluator / Harbor |
| [Terminal-Bench](https://www.tbench.ai/) | Harbor |
| [HumanEval](https://github.com/openai/human-eval) | Official protocol / EvalPlus |
| [MBPP](https://github.com/google-research/google-research/tree/master/mbpp) | Official protocol / EvalPlus |

Harness candidates: direct generation, Codex OSS, Freehand, OpenHands, OpenCode, mini-SWE-agent, SWE-agent, Pi Agent, Aider, Terminus / Harbor and custom adapters. Direct-generation and agent-assisted protocols are kept separate. Exact adapter and dataset versions must be pinned and tested before execution.

Planned model expansion includes additional architectures, quantizations, inference engines and remote endpoints. Currently discovery is limited to single-file public GGUF metadata; no weights are loaded.

## Architecture

```text
Browser workspace
    │
    └── Local FastAPI service (127.0.0.1:8765)
          ├── Hardware inventory / telemetry
          ├── Hugging Face registry
          ├── Preliminary resource screen
          ├── Harness / benchmark catalog
          └── SQLite experiment plans + JSON export
```

```text
benchmarking/
├── README.md
├── start.sh
├── requirements.txt
├── TEST_REPORT.md
├── assets/
│   └── ember-wordmark.svg
├── ember/
│   ├── __init__.py
│   ├── app.py
│   ├── core.py
│   ├── runner.py
│   └── static/
│       ├── index.html
│       ├── app.js
│       ├── style.css
│       └── mark.svg
└── tests/
    ├── test_core.py
    └── test_runner.py
```

The frontend uses plain HTML, CSS and JavaScript. The backend uses FastAPI, Uvicorn, psutil and SQLite. There is no required cloud backend.

## Data and privacy

Data is stored under `~/.local/share/ash-ember/`. Set `EMBER_HOME` before launch to use a different workspace. Earlier SOFIE Bench data is not migrated automatically. Exported plans can include machine details and GPU UUID; review them before sharing. Model searches send search terms or repository names to Hugging Face.

The service binds only to loopback and is not designed for multi-user or public-network deployment. No external AI credentials are required. No GitHub tokens or automatic uploads are used. Evaluation prompts are sent to the operator-configured model endpoint; generated code is graded locally in restricted Docker containers. Exports may contain model outputs and endpoint identifiers; inspect before sharing.

## Development and verification

```bash
.venv/bin/python -m pip install httpx==0.28.1
.venv/bin/python -m unittest discover -s tests -v
node --check ember/static/app.js
```

Node.js is optional and only needed for the syntax check. Tests cover safety screening, API validation, plan persistence, stale revisions, host/origin checks, export, job states and simulated grader outcomes. See [TEST_REPORT.md](TEST_REPORT.md) for test scope and limitations.

## Troubleshooting

| Problem | Resolution |
|---|---|
| Python/venv missing | Install the Linux packages above. |
| Dependency installation fails | Check internet, Python version and PyPI access; rerun the launcher. |
| Port already in use | Stop the other process using port 8765, then restart. |
| Browser cannot connect | Keep the terminal running; use the exact localhost address printed by the launcher. |
| No NVIDIA GPU detected | Run nvidia-smi; verify the NVIDIA driver on the host. |
| No model candidates | Check free VRAM, available RAM, disk, and try a smaller quantization. |
| Hugging Face unavailable | Check network access and use a public exact repository name. |
| Cannot start benchmark | Check Docker, served endpoint and supported benchmark selection. GGUF plans are not runnable. |

To update, stop EMBER, run `git pull --ff-only` and then `bash start.sh`. Do not delete the workspace directory unless you intend to lose its saved plans.

## Roadmap

- Safe model downloads, checksums and pinned inference runtime; real GPU preflight and OS resource limits.
- Persistent worker, isolated HumanEval and MBPP evaluation using official protocols, task checkpoints.
- Pinned SWE-bench, SWE-bench Pro and Terminal-Bench adapters; harness smoke tests.
- Pause/cancel/resume, measured ETA, runtime telemetry and reproducible result manifests.
- Optional setup-only Codex/SOFIE assistance; no external setup AI helping solve evaluation tasks.
- Sanitized GitHub publication using scoped credentials and explicit authorization, collision-free multi-machine experiments.

## Project status

EMBER is an ASH sub-product under active development. It is not yet security-audited or a certified resource-isolation system. Agent benchmarks and integrated model serving are not ready. A public repository alone does not establish an open-source license; licensing terms will be set by the repository owner.

Upstream: [Hugging Face Hub](https://huggingface.co/docs/huggingface_hub/package_reference/hf_api) · [llama.cpp](https://github.com/ggml-org/llama.cpp) · [EvalPlus](https://github.com/evalplus/evalplus) · [Harbor](https://github.com/harbor-framework/harbor).

<p align="center"><strong>EMBER</strong> · A product by ASH</p>
