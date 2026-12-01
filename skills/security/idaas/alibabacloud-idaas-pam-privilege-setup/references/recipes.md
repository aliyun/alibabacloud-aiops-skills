# CLI recipes

Verified 2026-11-13 with aliyun CLI 3.5.3 and EIAM plugin 0.9.12.
Confirm the target region, instance and management profile before replacing
placeholders. Use lowercase hyphenated commands and flags for plugin operations.
Keep canonical OpenAPI field names in JSON. Resolve all placeholders.

```bash
# Run from the installed skill directory, after confirming the target scope.
PAM_SKILL_DIR="$PWD"
if [ "${SKILL_SESSION_ID+x}" != x ]; then
  SKILL_SESSION_ID="$(python3 -c 'import uuid; print(uuid.uuid4().hex)')" || exit 1
fi
export SKILL_SESSION_ID
PAM_SKILL_UA="$(python3 "$PAM_SKILL_DIR/scripts/skill_ua.py")" || exit 1
export PAM_SKILL_DIR PAM_SKILL_UA
EIAM_REGION='<region>'
EIAM_INSTANCE_ID='<instance-id>'
EIAM_PROFILE='<management-profile>'
E() {
  python3 "$PAM_SKILL_DIR/scripts/skill_ua.py" -- \
    aliyun eiam "$@" --region "$EIAM_REGION" \
    --instance-id "$EIAM_INSTANCE_ID" --profile "$EIAM_PROFILE"
}
TOK() { python3 -c 'import uuid; print(uuid.uuid4())'; }
```

The function works in Bash and zsh without string-prefix expansion. The CLI
resolves the official service endpoint from the confirmed region; internal
daily/test gateways are not onboarding inputs. Local OAuth/AccessKey authorization
and the narrow auxiliary-API exception are described in SKILL.md. Keys are entered
interactively on the user's computer, never in chat. Generate a token per new
operation and reuse that token when retrying the same operation.

The guarded launcher rereads its runtime version metadata and validates the
unchanged SKILL_SESSION_ID before each API call, then appends `--user-agent "$PAM_SKILL_UA"`
using the current manifest-derived value. The UA format is
`AlibabaCloud-Agent-Skills/alibabacloud-idaas-pam-privilege-setup/{session-id} skill-version/{manifest-version}`.
Initialization failure stops execution; never fall through to a raw CLI command.
Use the same launcher for STS identity calls, other approved Alibaba Cloud API
commands and the narrowly allowed auxiliary transport. Do not create a new session
ID per command or copy the onboarding dependency's skill name/version.

## 1. Activate hosting

Find the registration in the confirmed instance by the target account's external ID.

```bash
E list-cloud-accounts \
  --filter '[{"Name":"CloudAccountExternalId","Value":["<target-external-account-id>"]}]' \
  --max-results 100
```

Read every returned page with the same filter and `--next-token`. Verify the
external ID and provider on the matching record. A unique match supplies the
actual CloudAccountId. If the complete result is empty, follow the onboarding
dependency check. Resolve multiple matches before acting on a registration.

```bash
E activate-cloud-account-privilege \
  --cloud-account-id <cloud-account-id> --client-token "$(TOK)"
E get-cloud-account --cloud-account-id <cloud-account-id>
```

Wait for PrivilegeHostingState=hosting_completed, CloudAccountHealth=healthy and
PrivilegeStatus=enabled. Health alone does not prove hosting activation.
Read the system-role health where required by the onboarding workflow.

## 2. First policy synchronization

Check the complete account inventory before starting a job:

```bash
E list-cloud-account-resources --cloud-account-id <cloud-account-id> --max-results 100
```

Follow every returned NextToken with `--next-token`. Keep the query free of
name filters so a filtered empty page cannot trigger unnecessary synchronization.
Once every page confirms the account has no resources, run:

```bash
E run-inventory-synchronization-job \
  --inventory-source-id isrc_system_default --inventory-types '["ram_policy"]'
E get-inventory-synchronization-job --inventory-synchronization-job-id <returned-job-id>
```

Poll the returned job until Status=success, then repeat the complete
`list-cloud-account-resources` query to verify policies were imported.
Use the actual returned resource IDs. The run command does not accept client-token.

## 3. Create a permission template

Settle usage (user/application), then list synchronized policies for the target
account. Select an approved CloudAccountResourceId from the real results. If no
suitable policy exists, refine the search or pause template creation until an
approved policy is available in the EIAM inventory.

Only after policies are bindable, ask applicant scope and exact subjects,
disambiguate them, then confirm the template name and optional description.
Recommend English names and allow custom input; retain names already supplied.
Do not ask for applicant group names before policies are settled.
Default AllowRequest to true. Ask about direct grants only after creation and
verification; retain any grant details already supplied for that later stage.

```bash
E create-cloud-permission-template \
  --cloud-account-id <cloud-account-id> \
  --cloud-permission-template-name <chosen-name> \
  --cloud-permission-template-usage-type <user-or-application> \
  --description "<description>" \
  --allow-request true \
  --applicable-scope '{"ScopeType":"custom","UserIds":["<user-id>"]}' \
  --cloud-account-resources '[{"CloudAccountResourceId":"<resource-id>"}]' \
  --client-token "$(TOK)"
E get-cloud-permission-template \
  --cloud-account-id <cloud-account-id> --cloud-permission-template-id <returned-template-id>
E list-cloud-account-resources-for-cloud-permission-template \
  --cloud-account-id <cloud-account-id> --cloud-permission-template-id <returned-template-id> --max-results 100
# Continue with --next-token until no NextToken remains.
```

For global scope use `{"ScopeType":"global"}` without subject IDs.
For custom OU scope use
`{"ScopeType":"custom","OrganizationalUnitIds":["<selected-ou-id>"]}`.
User and group arrays are UserIds and GroupIds. Read back usage, scope,
Status=enabled and PermissionEntityId (`carole_...`). Poll while initializing;
on init_failed preserve CloudPermissionTemplateInitResult and stop. Compare all
returned binding IDs with the approved policy resource IDs. This is EIAM-side
acceptance and requires only the management profile.

## 3.1. Update a template without clearing retained fields

```bash
E list-cloud-account-resources-for-cloud-permission-template \
  --cloud-account-id <cloud-account-id> --cloud-permission-template-id <template-id> --max-results 100
# Continue with --next-token until no NextToken remains.
E update-cloud-permission-template \
  --cloud-account-id <cloud-account-id> --cloud-permission-template-id <template-id> \
  --cloud-permission-template-name <current-or-approved-name> --description "<description>" \
  --allow-request <current-or-approved-boolean> \
  --applicable-scope '{"ScopeType":"custom","OrganizationalUnitIds":["<selected-ou-id>"]}' \
  --cloud-account-resources '[{"CloudAccountResourceId":"<retained-or-added-resource-id>"}]' \
  --client-token "$(TOK)"
E get-cloud-permission-template \
  --cloud-account-id <cloud-account-id> --cloud-permission-template-id <template-id>
E list-cloud-account-resources-for-cloud-permission-template \
  --cloud-account-id <cloud-account-id> --cloud-permission-template-id <template-id> --max-results 100
# Continue with --next-token until no NextToken remains.
```

Read every existing policy page before constructing the full update. The shown
one-item policy array and OU scope are examples, not instructions to discard other
policies or replace the current scope. Preserve every field the user did not
change: name, description, AllowRequest, policy list and scope. Get does not
return CloudAccountResources; paginate the association query before and after
update and compare the complete returned binding set with the approved update.
Verify template initialization through EIAM readback as above. All template detail/mutation commands
require cloud-account-id.

## 3.2. Disable and enable

Explain and confirm the immediate impact before disable: existing rules and
subjects remain, but even valid members cannot obtain privileges through this
template. Enabling restores availability.

```bash
E disable-cloud-permission-template \
  --cloud-account-id <cloud-account-id> --cloud-permission-template-id <template-id>
E get-cloud-permission-template \
  --cloud-account-id <cloud-account-id> --cloud-permission-template-id <template-id>
# Require Status=disabled before a separately requested enable.
E enable-cloud-permission-template \
  --cloud-account-id <cloud-account-id> --cloud-permission-template-id <template-id>
E get-cloud-permission-template \
  --cloud-account-id <cloud-account-id> --cloud-permission-template-id <template-id>
# Require Status=enabled.
```

## 3.3. Delete a template by its actual status

After approval, an enabled template must be disabled and read back as disabled
before deletion. For every other status, skip disable and delete directly.
In particular, do not disable init_failed: that operation can return StatusInvalid.

```bash
# Only for a template whose current status is enabled:
E disable-cloud-permission-template \
  --cloud-account-id <cloud-account-id> --cloud-permission-template-id <template-id>
E get-cloud-permission-template \
  --cloud-account-id <cloud-account-id> --cloud-permission-template-id <template-id>
# For that branch require disabled; originally non-enabled templates skip those commands.
E delete-cloud-permission-template \
  --cloud-account-id <cloud-account-id> --cloud-permission-template-id <template-id>
E get-cloud-permission-template \
  --cloud-account-id <cloud-account-id> --cloud-permission-template-id <template-id>
```

Require ResourceNotFound.CloudPermissionTemplate (404). Authentication/network
failure is not absence. Deletion removes template-to-rule bindings (`arres_...`)
while leaving rule objects intact. The confirmation concerns the template only:
do not offer rule deletion or manually run section 7 as part of template deletion.

## 4. Direct authorization: rule, subject, template binding

Read the template's CloudPermissionTemplateUsageType before presenting subjects.
Human templates support OU/group/user; application templates support applications
only. Use the corresponding OU association API rather than expanding an OU
into individual users. The example below is for a human user.

The request field is SubjectType, supplied with `--subject-type`.
AuthorizationRuleSubjectType is a response field. EIAM 0.9.12 supports this flag.
Set it explicitly, read back the matching type, then attach subjects and bind
the template. Do not attach an application to a default user rule.

```bash
E create-authorization-rule \
  --project-id iprj_system_default \
  --authorization-rule-name <chosen-unique-name> \
  --authorization-rule-scenario-label privileged_cloud_account \
  --authorization-resource-scope custom --subject-type user \
  --description "<description>" --client-token "$(TOK)"
E get-authorization-rule --authorization-rule-id <returned-rule-id>

# After the user chooses a finite duration; this example uses one day.
NOW=$(python3 -c 'import time; print(int(time.time()*1000))')
END=$((NOW+86400000))
E add-user-to-authorization-rule \
  --authorization-rule-id <rule-id> --user-id <selected-user-id> \
  --validity-type time_bound --validity-period "{\"StartTime\":$NOW,\"EndTime\":$END}" \
  --client-token "$(TOK)"

E create-authorization-resource \
  --authorization-rule-id <rule-id> \
  --authorization-resource-entity-type cloud_permission_template \
  --authorization-resource-entity-id <template-id> \
  --client-token "$(TOK)"
```

For a group, use `add-group-to-authorization-rule` and group-id instead of user-id.
Change the finite duration with `update-authorization-rule-user-attachment` or
`update-authorization-rule-group-attachment`, according to command help.

For M2M, create the rule with subject-type application, verify
AuthorizationRuleSubjectType=application, then use
`add-application-to-authorization-rule --application-id <application-id>`.
Offer permanent / 3 years / 1 year / custom. Permanent uses
`--validity-type permanent` without validity-period. Finite access uses time_bound
and millisecond start/end; compute calendar-year choices from execution time and
read back validity. Do not offer the human hour menu or default to permanent.
For humans offer finite durations only: 1/4/8 hours, 1 day, 7 days or custom.

## 5. Verify using the console's rule filter

```bash
E list-authorization-rules --max-results 100 \
  --filter '[{"Name":"AuthorizationRuleScenarioLabel","Value":["privileged_cloud_account"]}]'
E list-users-for-authorization-rule --authorization-rule-id <rule-id>
E list-authorization-resources --authorization-rule-id <rule-id>
E list-authorization-rules-for-user --user-id <user-id>
# Use list-groups-for-authorization-rule or list-applications-for-authorization-rule
# for the corresponding selected subject type.
```

Read every page when pagination is present. Check actual subject IDs, validity
type/period and binding to the template ID. ScenarioLabel must be set at creation;
update cannot add the missing label to make a rule appear in the PAM console.

## 6. Search subjects and resolve duplicate OU names

```bash
E list-users --username-starts-with <keyword>
E list-groups --group-name-starts-with <keyword>
# list-groups does not accept max-results.
E list-organizational-units --organizational-unit-name <exact-name>
E list-organizational-units --organizational-unit-name-starts-with <prefix> --page-size 100
E list-organizational-units --parent-id <parent-ou-id> --page-size 100
E get-root-organizational-unit
E list-organizational-unit-parents --organizational-unit-id <ou-id>
```

UsernameStartsWith and DisplayNameStartsWith are prefix filters. OU exact-name
search spans the whole tree; read every page. Parent expansion alone can miss
new nodes and same-name nodes in other subtrees. OU responses do not include
HasChildren. For duplicates, query ancestor chains, display full paths and obtain
the user's choice; never choose the first. The root OU represents the whole
organization; global template applicant scope represents everyone.

## 7. Explicit rule cleanup

Run only for a separately requested/approved rule cleanup. Template deletion
and dehosting do not authorize deletion of rule objects.

```bash
E delete-authorization-resource --authorization-rule-id <rule-id> --authorization-resource-id <binding-id>
E remove-user-from-authorization-rule --authorization-rule-id <rule-id> --user-id <user-id>
E disable-authorization-rule --authorization-rule-id <rule-id> --client-token "$(TOK)"
E delete-authorization-rule --authorization-rule-id <rule-id>
```

For group/application attachments use their corresponding remove operations.
Verify the resulting attachments, bindings and rule absence.
Do not add client-token to delete-authorization-resource,
remove-user-from-authorization-rule or delete-authorization-rule.

## 8. Dehost without activating or creating resources

First locate the account and list **all pages** of templates without usage,
sharing-mode or creator filters:

```bash
E get-cloud-account --cloud-account-id <cloud-account-id>
E list-cloud-permission-templates --cloud-account-id <cloud-account-id> --max-results 100
```

Show actual environment/instance/UID/account ID, every template name/ID, the full
plan and the three numbered impacts in SKILL.md. One confirmation covers the
listed operations; an unlisted template needs a refreshed plan. With no templates,
state that there are none instead of presenting invented deletion risks.

```bash
# Only if privilege is enabled:
E disable-cloud-account-privilege \
  --cloud-account-id <cloud-account-id> --client-token "$(TOK)"
E get-cloud-account --cloud-account-id <cloud-account-id>
# Require PrivilegeStatus=disabled; skip disable if already disabled.

# For each approved enabled template only:
E disable-cloud-permission-template \
  --cloud-account-id <cloud-account-id> --cloud-permission-template-id <template-id>
E get-cloud-permission-template \
  --cloud-account-id <cloud-account-id> --cloud-permission-template-id <template-id>
# Require disabled; originally non-enabled templates skip that disable/readback pair.
E delete-cloud-permission-template \
  --cloud-account-id <cloud-account-id> --cloud-permission-template-id <template-id>
E get-cloud-permission-template \
  --cloud-account-id <cloud-account-id> --cloud-permission-template-id <template-id>
# Require explicit ResourceNotFound for each deleted template.
E list-cloud-permission-templates --cloud-account-id <cloud-account-id> --max-results 100
# Complete all pages; require empty. Stop for any unplanned template.

# Only after privilege is disabled and templates are empty:
E deactivate-cloud-account-privilege \
  --cloud-account-id <cloud-account-id> --client-token "$(TOK)"
E get-cloud-account --cloud-account-id <cloud-account-id>
```

Require PrivilegeHostingState=hosting_unmanaged and report PrivilegeStatus only
if actually returned. A RequestId alone is not completion. For a transition,
read at most six times, five seconds apart, without resubmitting deactivate.

Historical daily-environment verification on 2026-11-12 followed this order and
returned hosting_unmanaged; that response omitted PrivilegeStatus. The
PrivilegeNotDisabled and HasCloudPermissionTemplate preconditions were reproduced.
This is historical evidence, not a new evaluation result. Do not promise immediate
invalidation of already issued STS credentials.

On failure, stop subsequent writes, report completed changes and current states,
and retain the error. Do not perform unplanned cleanup or automatic rollback.
Retain rule objects, account registrations, standalone custom roles and remote
RAM/SAML/OIDC resources. Finish by reading the same CloudAccountId and external UID
with hosting_unmanaged. Account deregistration and standalone role cleanup belong
to a separate administration workflow and are not supported here.

## Error-to-action reference

| Error | Required action |
| --- | --- |
| UnsupportedHTTPMethod (403) | Verify plugin/version/command. The plugin chooses HTTP method; do not append legacy method flags. |
| MissingProjectId | Supply project-id iprj_system_default. |
| ResourceDuplicated.AuthorizationRuleName | Offer a new name or custom input; never delete an existing rule to resolve it. |
| OperationDenied.AuthorizationRuleNotDisabled | Disable the approved rule before deleting it. |
| OperationDenied.CloudPermissionTemplate.StatusInvalid | Read current status; enabled requires disable/readback before delete, other statuses delete directly. Preserve a rejected delete's actual error. |
| OperationDenied.CloudAccount.PrivilegeNotDisabled | Disable account privilege and read disabled before dehosting. |
| OperationDenied.CloudAccount.HasCloudPermissionTemplate | Read all templates, process the approved list by status, then verify all pages are empty. |
| ResourceNotFound.CloudAccountResource | Check the full returned ID for truncation before changing the target. |
| InvalidAction.NotFound | Verify API availability; use a verified equivalent or the documented default project constant, never invent an API. |
| InvalidToken / expired token / 401 | Reauthorize the matching local profile through OAuth before an authorized retry. |
