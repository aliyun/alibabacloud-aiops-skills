# RDP Certificate Evidence Collection (rdp-certificate)

Windows subdocument for network-connectivity; see [_index.md](_index.md) for execution rules. Assemble allowlisted read-only commands per check. Read certificate metadata and ACLs only, never private-key contents.

Symptom entry: certificate warning/untrusted/expired → check 1; Internal error/certificate cannot renew/HasPrivateKey=false → checks 2→1; other checks find nothing → check 3.

## Checks and Assessment

### 1. Certificate Source and Status

Collect global self-signed certificate definitions (SelfSignedCertificate/SelfSignedCertStore; convert REG_BINARY thumbprints to hex), CertPropSvc status, and each WinStation's SSLCertificateSHA1Hash/fallback source. Find certificate details by thumbprint in My and Remote Desktop stores (including NotAfter/HasPrivateKey/**UniqueKeyContainerName**; the latter locates custom-certificate private-key files in check 2).

> **Assessment scope (MUST): assess only certificates actually bound to a WinStation** (custom thumbprint or fallback global self-signed certificate). Unbound certificates, even expired/self-signed/without private keys, are not causes of this incident; at most note them under "Other findings". A missing global self-signed certificate is not abnormal if all stations use custom certificates.

- Thumbprint absent from both stores → missing RDP certificate (Critical; state Station/source, possibly Internal error).
- NotAfter before current time → expired certificate (Warning); Subject==Issuer → self-signed (Info; client displays a warning).
- HasPrivateKey=false → private key inaccessible, TLS handshake fails (Critical); **check 2 is mandatory**.
- No global self-signed certificate and no thumbprints on any station → TermService may not have initialized correctly (Warning).
- CertPropSvc handles **smart-card certificate propagation**. Its default is Manual trigger-start, and Stopped is normal. Record Info only if Disabled; **do not treat it as a cause of RDP certificate-renewal failure**.
- Both Custom (search My first) and SelfSigned(default) sources are normal.

### 2. MachineKeys and TLS Private-Key Permissions

Collect MachineKeys directory permissions (use Test-Path first to distinguish absence from access denial), ProgramData path configuration (registry read, supporting nondefault paths), and private-key file permissions. **Match ACL identities by well-known SID using IdentityReference.Translate** (account names are localized): Everyone=S-1-1-0, Administrators=S-1-5-32-544, SYSTEM=S-1-5-18, NETWORK SERVICE=S-1-5-20, Users=S-1-5-32-545, SERVICE=S-1-5-6. Heuristic limitation: only these explicit identities are listed; effective permissions through other groups are not included. Missing explicit entries mean Pending verification first, not an immediate anomaly.

- Directory absent → certificates cannot be created/renewed (Critical); directory exists but enumeration returns permission errors → permission anomaly (Critical). **Private-key query results are then unreliable**; state "Private-key status requires confirmation after directory permissions are repaired".
- Everyone lacks read → certificate cannot renew (Critical); Administrators lacks full control → permissions modified (Critical).
- **f686aace\* is an empirical prefix for RDP self-signed private keys (vendor experience, no official documentation), applicable only to self-signed certificates**. Custom certificates use different containers; locate them using check 1's KeyContainer (UniqueKeyContainerName). Missing f686aace must not imply a custom certificate's private key is missing.
- Self-signed private-key file absent → TLS negotiation fails (Critical, corresponding to HasPrivateKey=false); NETWORK SERVICE lacks read or SYSTEM lacks full control → private-key access denied (Critical).

### 3. System-Disk Root-Directory Permissions

Collect ACLs for key accounts on C:\.

- BUILTIN\Users lacks ReadAndExecute → root-directory permission anomaly causing RDP failure (Critical).
- Explicit Deny ACE for NT AUTHORITY\SERVICE → service-account access denied (Critical); no explicit entry with inherited permissions is normal.

Root cause unconfirmed → [rdp-service](rdp-service.md) for broader investigation.