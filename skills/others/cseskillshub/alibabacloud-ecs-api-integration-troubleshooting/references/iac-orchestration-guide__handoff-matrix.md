# Hand-off matrix

Of the eleven tickets in this tier, four arrived carrying a symptom that does not belong to the
orchestration axis at all. Recognising those quickly is part of the deliverable: a wrong-tier ticket
costs the customer a queue, and this tier cannot finish them anyway.

Tier names below are **candidates reconstructed from evidence**; the batch's official neighbour list
was not available when this file was written, so replace each name with the formal tier id before
this text is reused outside the skill.

## Recognition and exit

| Candidate tier | Recognise it when | Exit for this skill | Evidence in the source tickets |
| --- | --- | --- | --- |
| Instance remote connection (Workbench web, SSH client, VNC) | the authorization checks come back clean and the connection still fails, or the failing client is a third-party SSH/editor tool | state the read-only conclusions taken, then hand off; do not iterate on policies | 000B9REBZC: an editor's built-in SSH could not connect while the local terminal could; port 22 and password authentication were verified healthy and it was judged a client-side cache or compatibility issue |
| In-guest execution / Cloud Assistant tier | the answer requires readings from inside the guest: memory, disk, processes, application logs, whether a configuration took effect | ask the customer to run the read-only command themselves and paste the output, or hand off | 000F4RRCM8: site slowness traced to an application endpoint holding memory, found only by working inside the server; 00057RBYBC: a global npm command not found because the PATH lacked the npm prefix directory |
| ICP filing / domain / content safety | filing status, a fraud or phishing marker, violating content, frozen objects | hand off with what was read; make no diagnosis | 00057R9TUC: a filed domain flagged as fraudulent by a browser, and an OSS object holding violating content frozen for rectification |
| Commercial, purchase and instance-type change | buying or swapping to a special type, stock negotiation, reservations | read-only availability answer plus the four-state list, then hand off the procurement | 00057RBFEC: bare-metal type not listed; the sales conversation went to a sales manager |
| Billing account self-service | balance top-up, releasing a pay-as-you-go threshold | explain the threshold and name the console page; the customer acts | 000AWRRNWJ: a pay-as-you-go disk refused below the balance threshold, and the threshold cannot be adjusted by request |

## The one thing never to write

Never claim, imply, or plan around this skill running anything inside an instance. In ticket
000F4RRCM8 a human engineer did log into the server and take the readings that produced the answer;
this tier's boundary does not allow that, so the honest output is a customer self-check request or a
hand-off - not a report that reads as though the diagnosis had been completed.

The same rule covers the customer's side of the boundary: no claim that a policy was attached, a
Terraform file edited, a top-up made, or an order placed on their behalf.

## Hand-off text template

Fill the brackets from the report this skill produced; keep the read-only conclusions and drop
anything that was not actually read.

```
Scope: this issue belongs to the <candidate tier> area.
Already completed here (read-only only):
  - effective identity of the credential in use: <principal from preflight>
  - resource facts: <instance / zone / vSwitch / security group / resource group, or "not requested">
  - error attribution: <denial layer or parameter finding, with the RequestId quoted by the customer>
Conclusion: <one line, only what the evidence supports>.
Still needed, and outside this tier's boundary: <in-guest readings / connection-side testing /
filing or content review / procurement coordination / account top-up>.
Please continue through <console or ticket entry> using the description above.
```

## Customer-run read-only checks to offer instead

Offering these keeps the customer moving while a hand-off is in flight. They are instructions for the
customer to run in their own session and paste back - this skill never runs them, and never runs
anything that changes state.

| Question the customer has | Read-only check to ask for | What the output shows |
| --- | --- | --- |
| "is the disk full?" | a filesystem usage reading from the guest | whether capacity is the cause at all |
| "is memory the problem?" | a memory usage reading from the guest | pressure versus an application-level hold |
| "why is the command not found?" | the PATH value plus the package prefix location | a shell configuration problem, not a cloud problem |
| "is the service listening?" | a socket listing from the guest | listener presence, which no cloud API can see |
| "did my change take effect?" | the version or configuration read-back from the guest | effectiveness, which this tier can only confirm for cloud-visible state |
