# Workbench CLI login refusals

Source: ticket 00047S8XXN. A customer connected to a Linux instance with the Workbench CLI, was
refused with a `NoPasswordLogin` result, entered the root password again, and was refused again. The
ticket did not close: it was escalated to a specialist engineer and a new offline ticket was opened.
Everything below is the part of that flow that stays inside this tier's boundary.

## The point that resolves the confusion

There are **two independent credential chains**, and the customer is almost always looking at the
wrong one when this error appears:

| Chain | What it authenticates | Where it is configured |
| --- | --- | --- |
| OS credential | the guest account: root or a normal user, by password or key pair | inside the instance's guest OS, plus the instance credential settings |
| cloud API credential | the RAM user or role that signs OpenAPI calls | the `aliyun` CLI profile / AccessKey the Workbench CLI uses |

The Workbench CLI reaches the instance by **calling cloud APIs**, not by typing a password into a
terminal. A login refusal on that path means one of those calls was refused or the credential it is
signed with is wrong. Re-typing the OS password cannot fix it, which is exactly the loop the customer
in the source ticket was stuck in.

## What this skill does

1. `preflight`, so the customer can see which principal the currently configured credential maps to.
   The reported principal ARN is the object that needs the grant.
2. `analyze-authz --error-text "<the refusal>"`, which routes a `NoPasswordLogin` body onto the
   credential-chain branch and prints the guidance steps.
3. `DescribeInstances` on the target instance id when a `RegionId` is given, to confirm the instance
   exists in that region and is in a state where a session could start at all.

## What this skill says, and does not say

- It **does** say: the API chain and the OS chain are separate; the configured AccessKey's RAM user is
  the thing to inspect; and the customer should verify out-of-band that the OS login itself works.
- It **does not** name specific Workbench permission points. The permission points mentioned in the
  source ticket's root cause were never verified against an API contract for this build, so quoting
  them would be fabrication. Instead, point at the official credential-configuration document below
  and let the customer read the current list there.
- It **does not** claim a session was established, or that a permission was added.

## Steps to give the customer

1. Confirm the OS side is healthy through a path that does not use the CLI credential chain - the
   console's out-of-band session entry point. If that works, the instance is fine and the problem is
   confined to the API chain.
2. Ask the customer to run `preflight` here, or `aliyun sts get-caller-identity` themselves, and
   compare the reported principal against the RAM user they believe they are using. A mismatch here is
   the most common cause of "the policy is attached but it still fails".
3. Ask the customer to review the attached policies and their authorization scope for that RAM user,
   following [ram-authz-failure-guide.md](ram-authz-failure-guide.md).
4. Ask the customer to re-check the Workbench CLI credential configuration against the official
   document below, since the CLI may be picking up a different profile than expected.
5. Re-verify: retry the CLI login once the grant is in place. **If the login now succeeds and the
   session still does not open**, the remaining problem is a connection problem, not an authorization
   problem - see the hand-off step below.

## Hand-off

If the authorization chain is confirmed complete and the connection still fails - or if the failing
client is a third-party SSH or editor tool rather than the Workbench CLI - route it to the instance
remote-connection tier with the read-only conclusions attached; see
[handoff-matrix.md](handoff-matrix.md). Do not keep iterating on policies for a failure that has
already stopped being an authorization failure.

## Documentation to point at

URLs come from the help-search hits available for this tier. Titles are translated here for
convenience; **the page content was not re-opened while this file was written, so confirm the current
wording before quoting it to a customer.**

- Instance logon credential management -
  `https://help.aliyun.com/zh/ecs/user-guide/instance-logon-credential-management.md` - the two-chain
  explanation.
- Installing and configuring Workbench CLI credentials -
  `https://help.aliyun.com/zh/ecs/user-guide/install-and-configure-workbench-cli-credentials.md` -
  where the CLI's own credential comes from.
- Connecting to a Linux instance through the Workbench CLI -
  `https://help.aliyun.com/zh/ecs/user-guide/connect-to-an-instance-through-workbench-cli.md` - the
  prerequisites and the customer-operated entry point.
- Instance identity based authorization -
  `https://help.aliyun.com/zh/ecs/user-guide/use-instance-identities.md` - background on instance-side
  identity, for questions about how a workload proves who it is.
