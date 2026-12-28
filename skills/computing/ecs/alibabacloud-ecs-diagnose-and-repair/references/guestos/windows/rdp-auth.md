# RDP Authentication Evidence Collection (rdp-auth)

Windows subdocument for network-connectivity; see [_index.md](_index.md) for execution rules. Assemble allowlisted read-only commands per check. Never read or return passwords.

Symptom entry: CredSSP/"The function requested is not supported" → check 1; account lockout/incorrect password → checks 2/5; "Logon denied" despite group membership → check 3; password-expiration message → check 7; still cannot log in after password reset → check 8; SMB network logon mapped to Guest → check 6. Recognize equivalent localized messages.

## Checks and Assessment

### 1. CredSSP Patches and Policy

Collect TSpkg.dll file version and AllowEncryptionOracle (local and Group Policy **share the same key**, `HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Policies\System\CredSSP\Parameters`; the GP editor writes this key, not a separate CredentialsDelegation registry value).

CVE-2018-0886 patch baselines (below these means unpatched): Server 2016 ≥ 10.0.14393.2248; 2012 R2 ≥ 6.3.9600.18999; 2008 R2 ≥ 6.1.7601.24117.

AllowEncryptionOracle: 0=Force Updated Clients (patched clients only); 1=Mitigated (default; not configured is equivalent to 1); 2=Vulnerable (allows insecure connections). Connection behavior from the server perspective:

| Server patched | Client patched | 0 | 1 | 2 |
|---|---|---|---|---|
| Yes | No | Block | Allow | Allow |
| No | Yes | Block | Block | Allow |
| Yes | Yes | Allow | Allow | Allow |

- Server version below baseline → CredSSP security update missing; patched clients cannot connect (Critical).
- Policy=2 → insecure Vulnerable configuration (Warning); authentication errors with =0 → assess both patch states using the matrix.

### 2. Account Lockout

Collect Lockout status for enabled local accounts (Win32_UserAccount LocalAccount=True); prioritize the user-specified account if provided.

- Lockout=True → account locked (Critical). Possible triggers include brute force or repeated failures from local services/scripts using old passwords; correlate check 5 for initial assessment. Deep 4740 attribution is outside coverage.

### 3. Remote Logon Rights

Collect Administrators / Remote Desktop Users membership and allow/deny logon policies from a read-only secedit export. **Collection details**: built-in group names are localized. Resolve actual names through Win32_Group using SID S-1-5-32-544/-555 before matching members (Win32_GroupUser GroupComponent/PartComponent are reference strings; parse Name/Domain, supporting both `Name="X"` and `Name = "X"`). Restrict to the local machine domain to avoid same-named domain groups.

- Target user in no allowed group → missing remote logon rights (Critical); if no account was specified, list both groups' members for assessment.
- User or their group in SeDenyRemoteInteractiveLogonRight → explicitly denied logon (Critical). **Deny overrides allow**: membership in both lists results in denial.
- secedit outputs `*SID`; resolve well-known SIDs: S-1-5-32-544=Administrators, S-1-5-32-555=Remote Desktop Users, S-1-1-0=Everyone, S-1-5-11=Authenticated Users. Resolve other SIDs via `Get-LocalUser`/`Get-LocalGroup` or Win32_Account.
- **Explicit SeRemoteInteractiveLogonRight overrides group defaults**: group membership alone can give false negatives; use the exported list.
- Denied queries/failed exports are permission issues: Not checked, not "no configuration".

### 4. Security Layer and NLA

Collect SecurityLayer and UserAuthentication for each WinStation.

- SecurityLayer=0 → native RDP security layer (Warning; state Station; 1=Negotiate and 2=TLS are normal).
- UserAuthentication=0 → NLA not enabled (Warning; some clients affected).

### 5. Incorrect-Password Auditing

Collect Security log 4625 events from the last 1 hour: **output the count first (-MaxEvents 500 cap), then timestamps of the latest 10 events**. Narrow to the incident window if needed. LogonType=10 is RDP; 3 is network logon.

- Count ≥20/hour → brute-force or misconfigured-credential clue (Warning); correlate checks 2/7. Confirmed brute force requiring source restrictions → [networking-firewall](networking-firewall.md).
- **Count 0 does not mean no attack**: logon auditing may be disabled. Denied Security log queries mean Not checked. At the 500 cap, state "≥500". No-event exception messages are localized (en/zh known); treat other languages as Not checked.

### 6. ForceGuest

Collect Lsa\ForceGuest.

- =1 → forced Guest mode (Info): local non-administrator **network logons (SMB, etc.)** map to Guest. **Officially, this does not affect RDS interactive logon; never use it as the cause of RDP credential errors**. Record configuration only; correlate for SMB access problems. Primarily affects workgroups; =0 is normal.

### 7. Password Expiration

Collect local-user Enabled/PasswordExpires/PasswordLastSet/LastLogon (Get-LocalUser).

- Enabled user's PasswordExpires is before current time → password expired (Warning). With NLA enabled, the password cannot be changed before login, resulting in immediate connection failure.
- **Empty PasswordExpires means never expires and is normal**; do not report an anomaly.

### 8. Built-in Administrator

Check both name and SID -500 to cover renamed accounts.

- No SID -500 account → missing built-in administrator (Warning).
- SID -500 exists but name is not Administrator → renamed (Warning; state current name; login/password reset using the default name fails). Disabled=True → disabled (Warning); handle Lockout=True under check 2.

Root cause unconfirmed → [rdp-certificate](rdp-certificate.md) (certificate/Internal error investigation).