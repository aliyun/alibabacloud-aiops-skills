# M2: GPU Driver FAQ (knowledge distilled from real tickets of this tier)

Readable counterpart of the FAQ embedded in `scripts/axes/gpu_driver_diagnosis/_constants.py` (`FAQ_TOPICS`) — query it live with `python3 scripts/axes/gpu_driver_diagnosis/gpu_driver_diagnosis.py --list-topics` / `--topic <key>`. Positions below are the recorded support-engineer answers and official documentation statements; where evidence was missing, the item says so instead of inventing an answer.

## 1. Is the driver pre-installed? (topic `driver-not-preinstalled`)

No. Alibaba Cloud GPU instances do **not** ship with a pre-installed NVIDIA driver by default. Two supported paths:

1. Tick the **automatic driver / CUDA installation** option while creating the instance.
2. Install manually afterwards, following the official GPU-instance documentation for the **exact instance family + OS version**.

Driver families must match the hardware class:

| Instance family | Driver track |
|---|---|
| `gn*`, `ebmgn*` (passthrough compute) | standard data-center (Tesla-class) driver |
| `vgn*`, `sgn*` (vGPU / shared GPU) | the matching **GRID** driver, not the bare-card driver |

The install itself is always a **customer-side** action: this skill identifies the state and guides; it never runs installers (see [whitelist-and-confirm.md](whitelist-and-confirm.md)).

## 2. Driver failure triage (topic `install-residue-breaks-env`)

Ticket-observed root causes, in the order the entry script's `--triage-error` classifies them:

| Customer-visible signal | Verdict | Usual cause and manual fix |
|---|---|---|
| `nvidia-smi: command not found` | DRIVER_NOT_INSTALLED | driver never installed (see section 1) |
| `NVIDIA-SMI has failed because it couldn't communicate with the NVIDIA driver` | DRIVER_NOT_LOADED | module not loaded: kernel upgraded after install, DKMS mismatch, or **residue of a previous failed install** — purge per official reinstall steps and reinstall |
| `No devices were found` | DRIVER_OK_DEVICE_INVISIBLE | instance is not a GPU family, device not visible, or GRID licensing issue — prove the cloud side with `--instance-id` first |
| `CUDA driver version is insufficient for CUDA runtime version` | DRIVER_CUDA_MISMATCH | upgrade the driver (section 3) |
| `Select-String: command not found`, `syntax error near 'fi'`, `=: command not found` | INSTALL_SCRIPT_ENVIRONMENT_MISMATCH | section 4 |
| `OperationDenied.NoStock` | CAPACITY_OR_VISIBILITY | out of stock — `--check-stock`, then zone/region change or wait (not a driver problem) |

**Snapshot-before-repair rule** (recorded engineer practice in this tier's tickets): before any driver install/reinstall or environment cleanup, **create a snapshot of the system disk** first, using the canonical official links:

- Snapshot steps: https://help.aliyun.com/document_detail/25455.html
- Snapshot billing: https://help.aliyun.com/document_detail/56159.html (snapshots keep charging until deleted: https://help.aliyun.com/document_detail/128131.html)
- A freshly created instance with no data written yet may skip the snapshot (explicit support-engineer position in a ticket of this tier).

## 3. CUDA vs driver (topic `cuda-vs-driver`)

- The CUDA **toolkit** and the kernel **driver** are separate installs.
- `nvidia-smi`'s header "CUDA Version" = the **maximum** CUDA runtime version the installed driver supports — not an installed toolkit.
- "insufficient for CUDA runtime version" → the driver is too old for the workload; upgrade the driver, keep the toolkit.
- A dual-CUDA-version request (e.g. needing both CUDA 12.6 and 11.6 on one machine) could not be answered from public evidence in the source ticket either — do not promise a combination; point to the official NVIDIA driver/CUDA compatibility matrix and confirm there. (Missing-doc flag: the official CUDA-driver matrix URL was not part of the verified evidence for this tier.)

## 4. Script/environment mismatch (topic `script-environment-mismatch`)

A real ticket failure: a helper script authored for **Windows PowerShell** (uses `Select-String`) was pasted into **Linux Bash**, and additionally had shell defects (spaces around `=`, missing `fi`). The half-failed run then left driver residue that broke subsequent attempts. Prevention order the entry script emits: correct interpreter for the OS → official Linux path for the exact family → snapshot the disk **before retrying** → verify with the read-only checklist in section 6.

## 5. Guest state is invisible to cloud APIs

`DescribeInstances` / `DescribeInstanceTypes` prove the **family** carries GPUs (GPUAmount, GPUSpec) and the instance state; they prove nothing about the driver inside. Only an in-guest read (checklist output pasted back) completes the picture. State this split explicitly in every report.

## 6. Read-only guest self-check checklist

Emitted verbatim by `--self-check-list [--os linux|windows]`. All commands only **read** device/driver state; none writes anything. These commands are **not** on the currently approved low-risk auto-execution whitelist for this tier, so the skill prints them and the customer runs them manually and pastes the outputs back. Linux set: `nvidia-smi`; `lspci | grep -i nvidia`; `lsmod | grep nvidia`; `cat /proc/driver/nvidia/version`; `dkms status`; `dmesg | grep -iE 'nvidia|nvrm' | tail -n 20`. Windows set: `nvidia-smi`; `Get-CimInstance Win32_VideoController | Select-Object Name, DriverVersion`; `driverquery /v | findstr -i nvidia`.

## 7. Do I need a GPU at all? (topics `gpu-or-not`, `gpu-vs-lightweight`, `nested-virtualization`)

- Calling a hosted model **API** needs no GPU on your side; **self-hosting** a model needs a GPU instance sized to the model.
- Ordinary ECS (GPU or not) does **not** support nested virtualization — running a VM/hypervisor inside the instance is unsupported (recorded answer for this tier; the dedicated public doc URL was not in the verified evidence).
- Simple Application Server has no GPU class and targets packaged low-maintenance hosting; GPU ECS targets training/inference/graphics with full control. Positioning docs: https://help.aliyun.com/zh/ecs/user-guide/what-is-ecs.md and https://help.aliyun.com/document_detail/163791.html
- Quotation, discounts, student vouchers, real-name hurdles are pre-sales/commercial processes: hand off, but keep serving the spec/stock reads instantly (see [whitelist-and-confirm.md](whitelist-and-confirm.md) handoff sentences).

## 8. Boot-stuck GPU instance (topic `boot-stuck-handoff`)

"Stuck in Operating System starting for 40+ minutes" (with `bad swap file entry` at boot) is a **boot-axis** symptom: hand the startup problem to `alibabacloud-ecs-high-frequency-issues: instance-state-diagnosis`. The engineer path in the source ticket was: ask for a snapshot (waived for a fresh data-less instance) → force stop → re-initialize the system disk → swap OS version (Ubuntu 24) → SSH verified. Every step of that is **destructive or mutating and human-only**; this skill contributes the GPU context (OS/GPU compatibility suspicion was verbal, never driver-verified) and the post-recovery driver check (sections 2/6).

## 9. Official documentation pointers (verified URLs only)

| Topic | URL |
|---|---|
| Instance family selection (GPU families incl. parameters) | https://help.aliyun.com/zh/ecs/user-guide/overview-of-instance-families.md |
| GPU compute + vGPU families (gn6v V100/NVLink table) | https://help.aliyun.com/zh/ecs/user-guide/gpu-accelerated-compute-optimized-and-vgpu-accelerated-instance-families-1 |
| EGS GPU compute families | https://help.aliyun.com/zh/egs/gpu-accelerated-compute-optimized-instance-families |
| Instance naming & classification | https://help.aliyun.com/zh/ecs/user-guide/instance-specification-naming-and-classification.md |
| GPU server connection methods | https://help.aliyun.com/zh/egs/overview |
| ECS limits & quotas | https://help.aliyun.com/zh/ecs/user-guide/limitations.md |
| Re-initialize system disk (manual, destructive doc) | https://help.aliyun.com/zh/ecs/user-guide/re-initialize-a-system-disk |

Known evidence gaps (do **not** cite invented URLs for these until a human supplies the official page): the driver auto-install-at-creation doc, the Cloud Assistant GRID install script page, the CUDA compatibility matrix, allowlisting application guide for gated GPU families, and the nested-virtualization statement page.
