# A credential or an instance is flagged as misused

Two shapes of the same class of ticket: an AccessKey pair leaked into public code or
into a ticket, and an instance reported as the source of abuse traffic. Both are
containment problems, and the order of operations matters more than any single step.

## 1. Absolute rules

- **Never ask for, accept, read or record a credential.** No AccessKey secret, no
  STS token, no panel, console, server or database password. If a customer pastes
  one into the conversation, treat it as a live leak: the pair is now public to this
  channel and must be rotated, and the secret is never repeated back or written into
  a summary.
- **Every step that changes state is a manual console action performed by the
  customer.** Disabling a key, deleting a key, creating a replacement, attaching an
  MFA device, closing an instance, blocking an address, buying a clean-up service -
  all of it is guided, none of it is issued. This skill holds six read actions and
  nothing else ([ram-policies.md](ram-policies.md)).
- **Snapshot before any containment that can destroy data.** If a clean-up or a
  rebuild is on the table, the snapshot exists first, and the irreversibility
  statement is given before the customer clicks, not after
  ([image-import-export-copy.md](image-import-export-copy.md)).

## 2. Containment order for a leaked key

1. **Identify whose key it is.** `python3 scripts/axes/openapi_integration_guide/sts_token.py` reports the account
   and principal the *currently configured* credential belongs to, via
   `sts:GetCallerIdentity`, and prints no credential material. That settles whether
   the leak is on the main account, a RAM user, or a role session.
2. **Disable, do not delete.** Disabling in the RAM console stops the abuse path
   immediately and keeps the audit trail. Deletion comes later, once nothing still
   uses it, and it is irreversible for any system that hardcoded it.
3. **Create the replacement, then rotate the consumers.** A new pair is created with
   least privilege, and the old pair is deleted only after the running workloads are
   moved. Long-lived pairs on an instance are the root cause in most of these
   tickets: the durable fix is a RAM role attached to the instance, so no key sits on
   disk ([oss-mount-endpoint.md](oss-mount-endpoint.md)).
4. **Enable MFA on every interactive account that can create a key**, and stop
   using the main account's pair for API calls at all.
5. **Look for what the key did.** Event history is queried in the ActionTrail
   console by time window and by the user name. Where the account has no ActionTrail
   retention, the events may simply not exist - say so rather than concluding that
   nothing happened, because "no evidence of access" and "no access happened" are
   different statements.
6. **Check the security centre for alerts** on the affected resources, and let the
   product's own guidance drive remediation. This skill does not interpret
   antivirus-level findings.
7. **Close the network path if the abuse is traffic-shaped** - block the source or
   destination address in the security group, which is a console change the customer
   makes, and the exact group ids to change are printed by the context script.

Balance and refund questions that follow an abuse bill are a commercial process:
state the facts, then route to a support ticket.

## 3. An instance reported as attacking others

Establish, in order, what is true and what is not yet known:

- Which instance, which region, which addresses - public, private and any
  elasticity address. `collect_integration_context.py` prints exactly what the read
  returned and names what it did not return, because the field set differs by
  network type; it never infers an address.
- Whether the guest is reachable at all, which is a channel question, not a verdict.
- What the guest itself reports: listening ports, and the processes owning them, from
  one checklist command at a time
  ([guest-evidence-commands.md](guest-evidence-commands.md)).
- Whether the abuse signature matches a service the customer knowingly runs. A
  customer who turned a mail or proxy box into an unwitting open relay is a
  configuration conversation, not an incident.

Containment - stopping, isolating, rebuilding - is decided by the customer in the
console. The recommendation is always: snapshot first, then act, and a rebuilt
instance is created from a known-good image rather than cleaned in place, because a
compromised system cannot be proven clean.

## 4. Symptom to cause, compressed

| Symptom | First cause to test | Read that decides |
|---|---|---|
| API calls with my key from an unfamiliar IP | The pair leaked into public code or a client build | The event history filtered on that user, and the owning account from `GetCallerIdentity` |
| `InvalidAccessKeyId` after I rotated | Some consumer still holds the old pair | The consumer configuration, not the policy |
| STS call rejected with an expiry complaint | A temporary credential aged out; not a compromise | The credential's own validity, which the customer checks |
| Unknown process listening in the guest | The host is doing something the customer did not authorise | the listening-ports checklist entry |
| Abuse notice about outbound traffic | An open proxy, an unpatched service, or a leaked key used to open instances | Guest readings plus the instance inventory in every region, not just the home one |
| A resource the customer never created | Credentials with create rights in use elsewhere | Event history in every region, including regions the customer does not use |

## 5. What stays outside this skill

RAM user and key administration, MFA enrolment, ActionTrail retention settings,
security-centre remediation, instance stop and release, address blocking, refunds and
any legal or compliance correspondence. The skill's contribution is the order, the
two identity reads, the printed object ids, and the refusal to touch a credential.
