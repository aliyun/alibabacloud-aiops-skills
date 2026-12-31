# Application & Task State Machines

BPStudio exposes a rich state machine. Every write API (Deploy / Modify / Execute) must branch on the current state. **Always run `get-application` first to read `.Data.Status` before issuing any write.**

> **Release / Delete are FORBIDDEN through this skill** — console-only (see `G-release/README.md`). The `Destroying` / `Delayed_Destroy` / `Destroyed_*` states and the release/delete semantics below are kept ONLY so you can (a) interpret what `get-application` returns after the user released via the console, and (b) explain impact during the read-only branch-G impact display. Never issue `release-application` / `delete-application` yourself.

---

## Complete application status table

| Status | Phase | Cloud resources live? | Typical next write |
|---|---|---|---|
| `Creating` | Create | No | Wait |
| `Modified` | Create / Modify | No (if never deployed) / Yes (if post-deploy edit) | Validate |
| `Verifying` | Validate | — | Wait |
| `Verified_Failure` | Validate terminal | No | Modify (fix vars, branch D) or delete via console |
| `Verified_Success` | Validate terminal | No | Valuate (or delete via console) |
| `Valuating` | Valuate | — | Wait |
| `Valuating_Failure` | Valuate terminal | No | Modify (or delete via console) |
| `Valuating_Success` | Valuate terminal | No | Deploy (or delete via console) |
| `Deploying` | Deploy | Partial (being created) | Wait |
| `Deployed_Failure` | Deploy terminal | Partial (some resources may exist) | Recover (branch D); release/delete via console |
| `Partially_Deployed_Success` | Deploy terminal | **Yes — subset live** | Recover (branch D); release/delete via console |
| `Deployed_Success` | Deploy terminal | **Yes — all live** | Modify; release/delete via console |
| `Destroying` | Release | Being released | Wait |
| `Delayed_Destroy` | Release (intermediate) | Partial — backend waiting on service-side deferred teardown (e.g. ENI inside VPC often t+1) | Keep polling, or stop & resume later via `get-application` |
| `Destroyed_Failure` | Release terminal | Possibly partial | Retry release via console (idempotent) |
| `Partially_Destroyed_Success` | Release terminal | **Some resources remain** (off-graph attachments, deferred NICs, user-managed ENIs) | User cleans residual resources in per-service consoles, then delete via console |
| `Destroyed_Success` | Release terminal | No | Delete via console (optional, to drop the record) |
| `Revised` | Revision | **Yes** — user edited the graph of a deployed app | Validate (in revision) |
| `Verifying_In_Revision` | Revision validate | Yes | Wait |
| `Verified_Failure_In_Revision` | Revision validate terminal | Yes | Modify (fix or roll back) |
| `Verified_Success_In_Revision` | Revision validate terminal | Yes | Valuate in revision |
| `Valuating_In_Revision` | Revision valuate | Yes | Wait |
| `Valuating_Failure_In_Revision` | Revision valuate terminal | Yes | Modify |
| `Valuating_Success_In_Revision` | Revision valuate terminal | Yes | Deploy the revision |
| `Modified_Success` | Modify terminal | Yes | — |
| `Modified_Failure` | Modify terminal | Yes | Retry Modify after fix |

> `Modified` (no suffix) is also observed as a terminal success for Modify; treat it as equivalent to `Modified_Success`.

---

## Release / Delete — FORBIDDEN through this skill (console-only)

> **This skill NEVER calls `release-application` or `delete-application`.** Both are irreversible and destroy real, billing cloud resources. When the user wants to release or delete, run the read-only branch-G impact display (`get-application`), then redirect to the CADT console: https://bpstudio.console.aliyun.com (see `G-release/README.md`).

The semantics below are **background knowledge only** — use them to explain impact and interpret post-console states. Do NOT turn them into a command.

| Current state | Cloud resources live? | What to tell the user (console action) |
|---|---|---|
| `Creating`, `Verifying`, `Verified_Failure`, `Verified_Success`, `Valuating`, `Valuating_Failure`, `Valuating_Success` (never deployed) | No | In the console, **Delete Application** is enough (no cloud resources exist). |
| `Deployed_Success`, `Partially_Deployed_Success`, `Deployed_Failure`, `Modified_Success`, `Modified`, `Modified_Failure`, `Revised`, any `*_In_Revision` terminal, `Destroyed_Failure`, `Partially_Destroyed_Success` | Yes (some or all) | In the console, **Release Application** destroys graph resources; deleting the record only (without release) leaves **orphan resources that keep billing** — warn the user. |
| `Destroyed_Success` | No | Console **Delete Application** optionally drops the leftover record. |
| `Deploying`, `Destroying`, `Delayed_Destroy`, `Verifying_In_Revision`, `Valuating_In_Revision`, `Verifying`, `Valuating` | Transitioning | Wait for a terminal state; do not start another console operation mid-flight. |

Key facts to repeat to users (so they understand the console operation):
1. **Release is async + irreversible + cannot be cancelled mid-flight.** It can end in `Partially_Destroyed_Success` if off-graph resources / deferred NICs remain.
2. **Delete only removes the CADT record.** It does not touch any cloud resource. With live resources present, delete-only **creates orphans**.
3. CADT only releases resources **present in the graph**. Resources attached outside the graph (or created by cloud services internally, like ENIs auto-created for other services inside the same VPC) are **not** touched by Release.

---

## Async polling terminals (for `polling-guidance.md`)

| Stage | Success terminal(s) | Failure terminal(s) |
|---|---|---|
| Validate (create flow) | `Verified_Success` | `Verified_Failure` |
| Validate (revision flow) | `Verified_Success_In_Revision` | `Verified_Failure_In_Revision` |
| Valuate (create flow) | `Valuating_Success` | `Valuating_Failure` |
| Valuate (revision flow) | `Valuating_Success_In_Revision` | `Valuating_Failure_In_Revision` |
| Deploy | `Deployed_Success`, `Partially_Deployed_Success` | `Deployed_Failure` |
| Release (console-only — this skill never polls it) | `Destroyed_Success`, `Partially_Destroyed_Success` | `Destroyed_Failure` |
| Modify | `Modified`, `Modified_Success` | `Modified_Failure` |

Notes:
- `Partially_Deployed_Success` / `Partially_Destroyed_Success` are **not failures** but they DO indicate partial live resources — inspect `.Data.Checklist[]` entries for details.
- `Delayed_Destroy` is a legitimate intermediate state during Release — BPStudio is waiting for service-side deferred teardown (often t+1 day for VPC-attached ENIs). Keep polling or resume later.

---

## Generic async op (polled via `get-execute-operation-result`)

| Terminal |
|---|
| `Success`, `Succeeded`, `Completed`, `Failed`, `Cancelled` |

---

## TIMEOUT handling

On timeout, for every async poll:
1. Surface the **last known status** to the user.
2. Point them to CADT console: `https://bpstudio.console.aliyun.com/`
3. Resume-safe command:
   ```
   aliyun bpstudio get-application --application-id <id> --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-cadt-manage/skill-version/{version}/{session-id}"
   ```
4. **Do not** auto-retry writes on timeout — the original async task may still be running server-side.
