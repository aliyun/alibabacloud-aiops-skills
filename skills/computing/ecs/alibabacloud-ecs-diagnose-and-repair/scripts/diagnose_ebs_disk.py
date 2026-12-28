#!/usr/bin/env python3
"""
EBS Disk Performance Diagnosis Script (ECS Diagnostics Skill) — Python SDK FALLBACK

Implements the Disk Performance / IO Bottleneck workflow described in
references/ebs-disk-performance-diagnose-design.md using the Alibaba Cloud
Python Common SDK (popCode: ebs, version: 2021-07-30).

NOTE: The primary path for this scenario is the `aliyun` CLI (`aliyun ebs
create-diagnose-report` / `describe-diagnose-report` / `describe-lens-monitor-disks`,
provided by the aliyun-cli-ebs plugin). Use this script only when the plugin cannot
be installed. Unlike the CLI, the SDK does NOT read the aliyun CLI profile
(~/.aliyun/config.json); it needs env vars, ~/.alibabacloud/credentials, or an ECS
RAM role.

Usage:
    # Diagnose a disk
    python3 diagnose_ebs_disk.py --region <region> --disk-id <disk-id> \
        --session-id <session-id> --start-time <start> --end-time <end> --yes

    # Candidate disks for the identified instance; region-wide listing requires explicit user consent
    python3 diagnose_ebs_disk.py --region <region> --list-disks \
        --instance-id <instance-id> --session-id <session-id>

Required in diagnosis mode (UTC, seconds 00, window determined by the main workflow):
    --start-time <start>
    --end-time <end>

Optional:
    --session-id <32-char lowercase hex>   (or SKILL_SESSION_ID environment variable; reuse the session value)
    --yes                                  (skip interactive confirmation)

User-Agent:
    Every SDK API call carries the SDK fallback User-Agent (injected via Config.user_agent):
    AlibabaCloud-Agent-Skills/alibabacloud-ecs-diagnose/{session-id} skill-version/{skill-version}

    The skill version is read from references/manifest.json. The caller MUST pass a
    session ID (via --session-id or SKILL_SESSION_ID) and reuse it for SDK calls in the
    same diagnostic session. Missing or invalid session IDs prevent execution; no replacement ID is generated.
"""

import argparse
import json
import os
import time
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

from alibabacloud_tea_openapi.client import Client as OpenApiClient
from alibabacloud_tea_openapi import models as open_api_models
from alibabacloud_tea_util import models as util_models
from alibabacloud_credentials.client import Client as CredentialClient
from Tea.exceptions import TeaException

USER_AGENT_TEMPLATE = 'AlibabaCloud-Agent-Skills/alibabacloud-ecs-diagnose/{session_id} skill-version/{skill_version}'
SESSION_ID_ENV = 'SKILL_SESSION_ID'


def resolve_session_id(cli_value=None):
    """Reuse the session ID from CLI arguments or environment; reject if absent."""
    session_id = cli_value or os.environ.get(SESSION_ID_ENV)
    if not session_id or not re.fullmatch(r'[0-9a-f]{32}', session_id):
        raise ValueError('The existing 32-character lowercase hexadecimal session-id for this session is required')
    return session_id


def resolve_skill_version():
    """Read the skill version from references/manifest.json."""
    manifest_path = Path(__file__).resolve().parents[1] / 'references' / 'manifest.json'
    try:
        with manifest_path.open(encoding='utf-8') as f:
            manifest = json.load(f)
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError('Unable to read references/manifest.json') from exc
    version = manifest.get('version') if isinstance(manifest, dict) else None
    if not isinstance(version, str) or not version.strip():
        raise ValueError('references/manifest.json lacks a valid version; requests must not use a default version')
    return version


def validate_time_range(start_time, end_time, now=None):
    """Validate the explicit UTC window from the main workflow; never use a server default."""
    if not start_time or not end_time:
        raise ValueError('Diagnosis requires explicit --start-time and --end-time')
    pattern = r'\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:00Z'
    if not all(re.fullmatch(pattern, value) for value in (start_time, end_time)):
        raise ValueError('Times must use ISO8601 UTC with seconds set to 00')
    start = datetime.strptime(start_time, '%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=timezone.utc)
    end = datetime.strptime(end_time, '%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=timezone.utc)
    now = now or datetime.now(timezone.utc)
    if not start < end <= now:
        raise ValueError('Start time must precede end time, and end time must not be in the future')
    if end - start > timedelta(days=3) or start < now - timedelta(days=30):
        raise ValueError('This skill limits each window to 3 days and does not query data older than 30 days')


class EBSDiskDiagnosis:
    """EBS cloud disk performance diagnosis client."""

    def __init__(self, region_id, session_id):
        """Initialize the client with region and session ID."""
        self.region_id = region_id
        self.session_id = resolve_session_id(session_id)
        skill_version = resolve_skill_version()

        # Initialize the default credential chain only after ID/version validation; never print secrets.
        credential = CredentialClient()

        # Configure client; the unified skill User-Agent is injected here (MUST).
        # Note: RuntimeOptions does not accept a `headers` argument.
        config = open_api_models.Config(
            credential=credential,
            endpoint=f'ebs.{region_id}.aliyuncs.com',
            user_agent=USER_AGENT_TEMPLATE.format(
                session_id=session_id,
                skill_version=skill_version
            )
        )

        self.client = OpenApiClient(config)
        self.runtime_options = util_models.RuntimeOptions()

    def _call(self, action, queries):
        """Invoke an EBS RPC API. All query values MUST be strings."""
        params = open_api_models.Params(
            action=action,
            version='2021-07-30',
            protocol='HTTPS',
            method='POST',
            auth_type='AK',
            style='RPC',
            body_type='json'
        )
        request = open_api_models.OpenApiRequest(
            query={k: str(v) for k, v in queries.items() if v is not None}
        )
        response = self.client.call_api(params, request, self.runtime_options)
        body = response['body']
        if isinstance(body, bytes):
            body = body.decode('utf-8')
        if isinstance(body, str):
            body = json.loads(body)
        if not isinstance(body, dict):
            raise ValueError('API response is not a JSON object; query incomplete')
        return body

    def list_disks(self, max_results=20, instance_id=None):
        """List available disks in the region, optionally filtered by InstanceId."""
        try:
            disks = []
            next_token = None
            seen_tokens = set()
            while True:
                result = self._call('DescribeLensMonitorDisks', {
                    'RegionId': self.region_id,
                    'MaxResults': max_results,
                    'NextToken': next_token,
                    'EcsInstanceId': instance_id
                })
                if 'DiskInfos' in result:
                    page = result['DiskInfos']
                elif 'Data' in result:
                    page = result['Data']
                    if instance_id:
                        if any('InstanceId' not in disk for disk in (page or [])):
                            raise ValueError('Legacy response lacks instance mapping; must not be treated as an empty list')
                        page = [disk for disk in (page or []) if disk['InstanceId'] == instance_id]
                else:
                    raise ValueError('Disk list lacks DiskInfos; query incomplete')
                if not isinstance(page, list) or any(not isinstance(disk, dict) for disk in page):
                    raise ValueError('Invalid disk list structure; query incomplete')
                disks.extend(page)
                next_token = result.get('NextToken')
                if not next_token:
                    break
                if next_token in seen_tokens:
                    raise ValueError('Repeated pagination token; disk list incomplete')
                seen_tokens.add(next_token)

            # Current DiskInfos lacks InstanceId; scope the request with EcsInstanceId.
            return disks

        except TeaException as e:
            print(f"Disk listing failed: {e.code}; failure does not mean no disks exist.")
            raise

    def create_diagnosis(self, disk_id, start_time=None, end_time=None):
        """Create a report for the confirmed disk; never use a server-default time window."""
        validate_time_range(start_time, end_time)
        queries = {
            'RegionId': self.region_id,
            'DiagnoseType': 'Performance',
            'ResourceType': 'Disk',
            'ResourceId': disk_id
        }

        # Add optional time range
        if start_time:
            queries['StartTime'] = start_time
        if end_time:
            queries['EndTime'] = end_time

        try:
            result = self._call('CreateDiagnoseReport', queries)
            return result.get('ReportId')

        except TeaException as e:
            print(f"Error creating diagnosis: {e.code} - {e.message}")
            if e.code in ('Forbidden.RAM', 'Forbidden.Unauthorized'):
                print("Permission denied. Follow the Permission Failure Handling process "
                      "in SKILL.md and references/ram-policies.md; wait for authorization.")
            elif e.code in ('InvalidDiskId.NotFound', 'NoSuchResource'):
                print(f"Disk {disk_id} does not exist in region {self.region_id}. "
                      "Use the disk-validation template in references/cli-commands.md "
                      "only if not already checked. Do NOT substitute a different disk.")
            return None

    def get_diagnosis_result(self, report_id, max_wait=300):
        """Poll diagnosis status every 1 second until completion (5-minute timeout)."""
        start_time = time.monotonic()
        poll_count = 0

        while time.monotonic() - start_time < max_wait:
            poll_count += 1

            try:
                # List parameters use the flattened index form (ReportIds.1)
                result = self._call('DescribeDiagnoseReport', {
                    'RegionId': self.region_id,
                    'DiagnoseType': 'Performance',
                    'ReportIds.1': report_id
                })

                reports = result.get('Reports') or []
                report = next((r for r in reports if r.get('ReportId') == report_id), None)
                if report:
                    status = report.get('Status')

                    print(f"[Poll #{poll_count}] Status: {status}")

                    if status == 'Success':
                        return report
                    elif status in ['Fail', 'TimeOut']:
                        print(f"Diagnosis failed with status: {status}")
                        return None

            except TeaException as e:
                print(f"Error polling diagnosis: {e.code} - {e.message}")
                return None

            time.sleep(1)

        print(f"Polling timeout after {max_wait} seconds. Check report later: ReportId={report_id}")
        return None

    def format_report(self, report):
        """Format diagnosis report for display."""
        output = f"""
{'='*80}
【Disk Performance Diagnostics】
{'='*80}

Disk ID: {report.get('ResourceId', 'N/A')}
Report ID: {report.get('ReportId', 'N/A')}
Diagnosis Type: {report.get('DiagnoseType', 'N/A')}
Status: {report.get('Status', 'Unknown')}
Severity: {report.get('Severity', 'Unknown')}

"""

        if report.get('Status') != 'Success':
            return output + 'Report did not complete successfully; severity and events are not analyzed.\n'
        events = report.get('Events') or []

        if not events:
            if report.get('Status') == 'Success' and report.get('Severity') == 'Normal':
                output += "No performance issues found within this report's coverage; business recovery still requires user verification.\n"
            else:
                output += "Report provides no event details; this does not establish normal performance.\n"
        else:
            output += "Diagnosis Findings:\n"
            output += f"{'-'*80}\n"

            for idx, event in enumerate(events, 1):
                event_name = event.get('EventName', 'Unknown')
                severity = event.get('Severity', 'Unknown')
                description = event.get('Description', 'N/A')
                start_time = event.get('StartTime', 'N/A')

                output += f"\n[Issue {idx}] {event_name}\n"
                output += f"  Severity:     {severity}\n"
                output += f"  Description:  {description}\n"
                output += f"  First Seen:   {start_time}\n"

            output += f"\n{'-'*80}\n"
            output += "Recommendations:\n"
            output += f"{'-'*80}\n"

            for idx, event in enumerate(events, 1):
                event_name = event.get('EventName')
                recommend_action = event.get('RecommendAction', 'N/A')
                recommend_param = event.get('RecommendParams', event.get('RecommendParam', ''))

                output += f"\n{idx}. {event_name}\n"
                output += f"   Action: {recommend_action}\n"
                if recommend_param:
                    output += f"   Parameter: {recommend_param}\n"

        output += f"\n{'='*80}\n"
        return output


def main():
    """Main function."""
    parser = argparse.ArgumentParser(
        description='EBS Disk Performance Diagnosis Tool (ECS Diagnostics Skill)'
    )
    parser.add_argument(
        '--region',
        required=True,
        help='Region ID (e.g., cn-hangzhou)'
    )
    parser.add_argument(
        '--disk-id',
        help='Disk ID to diagnose (e.g., d-bp1xxxxxxxxxxxxx)'
    )
    parser.add_argument(
        '--instance-id',
        help='Filter disks by ECS instance ID in list mode (e.g., i-bp1xxxxxxxxxxxxx)'
    )
    parser.add_argument(
        '--start-time',
        help='Diagnosis start time in ISO 8601 format (e.g., 2026-08-20T00:00:00Z)'
    )
    parser.add_argument(
        '--end-time',
        help='Diagnosis end time in ISO 8601 format (e.g., 2026-08-21T00:00:00Z)'
    )
    parser.add_argument(
        '--list-disks',
        action='store_true',
        help='List available disks and exit'
    )
    parser.add_argument(
        '--session-id',
        help=f'The 32-character lowercase hexadecimal ID for this session; alternatively supplied via {SESSION_ID_ENV}'
    )
    parser.add_argument(
        '--yes',
        action='store_true',
        help='Skip interactive confirmation (parameters must be confirmed with the user beforehand)'
    )

    parser.add_argument(
        '--raw-report',
        action='store_true',
        help='Print the completed API report as JSON for Skill evidence instead of the terminal summary'
    )

    args = parser.parse_args()

    try:
        session_id = resolve_session_id(args.session_id)
        if not args.list_disks:
            if not args.disk_id:
                raise ValueError('Diagnosis requires --disk-id; no other disk is selected automatically')
            validate_time_range(args.start_time, args.end_time)
    except ValueError as exc:
        parser.error(str(exc))

    # Initialize client
    print(f"Initializing EBS diagnosis client for region: {args.region}")
    diagnosis = EBSDiskDiagnosis(args.region, session_id)

    # List disks if requested
    if args.list_disks:
        if args.instance_id:
            print(f"\nQuerying disks attached to instance {args.instance_id}...")
        else:
            print("\nQuerying available disks...")
        try:
            disks = diagnosis.list_disks(instance_id=args.instance_id)
        except (TeaException, ValueError):
            print('Disk listing incomplete; verify permissions or response structure. This does not mean no disks exist.')
            return 1

        if not disks:
            if args.instance_id:
                print(f"No disks found for instance {args.instance_id} in the region.")
            else:
                print("No disks found in the region.")
            return

        print(f"\nFound {len(disks)} disk(s):\n")
        print(f"{'DiskId':<25} {'Size (GB)':<12} {'Type':<20} {'Status':<12} {'Instance':<25}")
        print("-" * 100)

        for disk in disks:
            disk_id = disk.get('DiskId', 'N/A')
            disk_size = disk.get('Size', disk.get('DiskSize', 'N/A'))
            disk_category = disk.get('DiskCategory', 'N/A')
            disk_status = disk.get('DiskStatus', 'N/A')
            disk_instance = disk.get('InstanceId', args.instance_id or 'Mapping not provided')

            print(f"{disk_id:<25} {disk_size:<12} {disk_category:<20} {disk_status:<12} {disk_instance:<25}")

        return

    # Confirm parameters with user
    print("\n" + "="*80)
    print("Diagnosis Parameters:")
    print("="*80)
    print(f"  Region:     {args.region}")
    print(f"  Disk ID:    {args.disk_id}")
    print(f"  Start Time: {args.start_time}")
    print(f"  End Time:   {args.end_time}")
    print("="*80)

    if not args.yes:
        response = input("\nProceed with diagnosis? (yes/no): ").strip().lower()
        if response not in ['yes', 'y']:
            print("Diagnosis cancelled.")
            return

    # Create diagnosis
    print("\nStep 1: Creating diagnosis report...")
    report_id = diagnosis.create_diagnosis(
        args.disk_id,
        args.start_time,
        args.end_time
    )

    if not report_id:
        print("Failed to create diagnosis report.")
        return 1

    print(f"✅ Diagnosis created: {report_id}")

    # Poll for results
    print("\nStep 2: Waiting for diagnosis to complete...")
    report = diagnosis.get_diagnosis_result(report_id)

    if not report:
        print("Failed to retrieve diagnosis results.")
        return 1

    if args.raw_report:
        print(json.dumps(report, ensure_ascii=False))
    else:
        print("\nStep 3: Analysis complete!")
        print(diagnosis.format_report(report))


if __name__ == '__main__':
    sys.exit(main())
