# RAM permissions

## required_permissions

Grant only the actions needed for the selected workflow and scope them to the confirmed EIAM instance wherever the service supports resource-level authorization. Do not attach this entire inventory automatically.

`eiam:ListCloudAccounts` — list-cloud-accounts.

`eiam:GetCloudAccount` — get-cloud-account.

`eiam:ActivateCloudAccountPrivilege` — activate-cloud-account-privilege.

`eiam:DisableCloudAccountPrivilege` — disable-cloud-account-privilege.

`eiam:DeactivateCloudAccountPrivilege` — deactivate-cloud-account-privilege.

`eiam:RunInventorySynchronizationJob` — run-inventory-synchronization-job.

`eiam:GetInventorySynchronizationJob` — get-inventory-synchronization-job.

`eiam:ListCloudAccountResources` — list-cloud-account-resources.

`eiam:ListCloudAccountResourcesForCloudPermissionTemplate` — list-cloud-account-resources-for-cloud-permission-template.

`eiam:CreateCloudPermissionTemplate` — create-cloud-permission-template.

`eiam:GetCloudPermissionTemplate` — get-cloud-permission-template.

`eiam:ListCloudPermissionTemplates` — list-cloud-permission-templates.

`eiam:UpdateCloudPermissionTemplate` — update-cloud-permission-template.

`eiam:DisableCloudPermissionTemplate` — disable-cloud-permission-template.

`eiam:EnableCloudPermissionTemplate` — enable-cloud-permission-template.

`eiam:DeleteCloudPermissionTemplate` — delete-cloud-permission-template.

`eiam:CreateAuthorizationRule` — create-authorization-rule.

`eiam:GetAuthorizationRule` — get-authorization-rule.

`eiam:ListAuthorizationRules` — list-authorization-rules.

`eiam:AddUserToAuthorizationRule` — add-user-to-authorization-rule.

`eiam:AddGroupToAuthorizationRule` — add-group-to-authorization-rule.

`eiam:AddApplicationToAuthorizationRule` — add-application-to-authorization-rule.

`eiam:UpdateAuthorizationRuleUserAttachment` — update-authorization-rule-user-attachment.

`eiam:UpdateAuthorizationRuleGroupAttachment` — update-authorization-rule-group-attachment.

`eiam:CreateAuthorizationResource` — create-authorization-resource.

`eiam:ListAuthorizationResources` — list-authorization-resources.

`eiam:ListUsersForAuthorizationRule` — list-users-for-authorization-rule.

`eiam:ListGroupsForAuthorizationRule` — list-groups-for-authorization-rule.

`eiam:ListApplicationsForAuthorizationRule` — list-applications-for-authorization-rule.

`eiam:ListAuthorizationRulesForUser` — list-authorization-rules-for-user.

`eiam:ListUsers` — list-users.

`eiam:ListGroups` — list-groups.

`eiam:ListApplications` — list-applications.

`eiam:ListOrganizationalUnits` — list-organizational-units.

`eiam:GetRootOrganizationalUnit` — get-root-organizational-unit.

`eiam:ListOrganizationalUnitParents` — list-organizational-unit-parents.

`eiam:DeleteAuthorizationResource` — delete-authorization-resource.

`eiam:RemoveUserFromAuthorizationRule` — remove-user-from-authorization-rule.

`eiam:RemoveGroupFromAuthorizationRule` — remove-group-from-authorization-rule.

`eiam:RemoveApplicationFromAuthorizationRule` — remove-application-from-authorization-rule.

`eiam:DisableAuthorizationRule` — disable-authorization-rule.

`eiam:DeleteAuthorizationRule` — delete-authorization-rule.

`eiam:ListCloudAccountRoles` — list-cloud-account-roles.

`eiam:GetCloudAccountRole` — get-cloud-account-role.

## Identity verification and workflow boundaries

`sts:GetCallerIdentity` — verify the configured management identity.

Synchronized-policy selection and template acceptance use the EIAM management profile and the EIAM actions above. Verify template initialization and all policy-resource binding pages through EIAM. EIAM readback establishes template acceptance within this workflow.

The lifecycle ends at PAM dehosting. Account deregistration and standalone custom-role cleanup are outside this skill; no permissions for those operations are required. Retain account registrations and custom roles during normal execution, failure recovery and evaluation cleanup.

Cloud-account onboarding, provider configuration and auxiliary health-check permissions belong to the installed alibabacloud-idaas-cloud-identity-setup dependency. Read its permission manifest before that workflow. Do not infer or grant unverified auxiliary API permissions from their names. AWS/Tencent provider permissions and execution are dependency/provider-specific and require separate fixtures; an Alibaba Cloud role does not authorize them.

Evaluation-only instance/user/group/application/OU provisioning and teardown are test-fixture permissions, not customer workflow grants. Never grant wildcard Actions or use administrator access to repair an ambiguous request.
