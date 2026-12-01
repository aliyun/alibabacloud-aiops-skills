# Scheduled work the customer did not write

"I never configured any scheduled task" is usually inaccurate. It normally means "not in
a crontab line I remember writing". Before concluding that a job's origin is unknown, or
that an alarm at a fixed time has no cause, walk the sources below. Each one runs on a
timer, each is managed in a console or a package configuration rather than in
`/etc/crontab`, and several are invisible from the instance.

The list mirrors `HIDDEN_SCHEDULED_SOURCES` in `scripts/axes/cron_task_diagnosis/_constants.py`. Rows marked
`needs-verification` carry a detail that was not confirmed in this build; confirm it
against the customer's own system before quoting it as fact.

## 1. Operating system automatic updates

- **Where to look:** inside the instance. On Debian-family systems, the unattended upgrade
  package configuration and its logs. On Windows, the update settings and update history.
- **Expected finding:** a nightly maintenance window that restarts services, which the
  customer reports as "the server became unstable at 3 a.m." rather than as a scheduled
  job.
- **needs-verification:** the exact package name and log path depend on the distribution
  and its version. Ask the customer which image and release they run; never state a fixed
  path as fact.

## 2. Security Center agent self-check and anti-ransomware backup

- **Where to look:** the Security Center console, per region, in the anti-ransomware
  policy and its backup jobs. The console link is always emitted with the region
  substituted: `https://yundun.console.aliyun.com/?&p=sas#/securityAlarm/{region}`.
- **Expected finding:** a daily incremental backup window that re-reads every changed
  file. The resulting burst is short and very read-heavy, which is exactly the shape that
  reaches a disk's spec ceiling and raises a performance alarm.
- **Note:** the agent's log directory differs by agent version and deployment form. Ask
  for the actual installation directory instead of asserting one.
- Complaints about this agent's own behaviour belong to the Security Center route in the
  handoff matrix, not here; this skill only establishes that the timer exists.

## 3. Automatic snapshot policy attached to a disk

- **Where to look:** the ECS console, snapshots area, automatic snapshot policy list and
  the disks each policy is applied to - in the instance's own region. A policy created for
  one region is not visible from another region's view, which is the usual reason it
  "cannot be found".
- **Expected finding:** a fixed daily creation time that coincides with the customer's
  alarm time.
- **Boundary:** taking, rolling back, billing and removing snapshots are a neighbouring
  skill. This page only identifies the schedule as a cause candidate.

## 4. ECS File Backup plan, including the basic edition

- **Where to look:** the ECS console file backup area, parameterised by region:
  `https://ecs.console.aliyun.com/fileBackup/region/{region}`.
- **Expected finding:** a plan whose next-run time was overwritten by the customer's own
  later edit, so the original trigger time has no record at all. That reads as
  `not-generated` and is not a scheduler fault.
- **Note:** the basic edition does not offer a custom frequency; incremental runs happen
  automatically. Quota and billing wording must be checked against the official pricing
  page before any number is quoted.

## 5. Operation Orchestration Service scheduled templates

- **Where to look:** ECS console left menu, O&M and Monitoring, then Operation
  Orchestration Service, then the scheduled task and template execution list - switched to
  the instance's own region.
- **Expected finding:** timed maintenance configured long ago and now forgotten, most often
  because the console is showing a different region.
- **Note:** if the task is genuinely absent from the right region under the right account,
  this skill cannot explain why. That is a platform-side check, and the report labels it
  as one.
- Regular disk cleanup implemented as an OOS template is a legitimate scheduled source
  here; the *execution* of cleanup is a neighbouring skill:
  `https://help.aliyun.com/zh/ecs/user-guide/use-oos-to-clear-disks-on-a-regular-basis`
  (copied from ticket evidence, not re-verified in this build).

## 6. Cloud Assistant recurring command

- **Where to look:** ECS console, Cloud Assistant area, the scheduled command list, and
  the cron expression field of each entry:
  `https://help.aliyun.com/zh/ecs/user-guide/modify-task-execution-information.md`
  (copied from ticket evidence, not re-verified in this build).
- **Expected finding:** a timed invoke whose expression omits some weekdays, or whose
  timezone field points at an unusual region.
- **Boundary:** this skill explains the expression. Changing it is the customer's action.
  The skill neither issues nor schedules commands; execution APIs are deliberately absent
  from `related_apis.yaml`.
- A managed timed task depends on the guest agent being up. The agent's own documentation
  is `https://help.aliyun.com/zh/ecs/user-guide/ecagent-overview.md` (copied from ticket
  evidence, not re-verified in this build).

## How to report a hit

Finding one of these is a *classification*, not a conclusion. The correct output names the
source, names where it was seen, states the expected finding in the customer's own words,
and then asks the one question that confirms or removes it. Saying "the automatic snapshot
policy caused your alarm" without the customer confirming the policy's time and the disk
it applies to is an unverified claim, and the report must not phrase it that way.

If none of the six is present and the customer maintains no job of their own, the case is
outside this skill. Route it with the handoff matrix instead of inventing a cause.
