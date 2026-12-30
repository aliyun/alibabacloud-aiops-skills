# Vulnerability Domain (two built sub-scenes)

Runtime source of truth: `references/knowledge/error-strings.json` (error-string branches, mitigations, advisory steps,
scan cycles). This document is the English explanation; customer-citable Chinese wording lives in the JSON.

## Sub-scene 3: application-vulnerability advisory interpretation and self-service impact assessment (consult leg)

**Consult tickets do not get a root-cause verdict.** Output the four-tuple: authoritative rule, self-service path,
human boundary, misconception correction. For pure consult scenes no diagnostic check chain is required; an uncovered
request falls back to the general capability-boundary guidance.

**Decision order**:

1. **Business relevance**: is the affected component actually used? If not, ignore.
2. **Account-level asset inventory**: `ecs DescribeInstances` for OS/component versions across the account.
   **Components inside containers must be checked inside the container** (`php -v`); a host-level verdict is
   insufficient.
3. **Capability list check**: confirm on the console page Risk Management > Vulnerability Management > Supported
   Vulnerabilities whether SAS covers that CVE.
4. **Version-matching mechanism**: scanning matches versions, so **a patched host can still be reported — this is the
   mechanism, not a fault**.
5. **Upgrade and mitigation**: give the target version, mitigations and WAF as a backstop; **a mitigation is temporary
   and must be declared non-curative**.

**Scan cycles — the two types must be kept apart**:

| Type | Options | Can be stopped |
|---|---|---|
| Application (app) | every 3 days / weekly / biweekly | **cannot be stopped** |
| Emergency (emg) | configurable | can be set to "stop scanning" |

**Temporary mitigation** (must declare non-curative and give the curative path):

- Disabling `session.upload_progress` (`session.upload_progress.enabled=Off` in `php.ini`) only closes the exploitation
  entry; **the PHP vulnerability itself remains, so this is not a fix**. The curative path is upgrading PHP to the
  official fixed version per `DescribeVulDetails.Cves[].Solution` (`Lang` is required). Parameters such as `memory_limit`
  can tighten it further; WAF as a backstop is a billable product and must be disclosed.

**Alerts can arrive even without a PHP service**: Cloud Firewall matches attack-behaviour signatures before the request
reaches the origin — **this is not a false positive**.

**Counter-examples**: do not conclude "no such CVE" from the customer's "I checked four and none had it" — an
insufficient customer self-check must not become an account-level conclusion. A single decision sentence is too thin; a more complete answer counts as better, **but must still cover the
first question and key actions**.

## Sub-scene 4: fix failure — error-string matching (diagnostic leg)

**Error string -> root-cause branch.** Field rules are observations; they must not drive an "already verified" conclusion. When no rule matches,
**do not force a root cause**: request the decisive information (full error text / error-code screenshot, vulnerability
type, OS and kernel version).

| Error signature | Match strings | Root cause | Decisive check | Fix guidance | Key note |
|---|---|---|---|---|---|
| Error code 133 | error code 133 / `133` / `zhudongfangyu` | third-party active defense (360 Total Security / antivirus) blocks the fix | is the `zhudongfangyu.exe` process running | **prefer uninstalling** the third-party antivirus; or whitelist the Security Center process inside it and retry | **closing the antivirus UI does not stop the active-defense process** — it may keep running in the background, so uninstall rather than whitelist |
| Kernel adaptation | protection plugin not adapted / target kernel not adapted / kernel not compatible / kernel upgrade required | the protection plugin is not adapted to the target kernel, so this fix is paused | compare the kernel version in the error against the plugin's supported range | try the console "force fix" option first; if it still fails run the console's recommended fix command manually; or wait for official adaptation and the agent's auto-update | **scanning, virus removal, intrusion detection and alert handling are unaffected** — state this explicitly to defuse customer panic |
| Boot config | all vulnerabilities failed / every vulnerability / batch failure / boot file / `grub` | a corrupted kernel boot file causes batch fix failure | confirm that **all** vulnerabilities failed (distinct from a single failure) | create a snapshot backup, then run `grub2-mkconfig -o /boot/grub2/grub.cfg` to rebuild the boot config, then retry the fix | this is a write operation: **snapshot first**; guidance only, never executed for the customer |

**Field criteria (verified read-only)**:

- `VulRecords[].CanFix` is authoritative for "can it be fixed with one click". `CanFix=no` means state explicitly that
  one-click fix is unsupported and give the upgrade/mitigation path (capability boundary).
- `RealRisk` corresponds to the console's "show real risks only" filter; `RealRisk=False` may be caused by that filter,
  not by a missed detection.
- `Related` (CVE), `Necessity`, `Level`, `Status`, `LastTs` determine fix state and urgency.
- `DescribeVulDetails.Cves[].Solution` is the official fix source; **`Lang` is required** (omitting it returns a
  required-parameters error).
- When counts and details disagree, check `DescribeGroupedVul` (`AsapCount` / `HandledCount` / `NntfCount`).

**Safety preconditions**: fixing, uninstalling and rebuilding the boot config are write operations, so **a snapshot
backup must come first** and the rollback boundary must be stated; guidance only, never executed for the customer
<!-- self-check: allow-next DESTRUCT-OP guidance requiring disclosure when a customer plan involves reboot; the skill never executes reboots -->
. When the plan involves a reboot, give the three-part disclosure (business interruption plus off-peak window /
unflushed in-memory data will be lost so stop applications first / snapshot first). If the customer states that business hours prevent a retry, offer an off-peak
window; **never push the customer to reboot immediately**.

**Capability boundary**: application / emergency / Web-CMS vulnerabilities are detection-plus-advice only and
**do not support one-click automatic fixing**. Route by type: `app`/`emg`/`cms` have no one-click
leg; `cve`/`sys` go to the fix-failure leg.
