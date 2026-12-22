#!/usr/bin/env python3
"""Send one signed Sas query over verified HTTPS. Never print signed headers."""
import argparse
import datetime
import hashlib
import http.client
import json
import os
from pathlib import Path
import re
import secrets
import ssl
import sys
from urllib.parse import urlencode

import certifi
from alibabacloud_credentials.provider.cli_profile import CLIProfileCredentialsProvider
from alibabacloud_openapi_util.client import Client
from Tea.request import TeaRequest


def tls_context():
    ctx = ssl.create_default_context()
    ctx.load_verify_locations(cafile=certifi.where())
    return ctx


def query(args):
    if not isinstance(args.region, str) or not re.fullmatch(
            r'[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?', args.region):
        raise ValueError('Invalid region')
    if not isinstance(args.profile, str) or not re.fullmatch(
            r'[A-Za-z0-9_][A-Za-z0-9_.@-]{0,127}', args.profile):
        raise ValueError('Invalid profile')
    if not re.fullmatch(r'tds(?:\.[a-z0-9-]+)?\.aliyuncs\.com|tds(?:-intl)?\.vpc-proxy\.aliyuncs\.com', args.endpoint):
        raise ValueError('Expected a Security Center endpoint hostname')
    if not re.fullmatch(r'[1-9][0-9]{0,18}', args.event_id) or int(args.event_id) >= 2**63:
        raise ValueError('Expected a positive int64 EventId')
    manifest = json.loads((Path(__file__).resolve().parents[1] / 'references/manifest.json').read_text())
    # The published package may retain only the version in its manifest.
    version = manifest.get('version') if isinstance(manifest, dict) else None
    if not isinstance(version, str) or not re.fullmatch(r'[0-9]+[.][0-9]+[.][0-9]+(?:-beta[.][0-9]+)?', version):
        raise ValueError('Invalid Skill version')
    ua = f'AlibabaCloud-Agent-Skills/alibabacloud-edr-alert-trace-openapi/{version}/{secrets.token_hex(16)}'
    ctx = tls_context()
    cred = CLIProfileCredentialsProvider(profile_name=args.profile).get_credentials()
    req = TeaRequest()
    req.method, req.pathname = 'POST', '/'
    req.query = {'EventId': args.event_id}
    digest = hashlib.sha256(b'').hexdigest()
    req.headers = {
        'host': args.endpoint, 'accept': 'application/json', 'user-agent': ua,
        'x-acs-action': 'QueryAlertTraceGraph', 'x-acs-version': '2018-12-03',
        'x-acs-region-id': args.region, 'x-acs-content-sha256': digest,
        'x-acs-date': datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'),
        'x-acs-signature-nonce': secrets.token_hex(16),
    }
    if cred.get_security_token():
        req.headers['x-acs-security-token'] = cred.get_security_token()
    req.headers['authorization'] = Client.get_authorization(
        req, 'ACS3-HMAC-SHA256', digest, cred.get_access_key_id(), cred.get_access_key_secret())
    conn = http.client.HTTPSConnection(args.endpoint, timeout=30, context=ctx)
    try:
        conn.request(req.method, '/?' + urlencode(req.query), headers=req.headers)
        response = conn.getresponse()
        raw = response.read()
    finally:
        conn.close()
    data = json.loads(raw)
    if not isinstance(data, dict):
        raise ValueError('Expected a JSON object')
    with os.fdopen(os.open(args.output, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), 'wb') as out:
        out.write(raw)
    print(json.dumps({'Action': req.headers['x-acs-action'], 'EventId': args.event_id,
                      'HTTP': response.status, 'RequestId': data.get('RequestId'),
                      'Code': data.get('Code'), 'hasQueryResult': data.get('QueryResult') is not None}))
    return int(response.status != 200 or data.get('Success') is False or data.get('QueryResult') is None)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ('profile', 'endpoint', 'region', 'event-id'):
        parser.add_argument('--' + field, required=True)
    parser.add_argument('--output', default='response.json')
    args = parser.parse_args()
    if Path(args.output).exists():
        parser.error('Choose a fresh output path before querying')
    try:
        return query(args)
    except ssl.SSLCertVerificationError as exc:
        print('TLS verification failed:', exc.verify_message, 'Check the trusted CA bundle.', file=sys.stderr)
    except Exception as exc:
        print('Query failed:', type(exc).__name__, file=sys.stderr)
    return 2


if __name__ == '__main__':
    sys.exit(main())
