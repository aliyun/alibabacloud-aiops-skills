# Windows Firewall Evidence Collection (networking-firewall)

Windows subdocument for network-connectivity; see [_index.md](_index.md) for execution rules. Assemble allowlisted read-only commands per check; validate target ports as verified integers from 1–65535 before command assembly.

Symptom entry: inbound blocked → checks 4/3; no outbound connectivity → checks 5/3; rules ineffective → checks 1/2/3/6; **ping "General failure" (or its equivalent in any language) / intermittent loss / some targets fail / issue persists with firewall disabled → prioritize check 7** (WFP is independent of the firewall service).

## Checks and Assessment

### 1. Firewall Service

Check MpsSvc status/startup type.

- Not running/Disabled → firewall service/management-plane anomaly (Warning), rule management unavailable; **WFP filtering may remain active**. Still perform check 7 for unexplained loss; do not directly claim "all filtering is disabled".

### 2. Dependency Services

Check BFE and netprofm.

- BFE not running → WFP and firewall completely unavailable (Critical); netprofm not running → profile identification affected (Warning).

### 3. Profiles and Active Networks

Check enablement/default actions for each profile and the current network category.

- All profiles disabled is acceptable in cloud environments with external protection; do not report an anomaly, and **skip rule checks 4/5**. Public is a normal default for cloud instances.
- Default outbound Block → all outbound traffic without explicit allowance is dropped (Critical).
- For deeper network-category identification issues → [networking-tcpip](networking-tcpip.md).

### 4. Inbound Rule Matching

Match enabled inbound Allow/Block rules against the target port (including ranges/comma-separated lists; scan at most 1500 rules and mark partial evidence if the cap is reached). **Collection details**: LocalPort may be an array or keyword (RPC/IPHTTPS/Teredo); normalize and match each element. Keyword rules cannot be matched by numeric port; output them separately rather than silently dropping them. Use Get-NetFirewallRule -ErrorAction SilentlyContinue to avoid no-rule errors for empty results.

- No matching Allow, or rule profile excludes the active network (e.g., Domain/Private only while current network is Public) → no effective inbound allowance (Critical).
- Matching Block → Block takes precedence over Allow (Critical; exception: IPsec authenticated bypass can override Block, uncommon in cloud VPC scenarios).
- Truncated output cannot exclude blocking. Profile Enabled does not prove port allowance; verify rules/port filters/sources.

### 5. Outbound Rules

Check default outbound actions and enabled outbound Block rules.

- Default Block → verify matching Allow rules (with check 3); overly broad Block (e.g., all TCP) → legitimate traffic blocked (Warning).

### 6. Group Policy Merging

Check WindowsFirewall policy keys and each profile's AllowLocalFirewallRules/AllowLocalIPsecRules.

- AllowLocalFirewallRules=False → local rules are not merged into effective policy (domain security policy design, not inherently a fault; ineffective locally added rules must be deployed through Group Policy).
- Group Policy default inbound Block without deployed allowances → Group Policy blocking inbound traffic (Critical); EnableFirewall/DefaultInboundAction, etc. override local settings.

### 7. WFP Packet Drops and Filter Attribution

WFP is independent of the firewall service; third-party software (antivirus/VPN/hardening) can filter through WFP. **Use actual drop events; speculation without events is prohibited.** Two collection modes: A historical snapshot (netsh wfp show netevents); B rerun immediately after reproduction (new events in the ring buffer). **First check netevents collection (netsh wfp show options optionsfor=netevents). If disabled, "no match" means Not checked, not "not blocked"**. Filter exports **must use verbose=on** (default off suppresses filters and makes filterId unfindable). Export to %TEMP% (minimal disk writes, no automatic cleanup); apply a size gate to large files and mark Not checked if exceeded.

**7.1 Filter drop events**: type=FWPM_NET_EVENT_TYPE_PUBLIC_CLASSIFY_DROP. From header, extract local/remote IPs and ports, ipProtocol (6=TCP/17=UDP), appId, and timeStamp; from classifyDrop, extract filterId. Match against symptoms:

- No match → WFP did not block this traffic within the queried window; frequent matching drops → WFP persistently dropping specific traffic (Warning). Record filterId and proceed to 7.2.

**7.2 Identify the rule**: locate the item by filterId in filters.xml (Select-String -SimpleMatch `<filterId>value</filterId>`; validate filterId as digits only and providerKey as a GUID before interpolation). Extract displayData.name, action.type (FWP_ACTION_BLOCK), providerKey, calloutKey, and filterCondition:

- Name corresponds to a firewall rule → return to checks 4/5. Missing filterId → **first verify verbose=on was used and export again**. Only if still absent, assess a deleted/temporary rule with an untraceable source.

**7.3 Identify the source**: use providerKey to find displayData in the providers node:

- "Microsoft Windows Filtering Platform" / {decc16ca-3f33-4346-be1e-8fb4ae0f3d62} → default system WFP policy.
- Third-party software → third-party-injected WFP filtering (Warning); record software/vendor. Remediation is outside coverage.
- GUID absent from providers → inspect calloutKey. A third-party driver name in the callout → correlate the Win32_SystemDriver .sys path for attribution (Warning). Otherwise use the **Pending verification workflow**: separate confirmed facts from hypotheses labeled "Pending verification", and provide user-side verification (compare clean-boot reproduction, disable suspected software one at a time, return netsh wfp show state). Update conclusions only after user feedback.

**Persistence assessment (must record)**: filter flags containing PERSISTENT/BOOTTIME → survives reboots; INDEXED only → session-scoped, disappears when the provider session ends (may appear to "self-recover"), but returns when the injector runs again. Automatic expiration does not mean resolution.

Root cause unconfirmed → [networking-tcpip](networking-tcpip.md).