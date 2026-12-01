# Customer-executed authorization walkthrough

Everything below is performed **by the customer in the console**. This skill
never invokes a write operation and never writes out commands or scripts for
role changes; it only produces these numbered steps, the risk notice, and the
verification loop.

## Path A - preferred: trigger the authorization prompt inside the product

Use this whenever the error blocked a concrete product action (adding a
domain, paying an order, enabling a feature, creating a cluster).

1. Return to the exact page where the error appeared. If the session feels
   stale, close the tab and reopen the product console (one real case needed
   a full page restart before the prompt appeared).
2. Re-run the blocked action (submit the order again, click the feature
   button again, start the wizard again).
3. When the page shows an authorization prompt naming the service role (for
   example "service-linked role ... will be created"), read the role name it
   mentions and click **Authorize / Create** to confirm.
   - If the order page itself links an "go to authorize" anchor (common on
     purchase pages when an SLR is missing), open that link, confirm the
     authorization, then return to the order and pay again.
4. If the prompt says a prerequisite service is not activated yet (for
   example the RAM service), follow the page's activation prompt first, then
   retry step 2. (Verified effective one-liner from a real exchange: if the
   RAM service is not activated, activate it, continue, and enable every
   service the prompts ask for.)
5. Verify: re-run the original action; the same error code must no longer
   appear. See `references/service-linked-role-guide__verification-checklist.md`.

## Path B - fallback: create the role in the RAM console

Only when no on-page prompt appears. Two verified cautions apply:

- Manually creating a role with the expected name did **not** fix the
  original failure in a documented case - the in-product prompt (Path A) is
  what worked. Keep expectations aligned.
- Several documented menu paths no longer match the live UI; a customer in
  the source evidence explicitly could not find the documented role-type
  options. If the console shows different option names than listed below,
  stop and paste the actual option names before continuing.

Steps (subject to live-UI drift):

1. Open https://ram.console.aliyun.com/roles while signed in with an identity
   that can manage roles. If the console cannot be entered at all (for
   example an account-state gate such as unfinished verification),
   self-service is blocked: use the official manual support channel; nobody
   should act on the customer's account on their behalf.
2. Choose to create a role for a trusted Alibaba Cloud service.
3. Select the service that owns the role (see `references/service-linked-role-guide__slr-catalog.md`;
   for unknown roles read the owning service off the error's role name or
   the RAM role detail page's trusted-service field).
4. Complete the creation, then go back and retry the original product action.

## Before removing a role (mis-created or unwanted)

Deletion is irreversible in effect (the dependent feature starts failing
again) and must be done by the customer. Required sequence:

1. State the risk notice to the customer and get an explicit confirmation
   that they understood it:
   > After deletion, every product feature that relies on this role will fail
   > at its next call and must be re-authorized. This skill cannot remove it
   > for you, and platform support will not perform the removal in your
   > account either.
2. Point them to the official per-role management document (see
   `references/service-linked-role-guide__slr-catalog.md`) for the exact console steps, where one exists.
3. Where the document is marked **pending**, tell them plainly that the
   official lifecycle document was not verified in this skill's knowledge set
   and should be located via the RAM console role detail page before acting.
4. Verify afterwards: the role no longer appears in the RAM role list, and
   the customer understands the feature that used it now needs re-authorization.

## Sub-account operators

If the person attempting Path A/B is a RAM sub-account and the console says
*the operator* lacks permission, that is a sub-account policy problem, not a
missing service-linked role. Route to `references/service-linked-role-guide__handoff-matrix.md`
(RAM sub-account policy area) with the verbatim permission error.
