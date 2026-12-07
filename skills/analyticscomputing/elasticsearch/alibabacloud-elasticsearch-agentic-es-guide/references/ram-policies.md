# RAM Least-Privilege Policies

This document declares the minimal Alibaba Cloud RAM permission scope (`required_permissions`) required when the user authorizes control-plane operations for `alibabacloud-elasticsearch-agentic-es-guide`. It follows the principle of least privilege and prohibits wildcard permissions. Read-only data modeling advice, capability whitelist lookups, and business code migration analysis require no Alibaba Cloud RAM permissions.

## Table of Contents

- [Control-Plane Minimal Permissions (required_permissions)](#control-plane-minimal-permissions-required_permissions)
  - [Read-Only Query Permissions](#read-only-query-permissions)
  - [Application Creation Permission (Mutating)](#application-creation-permission-mutating)
- [Policy Usage Guidelines](#policy-usage-guidelines)
- [Permission Layering Across Control Plane, Data Plane, and Business Backend](#permission-layering-across-control-plane-data-plane-and-business-backend)

## Control-Plane Minimal Permissions (required_permissions)

The following list enumerates each `agentices` control-plane API action referenced by this skill (API version `2026-10-15`). Read-only inspection tasks must not request creation or mutation permissions:

### Read-Only Query Permissions

- `agentices:DescribeRegions` — List available regions.
- `agentices:ListApps` — List Agentic ES applications under the current account in the target region (`GET /openapi/agentic-es/instances`).
- `agentices:GetApp` — Retrieve application details, status, network settings, and access endpoints (`GET /openapi/agentic-es/instances/{appId}`).

### Application Creation Permission (Mutating)

Grant additionally only when the user explicitly authorizes server-side validation (`--dry-run true`) or formal application creation:

- `agentices:CreateApp` — Create an Agentic ES application or run server-side creation validation (`POST /openapi/agentic-es/instances`).

> **Scope Note**: The action names above match the current `agentices` control-plane operations as a least-privilege reference. For generally available system policy names, exact RAM action spellings, and resource ARN definitions, refer to official Alibaba Cloud documentation and console releases. Never grant wildcard actions (such as service-wide or full-account wildcards).

## Policy Usage Guidelines

1. **Separate read-only and mutating roles**: Use only read-only permissions for routine inspection, duplicate-name checks, and readiness verification; use write permissions only when executing an approved creation or network update plan.
2. **Never auto-modify IAM or shared CLI profiles**: This skill never creates RAM users, attaches RAM policies automatically, or edits local shared Aliyun CLI profiles.
3. **Minimal troubleshooting on `AccessDenied`**: Preserve the actual `RequestId`, verify the active CLI profile identity, target region, and control-plane endpoint, and add only the specific missing action rather than falling back to wildcard policies.

## Permission Layering Across Control Plane, Data Plane, and Business Backend

1. **Control-plane RAM permissions**: Govern only Alibaba Cloud `agentices` control-plane OpenAPI calls (listing, inspecting, and creating apps) and do not grant read/write access to Collections or documents inside an application.
2. **Application data-plane credentials**: Creating Collections, indexing, searching, prewarming, and Copy Slice use the application's dedicated unified Endpoint, IP whitelist, and application credentials (username and password), obtained from the console or live `GetApp` readback.
3. **Multi-tenant backend authorization**: Agentic ES provides application-level credential isolation; **Slice only organizes data and scopes requests and does not enforce Slice-level RBAC**. Multi-tenant backends must authorize target Slices from trusted user login identity before issuing data-plane requests, and must never expose application credentials or RAM AccessKeys to end users.
4. **Credential hygiene**: Supply credentials only via the Aliyun CLI credential store or secure environment channels; never expose keys, tokens, or passwords in chat messages, shell history, logs, or rendered outputs.
